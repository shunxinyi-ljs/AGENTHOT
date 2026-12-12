"""Unified per-site detail extraction for list crawling and single-URL ingest.

Site rules live once in ``config/sources.json``; both the crawl adapters and the
issue-driven URL ingest resolve a :class:`SiteProfile` from it, so one article
is parsed by exactly one code path.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Any
from urllib.parse import urlsplit

from .extract import (
    extract_headings,
    extract_intro,
    extract_intro_block,
    extract_summary,
    headings_from_tencent_content,
    intro_from_tencent,
    meta_content,
    page_title,
    soup_of,
    tencent_article_from_html,
)
from .fetch import FetchError
from .util import clean_text, load_json, project_root, to_iso, truncate

SITE_ADAPTERS = {
    "meituan",
    "dewu",
    "antling",
    "hunyuan",
    "aliyun_feed",
    "tencent_community",
    "infoq",
}
PLAYWRIGHT_WAIT = {
    "hunyuan": ("networkidle", 2000),
    "juejin": ("domcontentloaded", 2500),
}


@dataclass(frozen=True)
class SiteProfile:
    adapter: str
    hosts: tuple[str, ...]
    name: str
    company: str
    content_selector: str | None = None
    date_from_path: bool = False
    company_map: tuple[tuple[str, str], ...] = ()
    referer: str | None = None
    headers: tuple[tuple[str, str], ...] = ()
    extractor: str = "html"
    playwright: bool = False
    wait_until: str = "domcontentloaded"
    settle_ms: int = 2500


JUEJIN_SITE = SiteProfile(
    adapter="juejin",
    hosts=("juejin.cn",),
    name="掘金",
    company="",
    content_selector="article",
    playwright=True,
    wait_until=PLAYWRIGHT_WAIT["juejin"][0],
    settle_ms=PLAYWRIGHT_WAIT["juejin"][1],
)


def _site_hosts(source: dict[str, Any]) -> tuple[str, ...]:
    hosts = tuple(str(host).lower() for host in source.get("site_hosts") or [] if host)
    if hosts:
        return hosts
    raw = source.get("list_url") or source.get("rss") or ""
    host = urlsplit(raw).netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    return (host,) if host else ()


@lru_cache(maxsize=1)
def profiles() -> tuple[SiteProfile, ...]:
    cfg = load_json(project_root() / "config" / "sources.json", default={}) or {}
    built: dict[str, SiteProfile] = {}
    for source in cfg.get("sources", []):
        adapter = source.get("adapter")
        if adapter not in SITE_ADAPTERS or adapter in built:
            continue
        wait_until, settle_ms = PLAYWRIGHT_WAIT.get(adapter, ("domcontentloaded", 2500))
        built[adapter] = SiteProfile(
            adapter=adapter,
            hosts=_site_hosts(source),
            name=source.get("name", ""),
            company=source.get("company", "其他"),
            content_selector=source.get("content_selector"),
            date_from_path=adapter == "meituan",
            company_map=tuple((source.get("company_map") or {}).items()),
            referer=source.get("referer"),
            headers=tuple((source.get("headers") or {}).items()),
            extractor="tencent" if adapter == "tencent_community" else "html",
            playwright=adapter == "hunyuan",
            wait_until=wait_until,
            settle_ms=settle_ms,
        )
    return tuple(built.values())


def match(url_or_host: str) -> SiteProfile | None:
    host = urlsplit(url_or_host).netloc.lower() if "://" in url_or_host else url_or_host.lower()
    for profile in profiles():
        for suffix in profile.hosts:
            if host == suffix or host.endswith("." + suffix):
                return profile
    return None


def profile_for_source(source: dict[str, Any] | None, url: str = "") -> SiteProfile | None:
    source = source or {}
    key = source.get("site") or source.get("adapter")
    if key:
        for profile in profiles():
            if profile.adapter == key:
                return profile
    return match(url) if url else None


def _guess_date_from_html(html: str) -> str:
    match = re.search(r'"publish(?:ed)?(?:At|Time|_time)"\s*:\s*"([^"]+)"', html)
    if match:
        return match.group(1)
    match = re.search(r"20\d{2}-\d{2}-\d{2}[ T]\d{2}:\d{2}", html)
    if match:
        return match.group(0)
    match = re.search(r"20\d{2}-\d{2}-\d{2}", html)
    return match.group(0) if match else ""


def extract_article_html(
    html: str,
    profile: SiteProfile | None = None,
    *,
    selector: str | None = None,
    path: str = "",
    intro_limit: int = 240,
    intro_paragraphs: int = 1,
) -> dict[str, Any]:
    if profile is not None and profile.extractor == "tencent":
        data = tencent_article_from_html(html)
        content = data.get("content", "")
        published = data.get("published_at") or ""
        return {
            "title": clean_text(data.get("title", "")),
            "summary": truncate(data.get("summary", "")),
            "published_at": to_iso(published) if published else None,
            "outline": headings_from_tencent_content(content)[:30],
            "intro": intro_from_tencent(content, limit=intro_limit),
        }

    soup = soup_of(html)
    selected = selector if selector is not None else (profile.content_selector if profile else None)
    title = page_title(soup)
    summary = extract_summary(soup, selected)
    published = meta_content(soup, "article:published_time", "publishdate", "pubdate")
    if not published:
        published = _guess_date_from_html(html)
    if profile is not None and profile.date_from_path and path:
        match = re.search(r"/(20\d{2})/(\d{2})/(\d{2})/", path)
        if match:
            published = f"{match.group(1)}-{match.group(2)}-{match.group(3)}"
    if intro_paragraphs > 1:
        intro = extract_intro_block(soup, selected, limit=intro_limit, max_paragraphs=intro_paragraphs)
    else:
        intro = extract_intro(soup, selected, limit=intro_limit)
    return {
        "title": title,
        "summary": summary,
        "published_at": to_iso(published) if published else None,
        "outline": extract_headings(soup, selected),
        "intro": intro,
    }


def _playwright_html(
    url: str,
    profile: SiteProfile,
    session,
    retries: int,
    timeout_ms: int,
) -> str:
    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        page = session.new_page()
        try:
            session.goto(
                page,
                url,
                wait_until=profile.wait_until,
                settle_ms=profile.settle_ms,
                timeout_ms=timeout_ms,
            )
            return page.content()
        except Exception as exc:  # noqa: BLE001 - retry, then report and skip
            last_exc = exc
            if attempt < retries:
                time.sleep(2)
        finally:
            page.close()
    raise FetchError(url, f"playwright failed: {last_exc}")


def fetch_detail(
    url: str,
    client,
    profile: SiteProfile | None = None,
    *,
    selector: str | None = None,
    retries: int = 2,
    intro_limit: int = 240,
    intro_paragraphs: int = 1,
    playwright_session=None,
    page_timeout_ms: int = 60000,
) -> dict[str, Any]:
    if profile is not None and profile.playwright:
        if playwright_session is None:
            raise RuntimeError("playwright session unavailable")
        html = _playwright_html(url, profile, playwright_session, retries, page_timeout_ms)
    else:
        html = client.get_text(
            url,
            referer=profile.referer if profile else None,
            headers=dict(profile.headers) if profile else None,
            retries=retries,
        )
    return extract_article_html(
        html,
        profile,
        selector=selector,
        path=urlsplit(url).path,
        intro_limit=intro_limit,
        intro_paragraphs=intro_paragraphs,
    )
