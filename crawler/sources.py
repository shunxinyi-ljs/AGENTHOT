"""Source adapters for AGENTHOT.

Only public list/RSS pages are fetched. Article detail pages are read solely to
extract h2/h3 outlines and short metadata; full bodies are never stored.
"""

from __future__ import annotations

import logging
import re
import time
from datetime import datetime
from typing import Any
from urllib.parse import urljoin, urlsplit

from .extract import (
    extract_headings,
    extract_intro,
    extract_intro_block,
    extract_summary,
    first_paragraph_from_content,
    intro_from_tencent,
    headings_from_markdown,
    headings_from_tencent_content,
    page_title,
    parse_rss,
    soup_of,
    tencent_article_from_html,
)
from .fetch import FetchError, PlaywrightSession, PoliteClient
from .util import CST, clean_text, normalize_url, to_iso, truncate, unique_keep_order

log = logging.getLogger("agentbot.sources")


def make_candidate(
    source: dict[str, Any],
    *,
    title: str,
    url: str,
    published_at: str | None,
    summary: str = "",
    company: str | None = None,
    **extra: Any,
) -> dict[str, Any]:
    return {
        "title": clean_text(title),
        "url": normalize_url(url),
        "published_at": to_iso(published_at) if published_at else None,
        "company": company or source["company"],
        "source": source["name"],
        "summary": truncate(summary) if summary else "",
        "outline": [],
        "_source_id": source["id"],
        **extra,
    }


# ---------------------------------------------------------------------------
# Meituan: single archive page (all posts) + date parsed from URL
# ---------------------------------------------------------------------------
def crawl_meituan(source: dict[str, Any], client: PoliteClient) -> list[dict[str, Any]]:
    html = client.get_text(source["list_url"])
    soup = soup_of(html)
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for anchor in soup.select("a[href^='/20'][href$='.html']"):
        href = anchor.get("href") or ""
        match = re.search(r"/(20\d{2})/(\d{2})/(\d{2})/", href)
        if not match:
            continue
        title = clean_text(anchor.get_text(" ", strip=True))
        if len(title) < 6:
            continue
        url = normalize_url(urljoin(source["list_url"], href))
        if url in seen:
            continue
        seen.add(url)
        published = f"{match.group(1)}-{match.group(2)}-{match.group(3)}"
        out.append(make_candidate(source, title=title, url=url, published_at=published))
    log.info("meituan: %d unique archive entries", len(out))
    return out


# ---------------------------------------------------------------------------
# Dewu: Nuxt SSR list, ?page=N
# ---------------------------------------------------------------------------
def crawl_dewu(source: dict[str, Any], client: PoliteClient) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    pattern = source["list_url"]
    for page in range(1, int(source.get("max_pages", 3)) + 1):
        url = pattern.format(page=page) if page > 1 else pattern.split("?")[0]
        html = client.get_text(url)
        soup = soup_of(html)
        items = soup.select("li.article-item")
        new_count = 0
        for item in items:
            link = item.select_one("h3 a[href]")
            if not link:
                continue
            title = clean_text(link.get_text(" ", strip=True))
            href = normalize_url(urljoin(source["list_url"], link.get("href") or ""))
            if not title or href in seen:
                continue
            seen.add(href)
            new_count += 1
            date_text = ""
            spans = item.select("p.other span")
            for span in spans:
                if re.search(r"20\d{2}-\d{2}-\d{2}", span.get_text(" ", strip=True)):
                    date_text = span.get_text(" ", strip=True)
                    break
            desc_node = item.select_one("p.description")
            summary = clean_text(desc_node.get_text(" ", strip=True)) if desc_node else ""
            out.append(
                make_candidate(
                    source,
                    title=title,
                    url=href,
                    published_at=date_text,
                    summary=summary,
                )
            )
        log.info("dewu page %d: %d items (%d new)", page, len(items), new_count)
        if new_count == 0:
            break
        time.sleep(0.2)
    return out


# ---------------------------------------------------------------------------
# Ant Ling: static card list (mostly WeChat mirrors)
# ---------------------------------------------------------------------------
def crawl_antling(source: dict[str, Any], client: PoliteClient) -> list[dict[str, Any]]:
    html = client.get_text(source["list_url"])
    soup = soup_of(html)
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for card in soup.select("a.group[href]"):
        href = card.get("href") or ""
        if not (href.startswith("https://mp.weixin.qq.com") or href.startswith("/zh-CN/blogs/")):
            continue
        title_node = card.select_one("p")
        title = clean_text(title_node.get_text(" ", strip=True)) if title_node else ""
        if len(title) < 4:
            continue
        date_text = ""
        for span in card.select("span"):
            text = span.get_text(" ", strip=True)
            if re.search(r"20\d{2}-\d{2}-\d{2}", text):
                date_text = text
                break
        url = normalize_url(urljoin(source["list_url"], href))
        if url in seen:
            continue
        seen.add(url)
        out.append(
            make_candidate(
                source,
                title=title,
                url=url,
                published_at=date_text,
            )
        )
    log.info("antling: %d entries", len(out))
    return out


