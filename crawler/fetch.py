"""Polite HTTP / Playwright access with robots.txt and per-host rate limiting."""

from __future__ import annotations

import logging
import random
import time
from typing import Optional
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import requests

from .util import clean_text

log = logging.getLogger("agentbot.fetch")


class FetchError(RuntimeError):
    def __init__(self, url: str, message: str, status: int | None = None):
        super().__init__(f"{message}: {url}")
        self.url = url
        self.status = status


class PoliteClient:
    def __init__(
        self,
        user_agent: str,
        timeout: int = 30,
        connect_timeout: int = 15,
        min_delay: float = 2.2,
        respect_robots: bool = True,
    ):
        self.user_agent = user_agent
        self.connect_timeout = connect_timeout
        self.read_timeout = timeout
        self.timeout = (connect_timeout, timeout)
        self.min_delay = max(2.0, float(min_delay))
        self.respect_robots = respect_robots
        self.attempts = 0
        self.retries = 0
        self.request_errors: list[str] = []
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": user_agent,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6",
                "Cache-Control": "no-cache",
            }
        )
        self._last_request: dict[str, float] = {}
        self._robots: dict[str, Optional[RobotFileParser]] = {}
        self._robots_checked: dict[str, bool] = {}

    def set_source_timeout(self, connect: float, read: float) -> None:
        self.connect_timeout = max(3.0, float(connect))
        self.read_timeout = max(5.0, float(read))
        self.timeout = (self.connect_timeout, self.read_timeout)

    def begin_source(self) -> None:
        self.attempts = 0
        self.retries = 0
        self.request_errors = []

    # ---- rate limiting -------------------------------------------------
    @staticmethod
    def _host(url: str) -> str:
        return urlsplit(url).netloc.lower()

    def wait(self, url: str) -> None:
        host = self._host(url)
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
        if origin in self._robots:
            return self._robots[origin]

        robots_url = origin + "/robots.txt"
        rp: Optional[RobotFileParser] = None
        try:
            self.wait(robots_url)
            resp = requests.get(
                robots_url,
                headers={"User-Agent": self.user_agent, "Accept": "*/*"},
                timeout=(self.connect_timeout, 15),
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
                log.info("robots unavailable for %s (status=%s, html=%s); treat as allow", origin, resp.status_code, is_html)
        except requests.RequestException as exc:
            log.warning("robots fetch failed for %s: %s; treat as allow", origin, exc)

        self._robots[origin] = rp
        return rp

    def allowed(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        host = self._host(url)
        if host in self._robots_checked:
            return self._robots_checked[host]
        rp = self._load_robots(url)
        ok = True if rp is None else rp.can_fetch(self.user_agent, url)
        self._robots_checked[host] = ok
        if not ok:
            log.warning("robots.txt disallows %s; skipping", url)
        return ok

    # ---- HTTP ----------------------------------------------------------
    def get_text(
        self,
        url: str,
        *,
        referer: str | None = None,
        headers: dict[str, str] | None = None,
        check_robots: bool = True,
        retries: int = 2,
    ) -> str:
        if check_robots and not self.allowed(url):
            raise FetchError(url, "blocked by robots.txt")

        req_headers = dict(headers or {})
        if referer:
            req_headers["Referer"] = referer

        last_exc: Exception | None = None
        for attempt in range(retries + 1):
            self.attempts += 1
            self.wait(url)
            try:
                resp = self.session.get(url, headers=req_headers, timeout=self.timeout)
            except requests.RequestException as exc:
                last_exc = exc
                self.request_errors.append(f"{url}: {exc}")
                if attempt < retries:
                    self.retries += 1
                    time.sleep(2 ** attempt * 3)
                    continue
                raise FetchError(url, f"request failed: {exc}") from exc

            if resp.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                self.retries += 1
                self.request_errors.append(f"{url}: HTTP {resp.status_code}")
                time.sleep(2 ** attempt * 4)
                continue
            if resp.status_code >= 400:
                self.request_errors.append(f"{url}: HTTP {resp.status_code}")
                raise FetchError(url, f"HTTP {resp.status_code}", resp.status_code)
            if not resp.encoding or resp.encoding.lower() == "iso-8859-1":
                resp.encoding = resp.apparent_encoding or "utf-8"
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
            self.attempts += 1
            self.wait(url)
            try:
                resp = self.session.post(url, json=payload, headers=req_headers, timeout=self.timeout)
            except requests.RequestException as exc:
                last_exc = exc
                self.request_errors.append(f"{url}: {exc}")
                if attempt < retries:
                    self.retries += 1
                    time.sleep(2 ** attempt * 3)
                    continue
                raise FetchError(url, f"request failed: {exc}") from exc
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                self.retries += 1
                self.request_errors.append(f"{url}: HTTP {resp.status_code}")
                time.sleep(2 ** attempt * 4)
                continue
            if resp.status_code >= 400:
                self.request_errors.append(f"{url}: HTTP {resp.status_code}")
                raise FetchError(url, f"HTTP {resp.status_code}", resp.status_code)
            return resp.json()
        raise FetchError(url, f"request failed: {last_exc}")

    def get_bytes(self, url: str, *, headers: dict[str, str] | None = None, retries: int = 2, check_robots: bool = True) -> bytes:
        if check_robots and not self.allowed(url):
            raise FetchError(url, "blocked by robots.txt")
        last_exc: Exception | None = None
        for attempt in range(retries + 1):
            self.attempts += 1
            self.wait(url)
            try:
                resp = self.session.get(url, headers=headers or {}, timeout=self.timeout)
            except requests.RequestException as exc:
                last_exc = exc
                self.request_errors.append(f"{url}: {exc}")
                if attempt < retries:
                    self.retries += 1
                    time.sleep(2 ** attempt * 3)
                    continue
                raise FetchError(url, f"request failed: {exc}") from exc
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                self.retries += 1
                self.request_errors.append(f"{url}: HTTP {resp.status_code}")
                time.sleep(2 ** attempt * 4)
                continue
            if resp.status_code >= 400:
                self.request_errors.append(f"{url}: HTTP {resp.status_code}")
                raise FetchError(url, f"HTTP {resp.status_code}", resp.status_code)
            return resp.content
        raise FetchError(url, f"request failed: {last_exc}")


class PlaywrightSession:
    """Lazy Playwright wrapper for JS-heavy pages (Tencent Hunyuan)."""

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

    def goto(self, page, url: str, *, wait_until: str = "domcontentloaded", settle_ms: int = 2500) -> None:
        if not self.client.allowed(url):
            raise FetchError(url, "blocked by robots.txt")
        self.client.attempts += 1
        self.client.wait(url)
        page.goto(url, wait_until=wait_until, timeout=60000)
        page.wait_for_timeout(settle_ms)

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            if self.browser:
                self.browser.close()
        finally:
            if self._pw:
                self._pw.stop()


def quiet_html(text: str, limit: int = 120) -> str:
    return clean_text(text)[:limit]
