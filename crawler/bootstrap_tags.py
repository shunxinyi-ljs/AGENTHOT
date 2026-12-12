"""Bootstrap coarse topics from sampled titles with an OpenAI-compatible LLM.

Run after (or before) the first crawl:
  python -m crawler.bootstrap_tags                    # sample data/articles.json
  python -m crawler.bootstrap_tags --from-sources     # sample source list pages
  python -m crawler.bootstrap_tags --from-sources --limit 120
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from typing import Any

import requests

from .classify import _chat_url, _parse_json_block, llm_config
from .fetch import PoliteClient
from .sources import crawl_source
from .store import load_articles
from .util import dump_json, load_json, now_iso, project_root, slugify

log = logging.getLogger("agentbot.bootstrap")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--from-sources", action="store_true", help="sample titles from live source lists")
    parser.add_argument("--limit", type=int, default=80, help="max sampled titles")
    parser.add_argument("--output", default="config/tags.json")
    return parser.parse_args()


def sample_from_data(limit: int) -> list[str]:
    rows = load_articles()
    titles = [row.get("title", "") for row in rows if row.get("title")]
    if not titles:
        raise SystemExit("data/articles.json 为空：先运行 python -m crawler.run（使用默认 tags 兜底），或加 --from-sources")
    step = max(1, len(titles) // limit)
    return titles[::step][:limit]


def sample_from_sources(limit: int) -> list[str]:
    cfg = load_json(project_root() / "config" / "sources.json")
    defaults = cfg["defaults"]
    client = PoliteClient(
        defaults["user_agent"], int(defaults.get("timeout_sec", 30)),
        float(defaults.get("min_delay_sec", 2.2)), True,
    )
    titles: list[str] = []
    per_source = max(5, limit // max(1, len(cfg["sources"])))
    for source in cfg["sources"]:
        if not source.get("enabled", True):
            continue
        try:
            raw = crawl_source(source, client, cfg.get("official_accounts", {}).get("aliyun", []))
            titles.extend(row["title"] for row in raw if row.get("title"))
            log.info("%s sampled %d titles", source["id"], len(raw))
        except Exception as exc:  # noqa: BLE001
            log.warning("%s sampling failed: %s", source["id"], exc)
        if len(titles) >= limit:
            break
    if not titles:
        raise SystemExit("未能从源列表采样到标题")
    step = max(1, len(titles) // limit)
    return titles[::step][:limit]


def propose_topics(titles: list[str], cfg: dict[str, str]) -> list[dict[str, Any]]:
    prompt = (
        "下面是国内大厂近期发布的 Agent / 大模型技术文章标题样本。"
        "请提出一组粗粒度、互斥性较好的中文主题，用于聚合站筛选，数量由内容覆盖范围决定；"
        "同类概念合并成一个主题，不要拆到过细，也不要一个主题包住全部。"
        "每个主题包含 name（2-10 字）、description（一句话）、keywords（4-8 个中英文关键词，用于规则匹配）。"
        '只输出 JSON：{"topics":[{"name":"...","description":"...","keywords":["..."]}]}'
    )
    resp = requests.post(
        _chat_url(cfg["base_url"]),
        headers={"Authorization": f"Bearer {cfg['api_key']}", "Content-Type": "application/json"},
        json={
            "model": cfg["model"],
            "messages": [
                {"role": "system", "content": "你是技术内容编辑，擅长设计清晰的主题分类体系。只输出 JSON。"},
                {"role": "user", "content": prompt + "\n\n标题样本：\n" + "\n".join(f"- {t}" for t in titles)},
            ],
            "temperature": 0.2,
        },
        timeout=120,
    )
    if resp.status_code >= 400:
        raise RuntimeError(f"LLM HTTP {resp.status_code}: {resp.text[:300]}")
    content = resp.json()["choices"][0]["message"]["content"]
    data = _parse_json_block(content)
    topics = data.get("topics", []) if isinstance(data, dict) else data
    cleaned: list[dict[str, Any]] = []
    seen: set[str] = set()
    for topic in topics:
        if not isinstance(topic, dict):
            continue
        name = str(topic.get("name", "")).strip()
        if not name or name in seen:
            continue
        seen.add(name)
        keywords = [str(k).strip() for k in topic.get("keywords", []) if str(k).strip()]
        cleaned.append(
            {
                "id": slugify(name),
                "name": name,
                "description": str(topic.get("description", "")).strip(),
                "keywords": keywords[:10],
            }
        )
    if not cleaned:
        raise RuntimeError("模型未返回有效主题；保留原配置")
    return cleaned


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = parse_args()
    cfg = llm_config()
    if not cfg:
        print("未检测到 OPENAI_BASE_URL / OPENAI_API_KEY / OPENAI_MODEL；保留 config/tags.json 的规则兜底主题。")
        return 0

    titles = sample_from_sources(args.limit) if args.from_sources else sample_from_data(args.limit)
    print(f"sampled {len(titles)} titles, asking {cfg['model']} ...")
    try:
        topics = propose_topics(titles, cfg)
    except Exception as exc:  # noqa: BLE001
        print(f"主题提议失败：{exc}")
        return 1

    out = {
        "version": 1,
        "generated_at": now_iso(),
        "source": "llm",
        "model": cfg["model"],
        "note": "由 crawler.bootstrap_tags 基于抽样标题生成；后续 run 会按此枚举分类。",
        "topics": topics,
    }
    dump_json(project_root() / args.output, out)
    print(f"wrote {len(topics)} topics to {args.output}")
    for topic in topics:
        print(f"- {topic['name']}: {', '.join(topic['keywords'][:4])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
