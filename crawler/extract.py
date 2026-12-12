"""HTML / RSS extraction helpers."""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from typing import Any

from bs4 import BeautifulSoup

from .util import clean_text, truncate, unique_keep_order

CONTENT_NS = {"content": "http://purl.org/rss/1.0/modules/content/"}


def soup_of(html: str) -> BeautifulSoup:
    return BeautifulSoup(html or "", "lxml")


def select_text(node, selector: str) -> str:
    if not selector:
        return ""
    found = node.select_one(selector)
    return clean_text(found.get_text(" ", strip=True)) if found else ""


def meta_content(soup: BeautifulSoup, *names: str) -> str:
    for name in names:
        tag = soup.find("meta", attrs={"property": name}) or soup.find("meta", attrs={"name": name})
        if tag and tag.get("content"):
            return clean_text(tag.get("content"))
    return ""


def page_title(soup: BeautifulSoup) -> str:
    for selector in ("h1", "meta[property='og:title']", "title"):
        if selector.startswith("meta"):
            tag = soup.select_one(selector)
            if tag and tag.get("content"):
                return clean_text(tag.get("content"))
        else:
            tag = soup.select_one(selector)
            if tag:
                text = clean_text(tag.get_text(" ", strip=True))
                if text:
                    return text
    return ""


def extract_headings(soup: BeautifulSoup, selector: str | None = None, limit: int = 30) -> list[str]:
    root = soup.select_one(selector) if selector else soup
    if not root:
        return []
    headings = []
    for tag in root.select("h2, h3"):
        text = clean_text(tag.get_text(" ", strip=True))
        text = re.sub(r"^[#\d\.\s、]+", "", text) if len(text) > 2 else text
        if 2 <= len(text) <= 90:
            headings.append(text)
    return unique_keep_order(headings)[:limit]


def headings_from_markdown(markdown: str, limit: int = 30) -> list[str]:
    headings = []
    for line in (markdown or "").splitlines():
        match = re.match(r"^(#{2,3})\s+(.+?)\s*#*\s*$", line.strip())
        if match:
            text = clean_text(match.group(2))
            text = re.sub(r"[*_`~]", "", text)
            if 2 <= len(text) <= 90:
                headings.append(text)
    return unique_keep_order(headings)[:limit]


def headings_from_tencent_content(content: Any, limit: int = 30) -> list[str]:
    """Tencent articles use either markdown or a Draft.js block dict."""
    if isinstance(content, str):
        return headings_from_markdown(content, limit)
    if isinstance(content, dict):
        block_types = {"header-one", "header-two", "header-three"}
        headings = []
        for block in content.get("blocks", []):
            if not isinstance(block, dict) or block.get("type") not in block_types:
                continue
            text = clean_text(block.get("text", ""))
            if 2 <= len(text) <= 90:
                headings.append(text)
        return unique_keep_order(headings)[:limit]
    return []


INTRO_SKIP_PREFIXES = ("图", "表", "来源", "编辑", "责编", "作者", "关注", "扫码", "点击", "本文", "声明", "原标题")


def _usable_intro(text: str) -> bool:
    if len(text) < 40:
        return False
    if text.startswith(INTRO_SKIP_PREFIXES):
        return False
    return not re.match(r"^(图|表)\s*\d", text)


def extract_intro(soup: BeautifulSoup, selector: str | None = None, limit: int = 240) -> str:
    if selector:
        root = soup.select_one(selector)
    else:
        root = soup.select_one("article") or soup.select_one("main") or soup
    if root:
        for p in root.select("p"):
            text = clean_text(p.get_text(" ", strip=True))
            if _usable_intro(text):
                return truncate(text, limit)
    desc = meta_content(soup, "description", "og:description", "twitter:description")
    return truncate(desc, limit) if desc else ""


