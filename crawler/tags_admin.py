"""Dynamic topic maintenance: add one coarse tag or merge synonyms."""

from __future__ import annotations

import logging
from typing import Any

from .classify import TopicSet, chat_json, has_enough_context, is_fallback_tag, llm_config
from .util import dump_json, load_json, now_iso, project_root, slugify, title_key

log = logging.getLogger("agentbot.tags")

TAGS_PATH = project_root() / "config" / "tags.json"
HISTORY_PATH = project_root() / "data" / "tags-history.json"


def build_topic(name: str, description: str = "", keywords: list[str] | None = None) -> dict[str, Any]:
    cleaned = [str(keyword).strip() for keyword in keywords or [] if str(keyword).strip()]
    return {
        "id": slugify(name),
        "name": name,
        "description": str(description or "").strip()[:120],
        "keywords": cleaned[:10],
    }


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
        if item.get("is_agent") is True and not item.get("tags") and has_enough_context(item)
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
    if not pool:
        return None

    sample = pool[:40]
    items = [
        {
            "id": item["id"],
            "title": item.get("title", ""),
            "intro": (item.get("intro") or "")[:400],
            "summary": (item.get("summary") or "")[:200],
            "outline": (item.get("outline") or [])[:6],
        }
        for item in sample
    ]
    system = (
        "你是技术站点标签管理员。必须结合标题与首段判断待归类文章实际讲的内容，"
        "不得仅凭标题关键词下结论；首段与标题冲突时以首段语义为准。"
        "只有当现有标签无法覆盖其中的某类概念时，才新增一个粗粒度中文标签，名称 2-8 个字，"
        "不得与现有标签同义或包含关系，禁止“其他/综合”等兜底标签。"
        + (
            f"禁止新增受保护分类：{'、'.join(sorted(topics.protected))}，它们由用户手动维护。"
            if topics.protected
            else ""
        )
        + "只输出 JSON。"
    )
    user = (
        f"现有标签：{', '.join(topics.names)}\n\n"
        f"待归类文章：\n{items}\n\n"
        "先根据标题与首段提炼文章实际讲的内容，再判断这些文章是否已被现有标签覆盖；"
        "若某类概念反复出现且现有标签都不合适，输出 "
        '{"cluster":{"name":"2-8字标签","description":"一句话说明","evidence":["文章id"]}}；'
        '否则输出 {"cluster":null}。同类概念合并成一个标签，不要拆到过细，也不要一个标签包住全部；'
        "是否新增由你根据文章内容判断。"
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
    if (
        not (2 <= len(name) <= 8)
        or is_fallback_tag(name)
        or topics.is_protected(name)
        or name in topics.by_name
        or _similar(name, topics.names)
    ):
        return None

    data = load_json(TAGS_PATH, default={})
    _write_topic(data, build_topic(name, str(cluster.get("description") or ""), []))
    topics.reload()
    entry = _record("add", name, evidence, len(topics.topics))
    log.info("tag added: %s (%d evidence)", name, len(evidence))
    return entry


def maybe_merge_topics(topics: TopicSet, articles: list[dict[str, Any]]) -> dict[str, Any] | None:
    cfg = llm_config()
    if cfg is None or len(topics.topics) < 2:
        return None
    mergeable = [name for name in topics.names if not topics.is_protected(name)]
    if len(mergeable) < 2:
        return None
    counts = {name: 0 for name in mergeable}
    for item in articles:
        for tag in item.get("tags") or []:
            if tag in counts:
                counts[tag] += 1
    system = (
        "你是技术站点标签管理员。只把语义明显重复或相互包含的标签合并，"
        "不要为了减少标签数量而合并不同概念，也不能新增标签。"
        + (
            f"受保护分类（{'、'.join(sorted(topics.protected))}）不参与合并，也不能作为合并目标。"
            if topics.protected
            else ""
        )
        + "只输出 JSON。"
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
    if (
        source not in topics.by_name
        or target not in topics.by_name
        or source == target
        or topics.is_protected(source)
        or topics.is_protected(target)
    ):
        return None
    evidence = [item["id"] for item in articles if source in (item.get("tags") or [])]

    data = load_json(TAGS_PATH, default={})
    data["topics"] = [t for t in data.get("topics", []) if t.get("name") != source]
    data["generated_at"] = now_iso()
    data["source"] = "llm+supplement"
    dump_json(TAGS_PATH, data)
    for item in articles:
        if source in (item.get("tags") or []):
            item["tags"] = [target if tag == source else tag for tag in item["tags"]]
    topics.reload()
    entry = _record("merge", source, evidence, len(topics.topics), into=target)
    log.info("tag merged: %s -> %s", source, target)
    return entry