# ---------------------------------------------------------------------------
# Tencent Hunyuan: cards have no anchors; Playwright clicks each card
# ---------------------------------------------------------------------------
def crawl_hunyuan(source: dict[str, Any], client: PoliteClient) -> list[dict[str, Any]]:
    from playwright.sync_api import TimeoutError as PWTimeout

    max_items = int(source.get("max_items", 12))
    cards_meta: list[dict[str, Any]] = []
    out: list[dict[str, Any]] = []

    with PlaywrightSession(client.user_agent, client) as sess:
        page = sess.new_page()
        sess.goto(page, source["list_url"], wait_until="networkidle", settle_ms=1500)
        cards = page.locator("article.research-featured__card")
        count = min(cards.count(), max_items)
        log.info("hunyuan: %d cards visible", count)
        for idx in range(count):
            card = cards.nth(idx)
            text = card.inner_text()
            match = re.search(r"20\d{2}-\d{2}-\d{2}", text)
            title_node = card.locator("h3").first
            title = clean_text(title_node.inner_text()) if title_node.count() else ""
            desc_node = card.locator(".research-featured__desc").first
            desc = clean_text(desc_node.inner_text()) if desc_node.count() else ""
            cards_meta.append(
                {
                    "index": idx,
                    "title": title,
                    "published_at": match.group(0) if match else "",
                    "summary": desc,
                }
            )

        for meta in cards_meta:
            if not meta["title"]:
                continue
            card = page.locator("article.research-featured__card").nth(meta["index"])
            try:
                card.click()
                page.wait_for_timeout(1800)
                detail_url = page.url.split("?")[0]
                headings = []
                for tag in page.locator("main h2, main h3").all()[:30]:
                    text = clean_text(tag.inner_text())
                    if 2 <= len(text) <= 90:
                        headings.append(text)
                summary = meta["summary"]
                if not summary:
                    paragraphs = page.locator("main p").all()[:5]
                    for p in paragraphs:
                        text = clean_text(p.inner_text())
                        if len(text) >= 30:
                            summary = text
                            break
                candidate = make_candidate(
                    source,
                    title=meta["title"],
                    url=detail_url,
                    published_at=meta["published_at"],
                    summary=summary,
                )
                candidate["outline"] = unique_keep_order(headings)[:20]
                candidate["_skip_detail"] = True
                out.append(candidate)
                page.go_back(wait_until="domcontentloaded")
                page.wait_for_timeout(1200)
            except PWTimeout as exc:
                log.warning("hunyuan card %s timeout: %s", meta["index"], exc)
                try:
                    page.goto(source["list_url"], wait_until="networkidle", timeout=45000)
                    page.wait_for_timeout(1000)
                except Exception:  # noqa: BLE001
                    break
            except Exception as exc:  # noqa: BLE001
                log.warning("hunyuan card %s failed: %s", meta["index"], exc)
                try:
                    page.goto(source["list_url"], wait_until="networkidle", timeout=45000)
                    page.wait_for_timeout(1000)
                except Exception:  # noqa: BLE001
                    break
    return out


# ---------------------------------------------------------------------------
# Aliyun community feed: official accounts + marketing filter
# ---------------------------------------------------------------------------
def _is_official(author: str, whitelist: list[str]) -> bool:
    author = (author or "").strip()
    return any(author == name or author.startswith(name) for name in whitelist)


