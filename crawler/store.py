"""Article dataset merge / dedupe / statistics."""

from __future__ import annotations

from collections import Counter
from typing import Any

from .util import article_id, dump_json, load_json, now_iso, project_root

DATA_PATH = project_root() / "data" / "articles.json"
PUBLIC_FIELDS = (
    "id", "company", "source", "account", "title", "url", "published_at", "intro",
    "outline", "summary", "tags", "tag_status", "is_agent", "agent_confidence", "agent_reason",
    "confidence", "relevance_confidence",
    "robots_exception", "manual_status", "collected_at", "favorite",
)


def load_articles(path=None) -> list[dict[str, Any]]:
    data = load_json(path or DATA_PATH, default=[])
    if isinstance(data, dict):
        data = data.get("articles", [])
    articles = []
    for row in data:
        if not isinstance(row, dict) or not row.get("url"):
            continue
        row.setdefault("id", article_id(row["url"]))
        if (row.get("summary") or "").startswith("点击查看原文"):
            row["summary"] = ""
        articles.append(row)
    return articles


def _clean_record(candidate: dict[str, Any], collected_at: str) -> dict[str, Any]:
    intro = (candidate.get("intro") or "").strip()
    record = {
        "id": candidate.get("id") or article_id(candidate["url"]),
        "company": candidate.get("company") or "其他",
        "source": candidate.get("source") or "",
        "account": (candidate.get("account") or "").strip(),
        "title": (candidate.get("title") or "").strip(),
        "url": candidate.get("url") or "",
        "published_at": candidate.get("published_at"),
        "intro": intro[:300],
        "outline": [h for h in candidate.get("outline", []) if h][:30],
        "summary": "" if (candidate.get("summary") or "").strip().startswith("点击查看原文") else (candidate.get("summary") or "").strip(),
        "tags": [t for t in candidate.get("tags", []) if t][:3],
        "tag_status": candidate.get("tag_status") or "pending_relevance",
        "is_agent": candidate.get("is_agent"),
        "agent_confidence": candidate.get("agent_confidence"),
        "agent_reason": (candidate.get("agent_reason") or "").strip()[:120],
        "robots_exception": bool(candidate.get("robots_exception")),
        "manual_status": candidate.get("manual_status") or "",
        "collected_at": candidate.get("collected_at") or collected_at,
        "favorite": bool(candidate.get("favorite")),
    }
    if candidate.get("confidence") == "low":
        record["confidence"] = "low"
    if candidate.get("relevance_confidence") == "low":
        record["relevance_confidence"] = "low"
    return {k: record[k] for k in PUBLIC_FIELDS if k in record}


def merge_articles(existing: list[dict[str, Any]], candidates: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    collected_at = now_iso()
    index = {row.get("id") or article_id(row["url"]): row for row in existing}
    stats = {"new": 0, "updated": 0, "unchanged": 0}

    for candidate in candidates:
        record = _clean_record(candidate, collected_at)
        old = index.get(record["id"])
        if old is None:
            index[record["id"]] = record
            stats["new"] += 1
            continue

        changed = False
        for field in ("company", "source", "account", "title", "url", "published_at", "intro", "summary"):
            value = record.get(field)
            if value and value != old.get(field):
                old[field] = value
                changed = True
        if record.get("robots_exception"):
            old["robots_exception"] = True
        if record.get("manual_status") and record["manual_status"] != old.get("manual_status"):
            old["manual_status"] = record["manual_status"]
            changed = True
        if record["tags"] != (old.get("tags") or []):
            old["tags"] = record["tags"]
            changed = True
        if record.get("tag_status") and record["tag_status"] != old.get("tag_status"):
            old["tag_status"] = record["tag_status"]
            changed = True
        if record.get("is_agent") is not None and record["is_agent"] != old.get("is_agent"):
            old["is_agent"] = record["is_agent"]
            changed = True
        if record.get("agent_confidence") is not None and record["agent_confidence"] != old.get("agent_confidence"):
            old["agent_confidence"] = record["agent_confidence"]
            changed = True
        if record.get("agent_reason") and record["agent_reason"] != old.get("agent_reason"):
            old["agent_reason"] = record["agent_reason"]
            changed = True
        if record.get("tag_status") in ("done", "tip"):
            for field in ("confidence", "relevance_confidence"):
                value = record.get(field)
                if value and value != old.get(field):
                    old[field] = value
                    changed = True
                elif not value and field in old:
                    del old[field]
                    changed = True
        if len(record["outline"]) > len(old.get("outline") or []):
            old["outline"] = record["outline"]
            changed = True
        if changed:
            stats["updated"] += 1
        else:
            stats["unchanged"] += 1

    merged = list(index.values())
    merged.sort(
        key=lambda row: (row.get("published_at") or "", row.get("collected_at") or ""),
        reverse=True,
    )
    return merged, stats


def save_articles(articles: list[dict[str, Any]], path=None) -> None:
    dump_json(path or DATA_PATH, articles)


def dataset_stats(articles: list[dict[str, Any]]) -> dict[str, Any]:
    companies = Counter(row.get("company") or "其他" for row in articles)
    tags = Counter(tag for row in articles for tag in (row.get("tags") or []))
    sources = Counter(row.get("source") or "" for row in articles)
    outlines = sum(1 for row in articles if row.get("outline"))
    intros = sum(1 for row in articles if row.get("intro"))
    pending_relevance = sum(1 for row in articles if row.get("tag_status") == "pending_relevance")
    pending_tag = sum(1 for row in articles if row.get("tag_status") == "pending_tag")
    pending_legacy = sum(1 for row in articles if row.get("tag_status") == "pending")
    pending = pending_relevance + pending_tag + pending_legacy
    tip = sum(1 for row in articles if row.get("tag_status") == "tip")
    dated = [row.get("published_at") for row in articles if row.get("published_at")]
    return {
        "total": len(articles),
        "by_company": dict(companies.most_common()),
        "by_tag": dict(tags.most_common()),
        "by_source": dict(sources.most_common()),
        "with_outline": outlines,
        "with_intro": intros,
        "pending": pending,
        "pending_relevance": pending_relevance,
        "pending_tag": pending_tag,
        "tip": tip,
        "favorites": sum(1 for row in articles if row.get("favorite") is True),
        "latest": max(dated) if dated else None,
        "earliest": min(dated) if dated else None,
    }
