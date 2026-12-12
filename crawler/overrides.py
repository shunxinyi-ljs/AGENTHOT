"""Manual tag overrides: URL or title hash wins over the LLM."""

from __future__ import annotations

import hashlib
from typing import Any

from .util import load_json, normalize_url, project_root, title_key

OVERRIDES_PATH = project_root() / "config" / "tag-overrides.json"
MAX_TAGS = 3


def title_hash(title: str | None) -> str:
    return hashlib.sha1(title_key(title).encode("utf-8")).hexdigest()[:16]


def load_overrides() -> dict[str, dict[str, list[str]]]:
    data = load_json(OVERRIDES_PATH, default={}) or {}
    urls = {normalize_url(url): list(tags) for url, tags in (data.get("urls") or {}).items()}
    hashes = {str(key): list(tags) for key, tags in (data.get("title_hashes") or {}).items()}
    return {"urls": urls, "title_hashes": hashes}


def override_tags(article: dict[str, Any], overrides: dict[str, dict[str, list[str]]]) -> list[str]:
    tags = overrides["urls"].get(normalize_url(article.get("url") or ""))
    if tags is None:
        tags = overrides["title_hashes"].get(title_hash(article.get("title")))
    return tags or []


def apply_overrides(
    articles: list[dict[str, Any]],
    overrides: dict[str, dict[str, list[str]]],
    allowed: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Force matching articles to done with the configured tags."""
    allowed_set = set(allowed or [])
    hits: list[dict[str, Any]] = []
    for article in articles:
        tags = override_tags(article, overrides)
        if allowed_set:
            tags = [tag for tag in tags if tag in allowed_set]
        if not tags:
            continue
        article["tags"] = tags[:MAX_TAGS]
        article["is_agent"] = True
        article["agent_confidence"] = 1.0
        article["tag_status"] = "done"
        hits.append(article)
    return hits
