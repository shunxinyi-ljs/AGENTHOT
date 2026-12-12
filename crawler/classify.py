"""Two-stage LLM classification: relevance gate, then topic tagging."""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

import requests

from .util import load_json, project_root

log = logging.getLogger("agentbot.classify")

RELEVANCE_BATCH_SIZE = 14
TAG_BATCH_SIZE = 9
PENDING_RELEVANCE = "pending_relevance"
PENDING_TAG = "pending_tag"
PENDING_STATUSES = ("pending", PENDING_RELEVANCE, PENDING_TAG)
DONE_STATUSES = ("done", "tip")
FALLBACK_NAMES = {"其他", "其它", "综合", "其他主题", "综合类", "misc", "other"}
MIN_CONTEXT_CHARS = 80
CONTEXT_CHAR_LIMIT = 500
OUTLINE_LIMIT = 8


class TopicSet:
    def __init__(self, data: dict[str, Any]):
        self.raw = data
        self.topics = data.get("topics", [])
        self.by_name = {t["name"]: t for t in self.topics}
        self.names = [t["name"] for t in self.topics]
        self.protected = {
            str(name).strip()
            for name in data.get("protected_tags") or []
            if str(name).strip()
        }

    def keywords(self, name: str) -> list[str]:
        return self.by_name.get(name, {}).get("keywords", [])

    def is_protected(self, name: Any) -> bool:
        return isinstance(name, str) and name.strip() in self.protected

    def prompt_block(self) -> str:
        lines = []
        for topic in self.topics:
            name = topic.get("name", "")
            if is_fallback_tag(name) or self.is_protected(name):
                continue
            lines.append(f"- {name}：{topic.get('description', '')}")
        return "\n".join(lines)

    def selectable(self, name: Any) -> bool:
        return (
            isinstance(name, str)
            and name in self.by_name
            and not is_fallback_tag(name)
            and not self.is_protected(name)
        )

    def reload(self) -> None:
        data = load_json(project_root() / "config" / "tags.json")
        if data and data.get("topics"):
            self.raw = data
            self.topics = data["topics"]
            self.by_name = {t["name"]: t for t in self.topics}
            self.names = [t["name"] for t in self.topics]
            self.protected = {
                str(name).strip()
                for name in data.get("protected_tags") or []
                if str(name).strip()
            }


def is_fallback_tag(name: str) -> bool:
    return name.strip().lower() in {item.lower() for item in FALLBACK_NAMES}


def load_topics(path: str | None = None) -> TopicSet:
    cfg_path = project_root() / "config" / "tags.json" if not path else project_root() / path
    data = load_json(cfg_path)
    if not data or not data.get("topics"):
        raise RuntimeError(f"tags config missing or empty: {cfg_path}")
    return TopicSet(data)


def llm_config() -> dict[str, str] | None:
    base = os.environ.get("OPENAI_BASE_URL", "").strip()
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    model = os.environ.get("OPENAI_MODEL", "").strip()
    if not key or not model:
        return None
    if not base:
        base = "https://api.openai.com"
    return {"base_url": base.rstrip("/"), "api_key": key, "model": model}


def _chat_url(base: str) -> str:
    if base.endswith("/chat/completions"):
        return base
    if base.endswith("/v1"):
        return base + "/chat/completions"
    return base + "/v1/chat/completions"


def _parse_json_block(text: str) -> Any:
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?", "", text).strip()
    text = re.sub(r"```$", "", text).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        return json.loads(text[start : end + 1])
    start = text.find("[")
    end = text.rfind("]")
    if start >= 0 and end > start:
        return json.loads(text[start : end + 1])
    raise ValueError("no JSON object in model response")