def crawl_aliyun(source: dict[str, Any], client: PoliteClient, whitelist: list[str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    pattern = source["list_url"]
    pages = int(source.get("max_pages", 10))
    for page in range(1, pages + 1):
        url = pattern.format(page=page) if page > 1 else pattern.split("?")[0]
        html = client.get_text(url)
        soup = soup_of(html)
        items = soup.select("li.feed-item.feed-article")
        for item in items:
            author_node = item.select_one(".feed-article-username")
            title_node = item.select_one("p.feed-article-title")
            link = item.select_one("a[href^='/article/']")
            if not (author_node and title_node and link):
                continue
            author = clean_text(author_node.get_text(" ", strip=True))
            if source.get("official_only") and not _is_official(author, whitelist):
                continue
            title = clean_text(title_node.get_text(" ", strip=True))
            href = normalize_url(urljoin("https://developer.aliyun.com", link.get("href") or ""))
            if not title or href in seen:
                continue
            seen.add(href)
            date_node = item.select_one(".feed-article-time")
            out.append(
                make_candidate(
                    source,
                    title=title,
                    url=href,
                    published_at=clean_text(date_node.get_text(" ", strip=True)) if date_node else "",
                    company="阿里",
                    _author=author,
                )
            )
        log.info("aliyun feed page %d: %d items, %d official kept", page, len(items), len(out))
    return out


# ---------------------------------------------------------------------------
# Tencent Cloud developer community (SSR with Referer)
# ---------------------------------------------------------------------------
def crawl_tencent(source: dict[str, Any], client: PoliteClient) -> list[dict[str, Any]]:
    html = client.get_text(
        source["list_url"],
        referer=source.get("referer"),
        headers=source.get("headers"),
    )
    soup = soup_of(html)
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for card in soup.select(".cdc-article-panel-response2"):
        title_node = card.select_one(".cdc-article-panel-response2__title-text")
        link = card.select_one("a.cdc-article-panel-response2__title[href]")
        if not (title_node and link):
            continue
        title = clean_text(title_node.get_text(" ", strip=True))
        href = normalize_url(urljoin("https://cloud.tencent.com", link.get("href") or ""))
        if not title or href in seen:
            continue
        seen.add(href)
        infos = card.select_one(".cdc-article-panel-response2__infos")
        info_text = infos.get_text(" | ", strip=True) if infos else ""
        date_match = re.search(r"20\d{2}-\d{2}-\d{2}", info_text)
        author_node = card.select_one(".cdc-article-panel-response2__user")
        desc_node = card.select_one(".cdc-article-panel-response2__desc")
        out.append(
            make_candidate(
                source,
                title=title,
                url=href,
                published_at=date_match.group(0) if date_match else "",
                summary=clean_text(desc_node.get_text(" ", strip=True)) if desc_node else "",
                company="腾讯",
                _author=clean_text(author_node.get_text(" ", strip=True)) if author_node else "",
            )
        )
    log.info("tencent: %d cards", len(out))
    return out


# ---------------------------------------------------------------------------
# InfoQ RSS
# ---------------------------------------------------------------------------
def _infer_company(text: str, mapping: dict[str, str], default: str) -> str:
    for needle, company in mapping.items():
        if needle.lower() in (text or "").lower():
            return company
    return default


def crawl_infoq(source: dict[str, Any], client: PoliteClient) -> list[dict[str, Any]]:
    xml_bytes = client.get_bytes(source["rss"])
    items = parse_rss(xml_bytes)
    out: list[dict[str, Any]] = []
    for item in items:
        title = item["title"]
        if not title or not item["link"]:
            continue
        summary = clean_text(item.get("description"))
        if summary.startswith("点击查看原文") or summary == "阅读原文":
            summary = ""
        company = _infer_company(title, source.get("company_map", {}), source["company"])
        out.append(
            make_candidate(
                source,
                title=title,
                url=item["link"],
                published_at=item.get("pubDate"),
                summary=summary,
                company=company,
            )
        )
    log.info("infoq: %d RSS items", len(out))
    return out


# ---------------------------------------------------------------------------
# WeChat RSS (wechat2rss public feeds)
# ---------------------------------------------------------------------------
def crawl_wechat_rss(source: dict[str, Any], client: PoliteClient) -> list[dict[str, Any]]:
    xml_bytes = client.get_bytes(source["rss"])
    items = parse_rss(xml_bytes)
    out: list[dict[str, Any]] = []
    for item in items:
        title = item["title"]
        if not title or not item["link"]:
            continue
        content_html = item.get("content") or ""
        summary = clean_text(item.get("description"))
        if not summary and content_html:
            summary = first_paragraph_from_content(content_html)
        outline = extract_headings(soup_of(content_html)) if content_html else []
        candidate = make_candidate(
            source,
            title=title,
            url=item["link"],
            published_at=item.get("pubDate"),
            summary=summary,
            _skip_detail=True,
        )
        candidate["outline"] = outline[:20]
        candidate["intro"] = first_paragraph_from_content(content_html, 240) or summary
        out.append(candidate)
    log.info("wechat rss %s: %d items", source["id"], len(out))
    return out


# ---------------------------------------------------------------------------
# Juejin public user article list (api.juejin.cn, anonymous)
# ---------------------------------------------------------------------------
def crawl_juejin(source: dict[str, Any], client: PoliteClient) -> list[dict[str, Any]]:
    api = source.get("api", "https://api.juejin.cn/content_api/v1/article/query_list")
    cursor = "0"
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for page in range(1, int(source.get("max_pages", 2)) + 1):
        payload = {
            "cursor": cursor,
            "id_type": 0,
            "limit": int(source.get("page_size", 20)),
            "sort_type": int(source.get("sort_type", 2)),
            "user_id": source["user_id"],
        }
        data = client.post_json(api, payload)
        rows = data.get("data") or []
        for row in rows:
            info = row.get("article_info") or {}
            aid = str(info.get("article_id") or "")
            title = clean_text(info.get("title"))
            if not aid or not title or aid in seen:
                continue
            seen.add(aid)
            ctime = int(info.get("ctime") or 0)
            published = to_iso(datetime.fromtimestamp(ctime, CST)) if ctime else None
            brief = clean_text(info.get("brief_content"))
            candidate = make_candidate(
                source,
                title=title,
                url=f"https://juejin.cn/post/{aid}",
                published_at=published,
                summary=brief,
                company=source["company"],
                _skip_detail=True,
            )
            candidate["intro"] = truncate(brief, 240)
            out.append(candidate)
        log.info("juejin %s page %d: %d items", source["id"], page, len(rows))
        if not data.get("has_more"):
            break
        cursor = str(data.get("cursor") or "")
        if not cursor or cursor == "0":
            break
    return out


# ---------------------------------------------------------------------------
# Detail enrichment (outline + optional summary)
# ---------------------------------------------------------------------------
def enrich_candidate(
    candidate: dict[str, Any],
    source: dict[str, Any],
    client: PoliteClient,
    *,
    force_intro: bool = False,
    retries: int = 2,
    intro_limit: int = 240,
    intro_paragraphs: int = 1,
) -> None:
    if candidate.get("_skip_detail") or (candidate.get("outline") and not force_intro):
        return
    url = candidate["url"]
    host = urlsplit(url).netloc.lower()
    if host == "mp.weixin.qq.com":
        candidate["_detail_note"] = "mp.weixin.qq.com robots.txt 禁止抓取，未取正文大纲"
        return
    if not url:
        return
    try:
        if source["adapter"] == "infoq":
            html = client.get_text(url, retries=retries)
            soup = soup_of(html)
            if not candidate.get("summary"):
                candidate["summary"] = extract_summary(soup)
            candidate["outline"] = extract_headings(soup)
            if intro_paragraphs > 1:
                candidate["intro"] = extract_intro_block(soup, limit=intro_limit, max_paragraphs=intro_paragraphs)
            else:
                candidate["intro"] = extract_intro(soup, limit=intro_limit)
            return

        if source["adapter"] == "tencent_community":
            html = client.get_text(
                url,
                referer=source.get("referer"),
                headers=source.get("headers"),
                retries=retries,
            )
            data = tencent_article_from_html(html)
            candidate["outline"] = headings_from_tencent_content(data.get("content", ""))
            candidate["intro"] = intro_from_tencent(data.get("content", ""), limit=intro_limit)
            if not candidate.get("summary"):
                candidate["summary"] = truncate(data.get("summary") or "")
            if not candidate.get("published_at") and data.get("published_at"):
                candidate["published_at"] = to_iso(data["published_at"])
            return

        html = client.get_text(url, retries=retries)
        soup = soup_of(html)
        candidate["outline"] = extract_headings(soup, source.get("content_selector"))
        if intro_paragraphs > 1:
            candidate["intro"] = extract_intro_block(
                soup, source.get("content_selector"), limit=intro_limit, max_paragraphs=intro_paragraphs
            )
        else:
            candidate["intro"] = extract_intro(soup, source.get("content_selector"), limit=intro_limit)
        if not candidate.get("summary"):
            candidate["summary"] = extract_summary(soup, source.get("content_selector"))
        if not candidate.get("title") or len(candidate["title"]) < 4:
            candidate["title"] = page_title(soup)
    except FetchError as exc:
        candidate["_detail_error"] = str(exc)
        log.warning("detail failed for %s: %s", url, exc)
    except Exception as exc:  # noqa: BLE001
        candidate["_detail_error"] = str(exc)
        log.warning("detail parse failed for %s: %s", url, exc)


CRAWLERS = {
    "meituan": crawl_meituan,
    "dewu": crawl_dewu,
    "antling": crawl_antling,
    "hunyuan": crawl_hunyuan,
    "aliyun_feed": crawl_aliyun,
    "tencent_community": crawl_tencent,
    "infoq": crawl_infoq,
    "wechat_rss": crawl_wechat_rss,
    "juejin": crawl_juejin,
}


def crawl_source(source: dict[str, Any], client: PoliteClient, whitelist: list[str]) -> list[dict[str, Any]]:
    adapter = source.get("adapter")
    fn = CRAWLERS.get(adapter)
    if not fn:
        raise ValueError(f"unknown adapter: {adapter}")
    if adapter == "aliyun_feed":
        return fn(source, client, whitelist)
    return fn(source, client)
