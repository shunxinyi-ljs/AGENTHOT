"""Dynamic topic maintenance: add one coarse tag or merge synonyms."""

from __future__ import annotations

import logging
from typing import Any

from .classify import MAX_TAGS, TopicSet, chat_json, is_fallback_tag, llm_config
from .util import dump_json, load_json, now_iso, project_root, slugify, title_key

log = logging.getLogger("agentbot.tags")

MAX_TOPICS = 15
TARGET_TOPICS = 12
MIN_SUPPORT = 3
TAGS_PATH = project_root() / "config" / "tags.json"
HISTORY_PATH = project_root() / "data" / "tags-history.json"


def load_history() -> list[dict[str, Any]]:
    data = load_json(HISTORY_PATH, default=[])
    return data if isinstance(data, list) else []


def _similar(name: str, existing: list[str]) -> bool:
    key = title_key(name)
    for other in existing:
        other_key = title_key(other)
        if key == other_key or (len(key) >= 2 and key in other_key) or (len(other_key) >= 2 and other_key in key):
            return True
    return False


def _untagged(articles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        item
        for item in articles
        if item.get("is_agent") is True and not item.get("tags")
    ]


def _write_topic(data: dict[str, Any], topic: dict[str, Any]) -> None:
    data.setdefault("topics", []).append(topic)
    data["generated_at"] = now_iso()
    data["source"] = "llm+supplement"
    dump_json(TAGS_PATH, data)


def _record(action: str, tag: str, evidence: list[str], total: int, **extra: Any) -> dict[str, Any]:
    entry = {
        "time": now_iso(),
        "action": action,
        "tag": tag,
        "evidence": evidence[:5],
        "total": total,
        **extra,
    }
    history = load_history()
    history.append(entry)
    dump_json(HISTORY_PATH, history)
    return entry


def maybe_add_topic(topics: TopicSet, articles: list[dict[str, Any]]) -> dict[str, Any] | None:
    cfg = llm_config()
    if cfg is None:
        return None
    pool = _untagged(articles)
    if len(pool) < MIN_SUPPORT or len(topics.topics) >= TARGET_TOPICS:
        return None

    sample = pool[:40]
    items = [
        {
            "id": item["id"],
            "title": item.get("title", ""),
            "summary": (item.get("summary") or "")[:140],
            "intro": (item.get("intro") or "")[:160],
        }
        for item in sample
    ]
    system = (
        "你是技术站点标签管理员。只能在现有标签无法覆盖时新增一个粗粒度中文标签，"
        "名称 2-8 个字，不得与现有标签同义或包含关系，禁止“其他/综合”等兜底标签。只输出 JSON。"
    )
    user = (
        f"现有标签：{', '.join(topics.names)}\n\n"
        f"待归类文章：\n{items}\n\n"
        "目标维持 10-12 个生效标签，上限 15；若其中至少 3 篇属于同一语义簇且现有标签都不合适，输出 "
        '{"cluster":{"name":"2-8字标签","description":"一句话说明","evidence":["文章id"]}}；'
        '否则输出 {"cluster":null}。'
    )
    try:
        parsed = chat_json(cfg, system, user)
    except Exception as exc:  # noqa: BLE001
        log.warning("tag supplement skipped (%s)", exc)
        return None

    cluster = parsed.get("cluster") if isinstance(parsed, dict) else None
    if not isinstance(cluster, dict):
        return None
    name = str(cluster.get("name") or "").strip()
    evidence = [str(aid) for aid in cluster.get("evidence", []) if str(aid)]
    valid_ids = {item["id"] for item in sample}
    evidence = [aid for aid in evidence if aid in valid_ids]
    if not (2 <= len(name) <= 8) or is_fallback_tag(name) or name in topics.by_name or _similar(name, topics.names):
        return None
    if len(evidence) < MIN_SUPPORT or len(topics.topics) + 1 > MAX_TOPICS:
        return None

    data = load_json(TAGS_PATH, default={})
    topic_id = slugify(name) or f"topic-{len(topics.topics) + 1}"
    _write_topic(
        data,
        {
            "id": topic_id,
            "name": name,
            "description": str(cluster.get("description") or "").strip()[:120],
            "keywords": [],
        },
    )
    topics.reload()
    entry = _record("add", name, evidence, len(topics.topics))
    log.info("tag added: %s (%d evidence)", name, len(evidence))
    return entry


def maybe_merge_topics(topics: TopicSet, articles: list[dict[str, Any]]) -> dict[str, Any] | None:
    cfg = llm_config()
    if cfg is None or len(topics.topics) < TARGET_TOPICS:
        return None
    counts = {name: 0 for name in topics.names}
    for item in articles:
        for tag in item.get("tags") or []:
            if tag in counts:
                counts[tag] += 1
    system = (
        "你是技术站点标签管理员。标签已达上限，只能把语义重复的标签合并，不能新增。只输出 JSON。"
    )
    user = (
        f"现有标签（含文章数）：{counts}\n\n"
        "若存在两个明显同义的标签，输出 "
        '{"merge":{"from":"被合并标签","to":"保留标签","evidence":["文章id"]}}；否则输出 {"merge":null}。'
    )
    try:
        parsed = chat_json(cfg, system, user)
    except Exception as exc:  # noqa: BLE001
        log.warning("tag merge skipped (%s)", exc)
        return None
    merge = parsed.get("merge") if isinstance(parsed, dict) else None
    if not isinstance(merge, dict):
        return None
    source = str(merge.get("from") or "")
    target = str(merge.get("to") or "")
    if source not in topics.by_name or target not in topics.by_name or source == target:
        return None
    evidence = [item["id"] for item in articles if source in (item.get("tags") or [])]
    if len(evidence) < MIN_SUPPORT:
        return None

    data = load_json(TAGS_PATH, default={})
    data["topics"] = [t for t in data.get("topics", []) if t.get("name") != source]
    data["generated_at"] = now_iso()
    data["source"] = "llm+supplement"
    dump_json(TAGS_PATH, data)
    for item in articles:
        if source in (item.get("tags") or []):
            item["tags"] = [target if tag == source else tag for tag in item["tags"]][:MAX_TAGS]
    topics.reload()
    entry = _record("merge", source, evidence, len(topics.topics), into=target)
    log.info("tag merged: %s -> %s", source, target)
    return entry