def extract_intro_block(
    soup: BeautifulSoup,
    selector: str | None = None,
    limit: int = 500,
    max_paragraphs: int = 4,
) -> str:
    """Collect consecutive lead paragraphs to give classification more context."""
    if selector:
        root = soup.select_one(selector)
    else:
        root = soup.select_one("article") or soup.select_one("main") or soup
    parts: list[str] = []
    if root:
        for p in root.select("p"):
            text = clean_text(p.get_text(" ", strip=True))
            if not _usable_intro(text) or text in parts:
                continue
            parts.append(text)
            if len(" ".join(parts)) >= limit or len(parts) >= max_paragraphs:
                break
    if parts:
        return truncate(" ".join(parts), limit)
    desc = meta_content(soup, "description", "og:description", "twitter:description")
    return truncate(desc, limit) if desc else ""


def extract_summary(soup: BeautifulSoup, selector: str | None = None, limit: int = 180) -> str:
    if selector:
        node = soup.select_one(selector)
        if node:
            paragraphs = [clean_text(p.get_text(" ", strip=True)) for p in node.select("p")]
            paragraphs = [p for p in paragraphs if len(p) >= 30]
            if paragraphs:
                return truncate(paragraphs[0], limit)
    desc = meta_content(
        soup,
        "description",
        "og:description",
        "twitter:description",
    )
    return truncate(desc, limit) if desc else ""


def parse_rss(xml_bytes: bytes) -> list[dict[str, Any]]:
    root = ET.fromstring(xml_bytes)
    channel = root.find("channel") if root.tag.lower() == "rss" else root
    if channel is None:
        return []
    items = []
    for item in channel.findall("item"):
        content = item.find("content:encoded", CONTENT_NS)
        items.append(
            {
                "title": clean_text(item.findtext("title")),
                "link": (item.findtext("link") or "").strip(),
                "pubDate": (item.findtext("pubDate") or item.findtext("dc:date") or "").strip(),
                "description": item.findtext("description") or "",
                "content": content.text if content is not None else "",
                "guid": (item.findtext("guid") or "").strip(),
            }
        )
    return items


def next_data_json(html: str) -> dict[str, Any] | None:
    soup = soup_of(html)
    script = soup.find("script", id="__NEXT_DATA__")
    if not script or not script.string:
        return None
    try:
        return json.loads(script.string)
    except json.JSONDecodeError:
        return None


def tencent_article_from_html(html: str) -> dict[str, str]:
    """Extract Tencent Cloud article title/content/date from __NEXT_DATA__."""
    data = next_data_json(html) or {}
    result: dict[str, str] = {}
    try:
        fallback = data.get("props", {}).get("pageProps", {}).get("fallback", {})
        for value in fallback.values():
            if not isinstance(value, dict):
                continue
            info = value.get("articleInfo") or {}
            if info:
                result["title"] = clean_text(info.get("title") or "")
                result["content"] = info.get("content") or ""
                result["summary"] = clean_text(info.get("summary") or info.get("abstract") or "")
                result["published_at"] = info.get("publishTime") or info.get("createTime") or ""
                break
    except AttributeError:
        pass

    soup = soup_of(html)
    if not result.get("title"):
        result["title"] = page_title(soup)
    if not result.get("summary"):
        result["summary"] = meta_content(soup, "description", "og:description")
    if not result.get("published_at"):
        result["published_at"] = meta_content(soup, "subjectTime", "article:published_time")
    return result


def first_paragraph_from_content(content_html: str, limit: int = 180) -> str:
    soup = soup_of(content_html)
    for p in soup.select("p"):
        text = clean_text(p.get_text(" ", strip=True))
        if len(text) >= 30:
            return truncate(text, limit)
    return ""


def intro_from_tencent(content: Any, limit: int = 240) -> str:
    if isinstance(content, str):
        for block in re.split(r"\n{2,}", content):
            text = clean_text(re.sub(r"^[#>*\-\d\.\s]+", "", block))
            if _usable_intro(text):
                return truncate(text, limit)
        return ""
    if isinstance(content, dict):
        for block in content.get("blocks", []):
            if not isinstance(block, dict) or block.get("type") not in ("unstyled", "paragraph"):
                continue
            text = clean_text(block.get("text", ""))
            if _usable_intro(text):
                return truncate(text, limit)
    return ""
