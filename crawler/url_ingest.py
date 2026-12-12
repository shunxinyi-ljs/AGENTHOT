"""Single-URL ingestion used by the GitHub Issue trigger."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from . import sites
from .classify import TopicSet, classify_articles
from .extract import extract_intro, meta_content, page_title, soup_of
from .sources import _infer_company
from .util import CST, article_id, clean_text, normalize_url, now_iso, to_iso, truncate


class IngestError(RuntimeError):
    pass


WECHAT_TITLE_PATTERNS = (
    r'<meta[^>]+property="og:title"[^>]+content="([^"]*)"',
    r"var\s+msg_title\s*=\s*'([^']*)'",
    r'var\s+msg_title\s*=\s*"([^"]*)"',
)
WECHAT_ACCOUNT_PATTERNS = (
    r"nick_name:\s*'([^']+)'",
    r'nick_name:\s*"([^"]+)"',
    r'id="js_name"[^>]*>\s*([^<]+?)\s*<',
    r'var\s+nickname\s*=\s*"([^"]*)"',
)
WECHAT_COMPANY_MAP = {
    "得物": "得物", "美团": "美团", "腾讯": "腾讯", "阿里": "阿里", "字节": "字节",
    "小红书": "小红书", "快手": "快手", "滴滴": "滴滴", "携程": "携程", "京东": "京东",
    "网易": "网易", "百度": "百度", "蚂蚁": "蚂蚁", "支付宝": "蚂蚁",
    "哔哩哔哩": "哔哩哔哩", "B站": "哔哩哔哩",
}


def _wechat_timestamp(html: str) -> str:
    match = re.search(r'var\s+(?:ct|create_time)\s*=\s*"(\d{10})"', html)
    if not match:
        return ""
    return to_iso(datetime.fromtimestamp(int(match.group(1)), CST)) or ""


def _wechat_candidate(url: str, html: str, fallback_title: str) -> dict[str, Any]:
    soup = soup_of(html)
    title = ""
    for pattern in WECHAT_TITLE_PATTERNS:
        match = re.search(pattern, html)
        if match and clean_text(match.group(1)):
            title = clean_text(match.group(1))
            break
    if not title:
        title = page_title(soup)
    account = ""
    for pattern in WECHAT_ACCOUNT_PATTERNS:
        match = re.search(pattern, html)
        if match and clean_text(match.group(1)):
            account = clean_text(match.group(1))
            break
    published = meta_content(soup, "article:published_time", "og:release_date") or _wechat_timestamp(html)
    intro = extract_intro(soup, "#js_content", 300)
    if not intro:
        intro = meta_content(soup, "description", "og:description")
    parsed = bool(title)
    if not title:
        title = clean_text(fallback_title)

    candidate = {
        "title": title,
        "url": url,
        "published_at": to_iso(published) if published else None,
        "company": _infer_company(account or title, WECHAT_COMPANY_MAP, "其他"),
        "source": "manual",
        "account": account or "未知公众号",
        "robots_exception": True,
        "manual_status": "parsed" if parsed else "tip",
        "summary": truncate(intro, 180),
        "intro": truncate(intro, 300),
        "outline": [],
        "collected_at": now_iso(),
    }
    candidate["id"] = article_id(url)
    return candidate


def _wechat_fallback(url: str, fallback_title: str) -> dict[str, Any]:
    candidate = {
        "title": clean_text(fallback_title),
        "url": url,
        "published_at": None,
        "company": "其他",
        "source": "manual",
        "account": "未知公众号",
        "robots_exception": True,
        "manual_status": "tip",
        "summary": "",
        "intro": "",
        "outline": [],
        "collected_at": now_iso(),
    }
    candidate["id"] = article_id(url)
    return candidate


def ingest_url(
    url: str,
    client,
    topics: TopicSet,
    *,
    mode: str = "auto",
    title: str = "",
) -> dict[str, Any]:
    url = normalize_url(url)
    parts = urlsplit(url)
    host = parts.netloc.lower()
    if host == "mp.weixin.qq.com":
        # Explicit single-URL exception: one GET, normal UA, no recursion or batching.
        try:
            html = client.get_text(url, check_robots=False, retries=0)
            candidate = _wechat_candidate(url, html, title)
        except Exception:  # noqa: BLE001 - keep the link even when WeChat blocks
            candidate = _wechat_fallback(url, title)
        if candidate.get("manual_status") == "parsed":
            classify_articles([candidate], topics, mode=mode)
        else:
            candidate["tags"] = []
            candidate["tag_status"] = "tip"
            candidate["is_agent"] = None
            candidate["agent_confidence"] = None
        return candidate

    profile = sites.match(host)
    company = profile.company if profile else "其他"
    source = profile.name if profile else "手动提交"

    if profile is not None and profile.playwright:
        from .fetch import PlaywrightSession

        with PlaywrightSession(client.user_agent, client) as sess:
            detail = sites.fetch_detail(url, client, profile, playwright_session=sess)
    else:
        detail = sites.fetch_detail(url, client, profile)

    title = detail["title"]
    if profile is not None and profile.company_map:
        company = _infer_company(title, dict(profile.company_map), company)
    if not title:
        raise IngestError("无法从该链接解析标题，可能页面需要登录或已被删除。")

    candidate = {
        "title": clean_text(title),
        "url": url,
        "published_at": detail["published_at"],
        "company": company,
        "source": source,
        "summary": detail["summary"],
        "outline": [h for h in detail["outline"] if h][:30],
        "collected_at": now_iso(),
    }
    candidate["id"] = article_id(url)
    classify_articles([candidate], topics, mode=mode)
    return candidate
