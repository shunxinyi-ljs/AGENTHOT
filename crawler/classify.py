"""LLM-only topic classification and agent relevance judgement."""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

import requests

from .util import load_json, project_root

log = logging.getLogger("agentbot.classify")

MAX_TAGS = 3
BATCH_SIZE = 10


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

    def reload(self) -> None:
        data = load_json(project_root() / "config" / "tags.json")
        if data and data.get("topics"):
            self.raw = data
            self.topics = data["topics"]
            self.by_name = {t["name"]: t for t in self.topics}
            self.names = [t["name"] for t in self.topics]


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


def _call_llm(cfg: dict[str, str], topics: TopicSet, batch: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    items = [
        {
            "id": item["id"],
            "title": item.get("title", ""),
            "summary": (item.get("summary") or "")[:160],
            "intro": (item.get("intro") or "")[:200],
            "outline": (item.get("outline") or [])[:6],
        }
        for item in batch
    ]
    system = (
        "你是中文技术文章分类器。先判断文章是否与 Agent / LLM 应用相关（is_agent），"
        "再从给定主题枚举中选 1-3 个最贴切的主题。只能使用枚举内的主题名，不能创造或改写标签。"
        "若文章与枚举都不贴切，tags 返回空数组。只输出 JSON，不要解释。"
    )
    user = (
        f"主题枚举：\n{topics.prompt_block()}\n\n"
        f"文章列表：\n{json.dumps(items, ensure_ascii=False)}\n\n"
        '输出格式：{"results":[{"id":"文章id","is_agent":true,'
        '"confidence":0.0到1.0,"tags":["主题名"]}]}'
    )
    parsed = chat_json(cfg, system, user)
    results = parsed.get("results", []) if isinstance(parsed, dict) else parsed
    out: dict[str, dict[str, Any]] = {}
    for row in results:
        if not isinstance(row, dict):
            continue
        aid = str(row.get("id", ""))
        raw_agent = row.get("is_agent")
        is_agent = raw_agent if isinstance(raw_agent, bool) else str(raw_agent).lower() in ("true", "1", "yes")
        try:
            confidence = max(0.0, min(1.0, float(row.get("confidence"))))
        except (TypeError, ValueError):
            confidence = 0.0
        tags = []
        for tag in row.get("tags", []) or []:
            if tag in topics.by_name and tag not in tags:
                tags.append(tag)
        if aid:
            out[aid] = {"is_agent": is_agent, "confidence": confidence, "tags": tags[:MAX_TAGS]}
    return out


def mark_pending(articles: list[dict[str, Any]]) -> None:
    for article in articles:
        article["tags"] = []
        article["tag_status"] = "pending"
        article["is_agent"] = None
        article["agent_confidence"] = None


def classify_articles(
    articles: list[dict[str, Any]],
    topics: TopicSet,
    mode: str = "auto",
    batch_size: int = BATCH_SIZE,
) -> dict[str, Any]:
    """Classify in place with the LLM only; failures stay pending for retry."""
    stats = {
        "mode": "llm",
        "llm_batches": 0,
        "llm_ok": 0,
        "llm_failed": 0,
        "pending": 0,
        "agents": 0,
        "non_agents": 0,
        "untagged": 0,
    }
    cfg = llm_config()
    if mode == "off" or cfg is None:
        stats["mode"] = "pending"
        mark_pending(articles)
        stats["pending"] = len(articles)
        return stats

    for start in range(0, len(articles), batch_size):
        batch = articles[start : start + batch_size]
        try:
            mapping = _call_llm(cfg, topics, batch)
            stats["llm_batches"] += 1
            for article in batch:
                row = mapping.get(article["id"])
                if not row:
                    mark_pending([article])
                    stats["pending"] += 1
                    continue
                article["is_agent"] = row["is_agent"]
                article["agent_confidence"] = row["confidence"]
                article["tags"] = (
                    [tag for tag in row["tags"] if tag in topics.by_name][:MAX_TAGS]
                    if row["is_agent"]
                    else []
                )
                article["tag_status"] = "done"
                stats["llm_ok"] += 1
                if row["is_agent"]:
                    stats["agents"] += 1
                    if not row["tags"]:
                        stats["untagged"] += 1
                else:
                    stats["non_agents"] += 1
            log.info("LLM classified %d/%d articles", len(mapping), len(batch))
        except Exception as exc:  # noqa: BLE001 - provider failure leaves pending
            stats["llm_failed"] += 1
            log.warning("LLM batch failed (%s); %d articles stay pending", exc, len(batch))
            mark_pending(batch)
            stats["pending"] += len(batch)
    return stats
