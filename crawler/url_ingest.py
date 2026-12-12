"""Single-URL ingestion used by the GitHub Issue trigger."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from .classify import TopicSet, classify_articles
from .extract import (
    extract_headings,
    extract_summary,
    headings_from_tencent_content,
    meta_content,
    page_title,
    soup_of,
    tencent_article_from_html,
)
from .sources import _infer_company
from .util import clean_text, normalize_url, now_iso, to_iso, truncate


class IngestError(RuntimeError):
    pass


RULES: list[dict[str, Any]] = [
    {
        "suffix": "tech.meituan.com",
        "company": "美团",
        "source": "美团技术团队",
        "content_selector": ".vp-page-content",
        "date_from_path": True,
    },
    {
        "suffix": "tech.dewu.com",
        "company": "得物",
        "source": "得物技术",
        "content_selector": "#articleCont",
    },
    {
        "suffix": "developer.ant-ling.com",
        "company": "蚂蚁",
        "source": "蚂蚁百灵 Ling 博客",
        "content_selector": ".prose",
    },
    {
        "suffix": "developer.aliyun.com",
        "company": "阿里",
        "source": "阿里云开发者社区",
        "content_selector": ".article-inner.markdown-body",
    },
    {
        "suffix": "cloud.tencent.com",
        "company": "腾讯",
        "source": "腾讯云开发者社区",
        "content_selector": None,
    },
    {
        "suffix": "hunyuan.tencent.com",
        "company": "腾讯",
        "source": "腾讯混元研究博客",
        "content_selector": "main",
        "playwright": True,
    },
    {
        "suffix": "infoq.cn",
        "company": "InfoQ",
        "source": "InfoQ 中文站",
        "content_selector": None,
        "company_map": {
            "快手": "快手", "小红书": "小红书", "滴滴": "滴滴", "携程": "携程",
            "京东": "京东", "美团": "美团", "字节": "字节", "腾讯": "腾讯",
            "阿里": "阿里", "百度": "百度", "蚂蚁": "蚂蚁", "网易": "网易",
            "哔哩哔哩": "哔哩哔哩", "B站": "哔哩哔哩", "货拉拉": "货拉拉",
            "得物": "得物", "拼多多": "拼多多", "Shopee": "Shopee",
        },
    },
]


def _find_rule(host: str) -> dict[str, Any] | None:
    for rule in RULES:
        if host == rule["suffix"] or host.endswith("." + rule["suffix"]):
            return rule
    return None


def _guess_date_from_html(html: str) -> str:
    match = re.search(r'"publish(?:ed)?(?:At|Time|_time)"\s*:\s*"([^"]+)"', html)
    if match:
        return match.group(1)
    match = re.search(r"20\d{2}-\d{2}-\d{2}[ T]\d{2}:\d{2}", html)
    if match:
        return match.group(0)
    match = re.search(r"20\d{2}-\d{2}-\d{2}", html)
    return match.group(0) if match else ""


def ingest_url(url: str, client, topics: TopicSet, *, mode: str = "auto") -> dict[str, Any]:
    url = normalize_url(url)
    parts = urlsplit(url)
    host = parts.netloc.lower()
    if host == "mp.weixin.qq.com":
        raise IngestError(
            "mp.weixin.qq.com 的 robots.txt 禁止抓取，无法自动获取标题与大纲；请改用可获得正文的链接。"
        )

    rule = _find_rule(host) or {}
    company = rule.get("company", "其他")
    source = rule.get("source", "手动提交")
    summary = ""
    outline: list[str] = []
    published = ""
    title = ""

    if rule.get("suffix") == "cloud.tencent.com":
        html = client.get_text(url, referer="https://cloud.tencent.com/")
        data = tencent_article_from_html(html)
        title = data.get("title", "")
        summary = truncate(data.get("summary", ""))
        published = data.get("published_at") or ""
        outline = headings_from_tencent_content(data.get("content", ""))
    elif rule.get("playwright"):
        from .fetch import PlaywrightSession

        with PlaywrightSession(client.user_agent, client) as sess:
            page = sess.new_page()
            sess.goto(page, url, wait_until="networkidle", settle_ms=2000)
            title = clean_text(page.locator("h1").first.inner_text()) if page.locator("h1").count() else page.title()
            headings = []
            for tag in page.locator("main h2, main h3").all()[:30]:
                text = clean_text(tag.inner_text())
                if 2 <= len(text) <= 90:
                    headings.append(text)
            outline = headings
            for p in page.locator("main p").all()[:5]:
                text = clean_text(p.inner_text())
                if len(text) >= 30:
                    summary = truncate(text)
                    break
    else:
        html = client.get_text(url)
        soup = soup_of(html)
        title = page_title(soup)
        summary = extract_summary(soup, rule.get("content_selector"))
        published = meta_content(soup, "article:published_time", "publishdate", "pubdate")
        if not published:
            published = _guess_date_from_html(html)
        outline = extract_headings(soup, rule.get("content_selector"))
        if rule.get("date_from_path"):
            match = re.search(r"/(20\d{2})/(\d{2})/(\d{2})/", parts.path)
            if match:
                published = f"{match.group(1)}-{match.group(2)}-{match.group(3)}"

    if rule.get("company_map"):
        company = _infer_company(title, rule["company_map"], company)
    if not title:
        raise IngestError("无法从该链接解析标题，可能页面需要登录或已被删除。")

    candidate = {
        "title": clean_text(title),
        "url": url,
        "published_at": to_iso(published) if published else None,
        "company": company,
        "source": source,
        "summary": summary,
        "outline": [h for h in outline if h][:30],
        "collected_at": now_iso(),
    }
    from .util import article_id

    candidate["id"] = article_id(url)
    classify_articles([candidate], topics, mode=mode)
    return candidate
