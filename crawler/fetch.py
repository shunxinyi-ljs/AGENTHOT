"""Polite HTTP / Playwright access with robots.txt and per-host rate limiting.

The client is safe to share between threads: politeness state is keyed by host
(so parallel workers never hit one host faster than ``min_delay``), while
per-source counters, timeouts and sessions live in thread-local storage.
"""

from __future__ import annotations

import logging
import random
import threading
import time
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import requests

from .util import dump_json, load_json

log = logging.getLogger("agentbot.fetch")


class FetchError(RuntimeError):
    def __init__(self, url: str, message: str, status: int | None = None):
        super().__init__(f"{message}: {url}")
        self.url = url
        self.status = status


class NotModified(FetchError):
    def __init__(self, url: str):
        super().__init__(url, "not modified", 304)


class ConditionalCache:
    """Persist ETag / Last-Modified pairs so unchanged lists return 304."""

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else None
        raw = load_json(self.path, default={}) if self.path else {}
        entries = raw.get("entries") if isinstance(raw, dict) else None
        self._entries: dict[str, dict[str, str]] = dict(entries or {})
        self._lock = threading.Lock()
        self._local = threading.local()

    def begin(self) -> None:
        self._local.pending = {}

    def validators(self, url: str) -> dict[str, str]:
        with self._lock:
            return dict(self._entries.get(url) or {})

    def remember(self, url: str, headers) -> None:
        if getattr(self._local, "pending", None) is None:
            self.begin()
        entry = {}
        etag = headers.get("ETag")
        last_modified = headers.get("Last-Modified")
        if etag:
            entry["etag"] = etag
        if last_modified:
            entry["last_modified"] = last_modified
        self._local.pending[url] = entry or None

    def commit(self) -> None:
        pending = getattr(self._local, "pending", None)
        if not pending:
            self._local.pending = {}
            return
        with self._lock:
            for url, entry in pending.items():
                if entry:
                    self._entries[url] = entry
                else:
                    self._entries.pop(url, None)
        self._local.pending = {}

    def rollback(self) -> None:
        self._local.pending = {}

    def save(self) -> None:
        if not self.path:
            return
        with self._lock:
            entries = dict(self._entries)
        dump_json(self.path, {"version": 1, "entries": entries})