def chat_json(cfg: dict[str, str], system: str, user: str, timeout: int = 90) -> Any:
    resp = requests.post(
        _chat_url(cfg["base_url"]),
        headers={
            "Authorization": f"Bearer {cfg['api_key']}",
            "Content-Type": "application/json",
        },
        json={
            "model": cfg["model"],
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.1,
        },
        timeout=timeout,
    )
    if resp.status_code >= 400:
        raise RuntimeError(f"LLM HTTP {resp.status_code}: {resp.text[:300]}")
    data = resp.json()
    content = data["choices"][0]["message"]["content"]
    return _parse_json_block(content)


def _results(parsed: Any) -> list[dict[str, Any]]:
    rows = parsed.get("results", []) if isinstance(parsed, dict) else parsed
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def _truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("true", "1", "yes")


def _context_text(article: dict[str, Any]) -> str:
    parts: list[str] = []
    for key in ("intro", "summary"):
        text = str(article.get(key) or "").strip()
        if text and text not in parts:
            parts.append(text)
    for heading in (article.get("outline") or [])[:OUTLINE_LIMIT]:
        text = str(heading or "").strip()
        if text and text not in parts:
            parts.append(text)
    return "\n".join(parts)


def has_enough_context(article: dict[str, Any]) -> bool:
    """Require real article content beyond the title before asking the model."""
    return len(_context_text(article)) >= MIN_CONTEXT_CHARS


def _classify_item(article: dict[str, Any]) -> dict[str, Any]:
    intro = str(article.get("intro") or "").strip()
    summary = str(article.get("summary") or "").strip()
    if summary and summary in intro:
        summary = ""
    return {
        "id": article["id"],
        "title": article.get("title", ""),
        "intro": intro[:CONTEXT_CHAR_LIMIT],
        "summary": summary[:CONTEXT_CHAR_LIMIT],
        "outline": [
            str(heading).strip()
            for heading in (article.get("outline") or [])[:OUTLINE_LIMIT]
            if str(heading).strip()
        ],
    }


def _confidence(value: Any) -> float:
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return 0.0


