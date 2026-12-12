"""Shared helpers for AGENTHOT crawler."""

from __future__ import annotations

import hashlib
import html as html_lib
import json
import re
import unicodedata
from datetime import date, datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

CST = timezone(timedelta(hours=8))

TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "spm", "from", "frompage", "traceid", "policyid", "scene", "srcid",
    "sharer_sharetime", "sharer_shareid", "share_token", "wxshare",
}

DATE_PATTERNS = [
    re.compile(r"(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})[ T](\d{1,2}):(\d{2})(?::(\d{2}))?"),
    re.compile(r"(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})"),
]


def project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def load_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def dump_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    tmp.replace(path)


def clean_text(value: str | None) -> str:
    if not value:
        return ""
    value = html_lib.unescape(value)
    value = re.sub(r"<[^>]+>", " ", value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def title_key(value: str | None) -> str:
    text = unicodedata.normalize("NFKC", value or "").lower()
    return re.sub(r"[\s\W_]+", "", text, flags=re.UNICODE)


def strip_html(value: str | None) -> str:
    return clean_text(value)


def truncate(text: str, length: int = 180) -> str:
    text = clean_text(text)
    if len(text) <= length:
        return text
    cut = text[:length]
    for sep in ("。", "！", "？", "；", ". ", "; "):
        idx = cut.rfind(sep)
        if idx >= length * 0.55:
            return cut[: idx + len(sep)].strip()
    return cut.rstrip("，,、 ") + "…"


def normalize_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        return ""
    if url.startswith("//"):
        url = "https:" + url
    parts = urlsplit(url)
    scheme = parts.scheme or "https"
    netloc = parts.netloc.lower()
    path = parts.path or "/"
    query = parse_qsl(parts.query, keep_blank_values=True)
    host = netloc.split(":")[0]

    if host == "mp.weixin.qq.com":
        keep = {k: v for k, v in query if k in {"__biz", "mid", "idx", "sn"}}
        query = list(keep.items())
    elif host.endswith("infoq.cn"):
        query = [(k, v) for k, v in query if not k.lower().startswith("utm_")]
    elif host.endswith("cloud.tencent.com"):
        query = [
            (k, v) for k, v in query
            if k.lower() not in {"policyid", "traceid", "frompage", "from"}
        ]
    else:
        query = [(k, v) for k, v in query if k.lower() not in TRACKING_PARAMS]

    if host.endswith("tech.dewu.com"):
        query = [(k, v) for k, v in query if k == "id"]
    if host.endswith("ant-ling.com"):
        path = path.rstrip("/") or "/"
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")

    cleaned = urlunsplit((scheme, netloc, path, urlencode(query, doseq=True), ""))
    return cleaned


def article_id(url: str) -> str:
    normalized = normalize_url(url)
    return hashlib.sha1(normalized.encode("utf-8")).hexdigest()[:16]


def parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    try:
        dt = parsedate_to_datetime(raw)
        if dt:
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(CST)
    except (TypeError, ValueError, IndexError):
        pass
    raw2 = raw.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(raw2)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=CST)
        return dt.astimezone(CST)
    except ValueError:
        pass
    for pattern in DATE_PATTERNS:
        match = pattern.search(raw)
        if match:
            groups = [int(g) if g else 0 for g in match.groups()]
            year, month, day = groups[0], groups[1], groups[2]
            hour = groups[3] if len(groups) > 3 else 0
            minute = groups[4] if len(groups) > 4 else 0
            second = groups[5] if len(groups) > 5 else 0
            try:
                return datetime(year, month, day, hour, minute, second, tzinfo=CST)
            except ValueError:
                continue
    return None


def to_iso(value: str | datetime | None, with_time: bool = True) -> str | None:
    dt = value if isinstance(value, datetime) else parse_datetime(value)
    if not dt:
        return None
    if not with_time:
        return dt.strftime("%Y-%m-%d")
    return dt.isoformat(timespec="seconds")


def date_only(value: str | None) -> date | None:
    dt = parse_datetime(value)
    return dt.date() if dt else None


def in_window(published_at: str | None, since: str) -> bool:
    pub = date_only(published_at)
    if not pub:
        return False
    return pub >= date.fromisoformat(since)


def now_iso() -> str:
    return datetime.now(CST).isoformat(timespec="seconds")


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = re.sub(r"[^\w\s-]", "", text, flags=re.UNICODE).strip().lower()
    text = re.sub(r"[\s_-]+", "-", text)
    return text[:60] or "topic"


def contains_any(text: str, needles: Iterable[str]) -> bool:
    low = (text or "").lower()
    return any(n.lower() in low for n in needles if n)


def unique_keep_order(items: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        key = item.strip()
        if key and key not in seen:
            seen.add(key)
            out.append(key)
    return out
