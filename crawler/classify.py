"""Rule-based and LLM-based topic classification."""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Iterable

import requests

from .util import clean_text, load_json, project_root

log = logging.getLogger("agentbot.classify")

FALLBACK_TOPIC = "落地与行业实践"
MAX_TAGS = 3


class TopicSet:
    def __init__(self, data: dict[str, Any]):
        self.raw = data
        self.topics = data.get("topics", [])
        self.by_name = {t["name"]: t for t in self.topics}
        self.names = [t["name"] for t in self.topics]

    def keywords(self, name: str) -> list[str]:
        return self.by_name.get(name, {}).get("keywords", [])

    def prompt_block(self) -> str:
        lines = []
        for topic in self.topics:
            lines.append(f"- {topic['name']}：{topic.get('description', '')}")
        return "\n".join(lines)


def load_topics(path: str | None = None) -> TopicSet:
    cfg_path = project_root() / "config" / "tags.json" if not path else project_root() / path
    data = load_json(cfg_path)
    if not data or not data.get("topics"):
        raise RuntimeError(f"tags config missing or empty: {cfg_path}")
    return TopicSet(data)


def _score_text(text: str, keywords: Iterable[str]) -> int:
    low = (text or "").lower()
    return sum(1 for kw in keywords if kw and kw.lower() in low)


def rule_tags(article: dict[str, Any], topics: TopicSet) -> list[str]:
    title = (article.get("title") or "").lower()
    summary = (article.get("summary") or "").lower()
    outline = " ".join(article.get("outline") or []).lower()
    blob = f"{title} {summary} {outline}"

    scores: list[tuple[float, str]] = []
    for topic in topics.topics:
        kws = topic.get("keywords", [])
        title_hits = sum(3 for kw in kws if kw and kw.lower() in title)
        summary_hits = sum(1 for kw in kws if kw and kw.lower() in summary)
        outline_hits = sum(0.5 for kw in kws if kw and kw.lower() in outline)
        score = title_hits + summary_hits + outline_hits
        if topic["name"] == "Agent 架构与协同" and re.search(r"agent|智能体", title):
            score += 2
        scores.append((score, topic["name"]))

    scores.sort(reverse=True)
    picked = [name for score, name in scores if score >= 1.5][:MAX_TAGS]
    if not picked:
        picked = [FALLBACK_TOPIC if FALLBACK_TOPIC in topics.by_name else topics.names[0]]
    return picked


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


def _call_llm(cfg: dict[str, str], topics: TopicSet, batch: list[dict[str, Any]], timeout: int = 90) -> dict[str, list[str]]:
    items = [
        {
            "id": item["id"],
            "title": item.get("title", ""),
            "summary": (item.get("summary") or "")[:160],
            "outline": (item.get("outline") or [])[:8],
        }
        for item in batch
    ]
    system = (
        "你是中文技术文章的主题分类器。只能从给定主题枚举中选择，不能创造新主题。"
        "每篇文章选择 1-3 个最贴切的主题，按相关度排序。只输出 JSON，不要解释。"
    )
    user = (
        f"主题枚举：\n{topics.prompt_block()}\n\n"
        f"文章列表：\n{json.dumps(items, ensure_ascii=False)}\n\n"
        '输出格式：{"results":[{"id":"文章id","tags":["主题名"]}]}'
    )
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
    parsed = _parse_json_block(content)
    results = parsed.get("results", []) if isinstance(parsed, dict) else parsed
    out: dict[str, list[str]] = {}
    for row in results:
        if not isinstance(row, dict):
            continue
        aid = str(row.get("id", ""))
        tags = [t for t in row.get("tags", []) if t in topics.by_name][:MAX_TAGS]
        if aid and tags:
            out[aid] = tags
    return out


def classify_articles(
    articles: list[dict[str, Any]],
    topics: TopicSet,
    mode: str = "auto",
    batch_size: int = 8,
) -> dict[str, Any]:
    """Classify in place; returns stats. mode: auto|on|off."""
    cfg = llm_config()
    use_llm = mode == "on" or (mode == "auto" and cfg is not None)
    stats = {"mode": "rule", "llm_batches": 0, "llm_ok": 0, "llm_failed": 0}

    if not use_llm:
        for article in articles:
            article["tags"] = rule_tags(article, topics)
        return stats

    if cfg is None:
        log.warning("LLM mode requested but OPENAI_BASE_URL/API_KEY/MODEL incomplete; falling back to rules")
        for article in articles:
            article["tags"] = rule_tags(article, topics)
        return stats

    stats["mode"] = "llm+rules"
    for start in range(0, len(articles), batch_size):
        batch = articles[start : start + batch_size]
        try:
            mapping = _call_llm(cfg, topics, batch)
            stats["llm_batches"] += 1
            for article in batch:
                tags = mapping.get(article["id"])
                if tags:
                    article["tags"] = tags
                    stats["llm_ok"] += 1
                else:
                    article["tags"] = rule_tags(article, topics)
            log.info("LLM classified %d/%d articles", len(mapping), len(batch))
        except Exception as exc:  # noqa: BLE001 - any provider failure falls back
            stats["llm_failed"] += 1
            log.warning("LLM batch failed (%s); rule fallback for %d articles", exc, len(batch))
            for article in batch:
                article["tags"] = rule_tags(article, topics)
    return stats