def _relevance_call(
    cfg: dict[str, str],
    batch: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    items = [_classify_item(item) for item in batch]
    system = (
        "你是中文技术文章的相关性闸门。必须结合标题、首段（intro）与大纲判断文章是否与 Agent / LLM 应用相关"
        "（智能体、Agent 工程、LLM 应用与落地，不含纯传统前后端/算法/硬件）。"
        "不得仅凭标题关键词下结论；首段与标题冲突时以首段语义为准，摘要和大纲用于补充，首段缺失时作为主要依据。"
        "输出 is_agent、0 到 1 的 confidence 和一句不超过 40 字的中文理由。只输出 JSON，不要解释。"
    )
    user = (
        f"文章列表：\n{json.dumps(items, ensure_ascii=False)}\n\n"
        '输出格式：{"results":[{"id":"文章id","is_agent":true,'
        '"confidence":0.0到1.0,"reason":"一句理由"}]}'
    )
    parsed = chat_json(cfg, system, user)
    out: dict[str, dict[str, Any]] = {}
    for row in _results(parsed):
        aid = str(row.get("id", ""))
        if not aid:
            continue
        out[aid] = {
            "is_agent": _truthy(row.get("is_agent")),
            "confidence": _confidence(row.get("confidence")),
            "reason": str(row.get("reason") or "").strip()[:80],
        }
    return out


def _tag_call(
    cfg: dict[str, str],
    topics: TopicSet,
    batch: list[dict[str, Any]],
) -> dict[str, list[str]]:
    items = [_classify_item(item) for item in batch]
    protected_note = ""
    if topics.protected:
        protected_note = (
            f"禁止输出受保护分类：{'、'.join(sorted(topics.protected))}"
            "（这些分类由用户手动维护，不属于主题标签）；"
        )
    system = (
        "你是中文技术文章主题标注器。文章已通过 Agent 相关性闸门。"
        "必须结合标题、首段（intro）与大纲判断，不得仅凭标题关键词下结论；"
        "首段与标题冲突时以首段语义为准，摘要和大纲用于补充，首段缺失时作为主要依据。"
        "先提炼文章实际讲的核心内容（例如取数、SQL 生成、评测框架、推理基础设施等），再选择最贴切的现有主题；"
        "选择数量按文章内容判断；同类概念合并成一个标签，不要拆到过细，也不要一个标签包住全部；"
        "不能创造、改写或翻译标签；禁止使用“其他/综合”等兜底标签；"
        f"{protected_note}"
        "若现有标签都过于笼统或语义不贴切，不要硬塞，tags 返回空数组，交给标签管理员判断是否新增。"
        "只输出 JSON，不要解释。"
    )
    user = (
        f"主题枚举：\n{topics.prompt_block()}\n\n"
        f"文章列表：\n{json.dumps(items, ensure_ascii=False)}\n\n"
        '输出格式：{"results":[{"id":"文章id","tags":["主题名"]}]}'
    )
    parsed = chat_json(cfg, system, user)
    out: dict[str, list[str]] = {}
    for row in _results(parsed):
        aid = str(row.get("id", ""))
        if not aid:
            continue
        raw_tags = row.get("tags") or []
        if isinstance(raw_tags, str):
            raw_tags = [raw_tags]
        tags: list[str] = []
        for tag in raw_tags:
            if topics.is_protected(tag):
                log.warning("dropped protected category %r returned for %s", tag, aid)
                continue
            if topics.selectable(tag) and tag not in tags:
                tags.append(tag)
        out[aid] = tags
    return out


def _relevance_pending(article: dict[str, Any]) -> None:
    article["tags"] = []
    article["tag_status"] = PENDING_RELEVANCE
    article["is_agent"] = None
    article["agent_confidence"] = None
    article["agent_reason"] = ""


def _tag_pending(article: dict[str, Any]) -> None:
    article["tag_status"] = PENDING_TAG


def mark_pending(articles: list[dict[str, Any]]) -> None:
    for article in articles:
        if article.get("tag_status") in DONE_STATUSES:
            continue
        if article.get("is_agent") is True:
            _tag_pending(article)
        else:
            _relevance_pending(article)


def _needs_relevance(article: dict[str, Any]) -> bool:
    if article.get("tag_status") in DONE_STATUSES:
        return False
    if article.get("tag_status") == PENDING_TAG:
        return False
    return article.get("is_agent") is None


def _needs_tags(article: dict[str, Any]) -> bool:
    if article.get("tag_status") in DONE_STATUSES:
        return False
    if article.get("is_agent") is not True:
        return False
    return not article.get("tags") or article.get("tag_status") == PENDING_TAG


def classify_articles(
    articles: list[dict[str, Any]],
    topics: TopicSet,
    mode: str = "auto",
    batch_size: int | None = None,
    relevance_batch_size: int = RELEVANCE_BATCH_SIZE,
    tag_batch_size: int = TAG_BATCH_SIZE,
) -> dict[str, Any]:
    """Run relevance and tagging as separate LLM stages, retrying only failed stages."""
    stats: dict[str, Any] = {
        "mode": "llm",
        "relevance_batches": 0,
        "relevance_ok": 0,
        "relevance_failed": 0,
        "relevance_articles_ok": 0,
        "relevance_articles_failed": 0,
        "tag_batches": 0,
        "tag_ok": 0,
        "tag_failed": 0,
        "tag_articles_ok": 0,
        "tag_articles_failed": 0,
        "pending_relevance": 0,
        "pending_tag": 0,
        "pending": 0,
        "agents": 0,
        "non_agents": 0,
        "untagged": 0,
        "skipped_no_context": 0,
        "llm_batches": 0,
        "llm_ok": 0,
        "llm_failed": 0,
    }
    cfg = llm_config()
    if mode == "off" or cfg is None:
        stats["mode"] = "pending"
        mark_pending(articles)
        return _finalize_stats(stats, articles)

    relevance_queue: list[dict[str, Any]] = []
    for item in articles:
        if not _needs_relevance(item):
            continue
        if not has_enough_context(item):
            _relevance_pending(item)
            stats["skipped_no_context"] += 1
            continue
        relevance_queue.append(item)
    if batch_size:
        relevance_batch_size = batch_size
    for start in range(0, len(relevance_queue), relevance_batch_size):
        batch = relevance_queue[start : start + relevance_batch_size]
        stats["relevance_batches"] += 1
        try:
            mapping = _relevance_call(cfg, batch)
            stats["relevance_ok"] += 1
            for article in batch:
                row = mapping.get(article["id"])
                if not row:
                    _relevance_pending(article)
                    stats["relevance_articles_failed"] += 1
                    continue
                article["is_agent"] = row["is_agent"]
                article["agent_confidence"] = row["confidence"]
                article["agent_reason"] = row["reason"]
                article["tags"] = []
                article["tag_status"] = PENDING_TAG if row["is_agent"] else "done"
                stats["relevance_articles_ok"] += 1
            log.info("relevance gate classified %d/%d articles", len(mapping), len(batch))
        except Exception as exc:  # noqa: BLE001 - provider failure leaves this stage pending
            stats["relevance_failed"] += 1
            stats["relevance_articles_failed"] += len(batch)
            log.warning("relevance batch failed (%s); %d articles stay %s", exc, len(batch), PENDING_RELEVANCE)
            for article in batch:
                _relevance_pending(article)

    tag_queue: list[dict[str, Any]] = []
    for item in articles:
        if not _needs_tags(item):
            continue
        if not has_enough_context(item):
            _tag_pending(item)
            stats["skipped_no_context"] += 1
            continue
        tag_queue.append(item)
    for start in range(0, len(tag_queue), tag_batch_size):
        batch = tag_queue[start : start + tag_batch_size]
        stats["tag_batches"] += 1
        try:
            mapping = _tag_call(cfg, topics, batch)
            stats["tag_ok"] += 1
            for article in batch:
                tags = mapping.get(article["id"])
                if not tags:
                    _tag_pending(article)
                    stats["tag_articles_failed"] += 1
                    continue
                article["tags"] = tags
                article["tag_status"] = "done"
                stats["tag_articles_ok"] += 1
            log.info("tag stage classified %d/%d articles", len([k for k in mapping]), len(batch))
        except Exception as exc:  # noqa: BLE001 - provider failure leaves this stage pending
            stats["tag_failed"] += 1
            stats["tag_articles_failed"] += len(batch)
            log.warning("tag batch failed (%s); %d articles stay %s", exc, len(batch), PENDING_TAG)
            for article in batch:
                _tag_pending(article)

    if stats["skipped_no_context"]:
        log.info(
            "%d articles left pending: intro/summary/outline only %d+ chars required",
            stats["skipped_no_context"], MIN_CONTEXT_CHARS,
        )
    return _finalize_stats(stats, articles)


def _finalize_stats(stats: dict[str, Any], articles: list[dict[str, Any]]) -> dict[str, Any]:
    stats["pending_relevance"] = sum(1 for a in articles if a.get("tag_status") == PENDING_RELEVANCE)
    stats["pending_tag"] = sum(1 for a in articles if a.get("tag_status") == PENDING_TAG)
    stats["pending"] = sum(1 for a in articles if a.get("tag_status") in PENDING_STATUSES)
    stats["agents"] = sum(1 for a in articles if a.get("is_agent") is True)
    stats["non_agents"] = sum(1 for a in articles if a.get("is_agent") is False)
    stats["untagged"] = sum(
        1 for a in articles
        if a.get("is_agent") is True and a.get("tag_status") == "done" and not a.get("tags")
    )
    stats["llm_batches"] = stats["relevance_batches"] + stats["tag_batches"]
    stats["llm_ok"] = stats["relevance_ok"] + stats["tag_ok"]
    stats["llm_failed"] = stats["relevance_failed"] + stats["tag_failed"]
    return stats