class PoliteClient:
    def __init__(
        self,
        user_agent: str,
        timeout: int = 30,
        connect_timeout: int = 15,
        min_delay: float = 2.2,
        respect_robots: bool = True,
        http_cache: ConditionalCache | None = None,
    ):
        self.user_agent = user_agent
        self.connect_timeout = connect_timeout
        self.read_timeout = timeout
        self.min_delay = max(2.0, float(min_delay))
        self.respect_robots = respect_robots
        self.cache = http_cache
        self._local = threading.local()
        self._locks_guard = threading.Lock()
        self._host_locks: dict[str, threading.RLock] = {}
        self._last_request: dict[str, float] = {}
        self._robots: dict[str, Optional[RobotFileParser]] = {}
        self._robots_checked: dict[str, bool] = {}

    # ---- per-source state (thread local) -------------------------------
    @property
    def attempts(self) -> int:
        return getattr(self._local, "attempts", 0)

    @property
    def retries(self) -> int:
        return getattr(self._local, "retries", 0)

    @property
    def request_errors(self) -> list[str]:
        errors = getattr(self._local, "errors", None)
        if errors is None:
            errors = []
            self._local.errors = errors
        return errors

    @property
    def session(self) -> requests.Session:
        session = getattr(self._local, "session", None)
        if session is None:
            session = requests.Session()
            session.headers.update(
                {
                    "User-Agent": self.user_agent,
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6",
                    "Cache-Control": "no-cache",
                }
            )
            self._local.session = session
        return session

    def _count_attempt(self) -> None:
        self._local.attempts = self.attempts + 1

    def _count_retry(self) -> None:
        self._local.retries = self.retries + 1

    def _record_error(self, message: str) -> None:
        self.request_errors.append(message)

    def set_source_timeout(self, connect: float, read: float) -> None:
        self._local.connect_timeout = max(3.0, float(connect))
        self._local.read_timeout = max(5.0, float(read))

    def _timeout(self) -> tuple[float, float]:
        return (
            getattr(self._local, "connect_timeout", self.connect_timeout),
            getattr(self._local, "read_timeout", self.read_timeout),
        )

    def begin_source(self) -> None:
        self._local.attempts = 0
        self._local.retries = 0
        self._local.errors = []
        if self.cache:
            self.cache.begin()

    # ---- rate limiting -------------------------------------------------
    @staticmethod
    def _host(url: str) -> str:
        return urlsplit(url).netloc.lower()

    def _host_lock(self, host: str) -> threading.RLock:
        with self._locks_guard:
            lock = self._host_locks.get(host)
            if lock is None:
                lock = threading.RLock()
                self._host_locks[host] = lock
            return lock

    def wait(self, url: str) -> None:
        host = self._host(url)
        with self._host_lock(host):
            last = self._last_request.get(host, 0.0)
            gap = self.min_delay + random.uniform(0.1, 0.5)
            remaining = gap - (time.monotonic() - last)
            if remaining > 0:
                time.sleep(remaining)
            self._last_request[host] = time.monotonic()

    # ---- robots --------------------------------------------------------
    def _load_robots(self, url: str) -> Optional[RobotFileParser]:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        with self._host_lock(self._host(url)):
            if origin in self._robots:
                return self._robots[origin]

            robots_url = origin + "/robots.txt"
            rp: Optional[RobotFileParser] = None
            try:
                self.wait(robots_url)
                resp = requests.get(
                    robots_url,
                    headers={"User-Agent": self.user_agent, "Accept": "*/*"},
                    timeout=(self._timeout()[0], 15),
                    allow_redirects=True,
                )
                text = resp.text or ""
                is_html = "html" in (resp.headers.get("content-type") or "").lower()
                if resp.status_code == 200 and not is_html and not text.lstrip().startswith("<"):
                    rp = RobotFileParser()
                    rp.set_url(robots_url)
                    rp.parse(text.splitlines())
                    log.info("robots loaded for %s (%d bytes)", origin, len(text))
                else:
                    log.info(
                        "robots unavailable for %s (status=%s, html=%s); treat as allow",
                        origin, resp.status_code, is_html,
                    )
            except requests.RequestException as exc:
                log.warning("robots fetch failed for %s: %s; treat as allow", origin, exc)

            self._robots[origin] = rp
            return rp

    def allowed(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        host = self._host(url)
        with self._host_lock(host):
            if host in self._robots_checked:
                return self._robots_checked[host]
            rp = self._load_robots(url)
            ok = True if rp is None else rp.can_fetch(self.user_agent, url)
            self._robots_checked[host] = ok
        if not ok:
            log.warning("robots.txt disallows %s; skipping", url)
        return ok

    def _conditional_headers(self, url: str) -> dict[str, str]:
        if not self.cache:
            return {}
        validators = self.cache.validators(url)
        headers = {}
        if validators.get("etag"):
            headers["If-None-Match"] = validators["etag"]
        if validators.get("last_modified"):
            headers["If-Modified-Since"] = validators["last_modified"]
        return headers

    # ---- HTTP ----------------------------------------------------------
    def get_text(
        self,
        url: str,
        *,
        referer: str | None = None,
        headers: dict[str, str] | None = None,
        check_robots: bool = True,
        retries: int = 2,
        conditional: bool = False,
    ) -> str:
        if check_robots and not self.allowed(url):
            raise FetchError(url, "blocked by robots.txt")

        base_headers = dict(headers or {})
        if referer:
            base_headers["Referer"] = referer
        if conditional:
            base_headers = {**self._conditional_headers(url), **base_headers}

        last_exc: Exception | None = None
        for attempt in range(retries + 1):
            self._count_attempt()
            self.wait(url)
            try:
                resp = self.session.get(url, headers=base_headers, timeout=self._timeout())
            except requests.RequestException as exc:
                last_exc = exc
                self._record_error(f"{url}: {exc}")
                if attempt < retries:
                    self._count_retry()
                    time.sleep(2 ** attempt * 3)
                    continue
                raise FetchError(url, f"request failed: {exc}") from exc

            if resp.status_code == 304:
                raise NotModified(url)
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                self._count_retry()
                self._record_error(f"{url}: HTTP {resp.status_code}")
                time.sleep(2 ** attempt * 4)
                continue
            if resp.status_code >= 400:
                self._record_error(f"{url}: HTTP {resp.status_code}")
                raise FetchError(url, f"HTTP {resp.status_code}", resp.status_code)
            if not resp.encoding or resp.encoding.lower() == "iso-8859-1":
                resp.encoding = resp.apparent_encoding or "utf-8"
            if conditional and self.cache:
                self.cache.remember(url, resp.headers)
            return resp.text

        raise FetchError(url, f"request failed: {last_exc}")

    def post_json(
        self,
        url: str,
        payload: dict,
        *,
        headers: dict[str, str] | None = None,
        retries: int = 2,
        check_robots: bool = True,
    ):
        if check_robots and not self.allowed(url):
            raise FetchError(url, "blocked by robots.txt")
        req_headers = {"Content-Type": "application/json", **(headers or {})}
        last_exc: Exception | None = None
        for attempt in range(retries + 1):
            self._count_attempt()
            self.wait(url)
            try:
                resp = self.session.post(url, json=payload, headers=req_headers, timeout=self._timeout())
            except requests.RequestException as exc:
                last_exc = exc
                self._record_error(f"{url}: {exc}")
                if attempt < retries:
                    self._count_retry()
                    time.sleep(2 ** attempt * 3)
                    continue
                raise FetchError(url, f"request failed: {exc}") from exc
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                self._count_retry()
                self._record_error(f"{url}: HTTP {resp.status_code}")
                time.sleep(2 ** attempt * 4)
                continue
            if resp.status_code >= 400:
                self._record_error(f"{url}: HTTP {resp.status_code}")
                raise FetchError(url, f"HTTP {resp.status_code}", resp.status_code)
            return resp.json()
        raise FetchError(url, f"request failed: {last_exc}")

    def get_bytes(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        retries: int = 2,
        check_robots: bool = True,
        conditional: bool = False,
    ) -> bytes:
        if check_robots and not self.allowed(url):
            raise FetchError(url, "blocked by robots.txt")
        req_headers = dict(headers or {})
        if conditional:
            req_headers = {**self._conditional_headers(url), **req_headers}
        last_exc: Exception | None = None
        for attempt in range(retries + 1):
            self._count_attempt()
            self.wait(url)
            try:
                resp = self.session.get(url, headers=req_headers, timeout=self._timeout())
            except requests.RequestException as exc:
                last_exc = exc
                self._record_error(f"{url}: {exc}")
                if attempt < retries:
                    self._count_retry()
                    time.sleep(2 ** attempt * 3)
                    continue
                raise FetchError(url, f"request failed: {exc}") from exc
            if resp.status_code == 304:
                raise NotModified(url)
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                self._count_retry()
                self._record_error(f"{url}: HTTP {resp.status_code}")
                time.sleep(2 ** attempt * 4)
                continue
            if resp.status_code >= 400:
                self._record_error(f"{url}: HTTP {resp.status_code}")
                raise FetchError(url, f"HTTP {resp.status_code}", resp.status_code)
            if conditional and self.cache:
                self.cache.remember(url, resp.headers)
            return resp.content
        raise FetchError(url, f"request failed: {last_exc}")


class PlaywrightSession:
    """Lazy Playwright wrapper for JS-heavy pages (Tencent Hunyuan, Juejin)."""

    def __init__(self, user_agent: str, client: PoliteClient):
        self.user_agent = user_agent
        self.client = client
        self._pw = None
        self.browser = None
        self.context = None

    def __enter__(self) -> "PlaywrightSession":
        from playwright.sync_api import sync_playwright  # local import

        self._pw = sync_playwright().start()
        self.browser = self._pw.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox"],
        )
        self.context = self.browser.new_context(
            user_agent=self.user_agent,
            locale="zh-CN",
            viewport={"width": 1440, "height": 1000},
            extra_http_headers={"Accept-Language": "zh-CN,zh;q=0.9"},
        )
        self.context.set_default_timeout(45000)
        return self

    def new_page(self):
        return self.context.new_page()

    def goto(
        self,
        page,
        url: str,
        *,
        wait_until: str = "domcontentloaded",
        settle_ms: int = 2500,
        timeout_ms: int = 60000,
    ) -> None:
        if not self.client.allowed(url):
            raise FetchError(url, "blocked by robots.txt")
        self.client._count_attempt()
        self.client.wait(url)
        page.goto(url, wait_until=wait_until, timeout=timeout_ms)
        page.wait_for_timeout(settle_ms)

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            if self.browser:
                self.browser.close()
        finally:
            if self._pw:
                self._pw.stop()
