"""AGENTHOT crawler CLI.

Usage:
  python -m crawler.run                     # crawl all enabled sources
  python -m crawler.run --sources meituan_tech,infoq_feed
  python -m crawler.run --url https://tech.meituan.com/2026/12/10/Agent-Ontology-in-meituan.html
"""

from __future__ import annotations

import argparse
import logging
import sys
import threading
import time
from datetime import date, datetime
from typing import Any
from urllib.parse import urlsplit

from .classify import classify_articles, load_topics
from .crawl_state import effective_window_since
from .deleted import filter_deleted, is_deleted, load_tombstones
from .overrides import apply_overrides, load_overrides
from .tags_admin import maybe_add_topic, maybe_merge_topics
from .fetch import ConditionalCache, NotModified, PoliteClient
from .sources import crawl_source, enrich_candidate
from .store import dataset_stats, load_articles, merge_articles, save_articles
from .url_ingest import ingest_url
from .util import (
    CST,
    article_id,
    contains_any,
    dump_json,
    in_window,
    load_json,
    now_iso,
    project_root,
    title_key,
)

log = logging.getLogger("agentbot")

REPORT_PATH = project_root() / "data" / "crawl-report.json"


def configure_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)-5s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
        stream=sys.stderr,
    )
    logging.getLogger("urllib3").setLevel(logging.WARNING)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="AGENTHOT crawler")
    parser.add_argument("--sources", default="all", help="all or comma separated source ids")
    parser.add_argument("--url", help="ingest a single article URL (issue flow)")
    parser.add_argument("--title", default="", help="fallback title for manual issue ingestion")
    parser.add_argument("--max-pages", type=int, help="override max pages per source")
    parser.add_argument("--max-per-source", type=int, help="cap kept articles per source (debug)")
    parser.add_argument("--workers", type=int, help="parallel source workers (default from config)")
    parser.add_argument("--llm", choices=["auto", "on", "off"], default="auto", help="topic classification mode")
    parser.add_argument("--no-detail", action="store_true", help="skip detail pages, keep outline empty")
    parser.add_argument("--refresh-details", action="store_true", help="re-fetch details even if stored")
    parser.add_argument("--dry-run", action="store_true", help="do not write data files")
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args()


def prefilter(
    candidates: list[dict[str, Any]],
    cfg: dict[str, Any],
    since: str,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    filters = cfg["filters"]
    marketing = filters["marketing_title_patterns"]
    excluded = filters["exclude_title_patterns"]

    counts = {"fetched": len(candidates), "no_date": 0, "out_of_window": 0, "marketing": 0}
    kept: list[dict[str, Any]] = []
    seen: set[str] = set()

    for item in candidates:
        title = item.get("title") or ""
        if not item.get("published_at"):
            counts["no_date"] += 1
            continue
        if not in_window(item["published_at"], since):
            counts["out_of_window"] += 1
            continue
        if contains_any(title, marketing) or contains_any(title, excluded):
            counts["marketing"] += 1
            continue
        aid = article_id(item["url"])
        if aid in seen:
            continue
        seen.add(aid)
        item["id"] = aid
        kept.append(item)

    return kept, counts


def dedupe_across(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Collapse the same article from multiple sources, keeping the richest record."""
    best_by_url: dict[str, dict[str, Any]] = {}
    for item in candidates:
        old = best_by_url.get(item["id"])
        if old is None or preference(item) > preference(old):
            best_by_url[item["id"]] = item

    best: dict[tuple[str, str, str], dict[str, Any]] = {}
    for item in best_by_url.values():
        key = title_key(item.get("title"))
        dedupe_key = ("title", item.get("company") or "", key) if len(key) >= 8 else ("id", item["id"], "")
        old = best.get(dedupe_key)
        if old is None or preference(item) > preference(old):
            best[dedupe_key] = item
    return list(best.values())


def preference(item: dict[str, Any]) -> tuple[int, int, int]:
    return (
        len(item.get("outline") or []),
        0 if "mp.weixin.qq.com" in (item.get("url") or "") else 1,
        0 if item.get("company") == "InfoQ" else 1,
    )


def drop_existing_duplicates(
    candidates: list[dict[str, Any]], existing: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], int]:
    """Skip cross-domain duplicates already stored, keeping the richer stored record."""
    index: dict[tuple[str, str], dict[str, Any]] = {}
    for row in existing:
        key = title_key(row.get("title"))
        if len(key) >= 8:
            index[(row.get("company") or "", key)] = row

    kept: list[dict[str, Any]] = []
    absorbed = 0
    for item in candidates:
        key = title_key(item.get("title"))
        old = index.get((item.get("company") or "", key)) if len(key) >= 8 else None
        if old is None:
            kept.append(item)
            continue
        absorbed += 1
        if len(item.get("outline") or []) > len(old.get("outline") or []):
            old["outline"] = item["outline"]
            if item.get("summary") and not old.get("summary"):
                old["summary"] = item["summary"]
    return kept, absorbed


def enrich_all(
    candidates: list[dict[str, Any]],
    source: dict[str, Any],
    client: PoliteClient,
    existing: dict[str, dict[str, Any]],
    *,
    no_detail: bool,
    refresh: bool,
) -> int:
    enriched = 0
    for item in candidates:
        old = existing.get(item["id"])
        need_infoq_summary = (
            source.get("adapter") == "infoq"
            and not item.get("summary")
            and old is not None
            and not old.get("summary")
        )
        need_intro = (
            old is not None
            and not old.get("intro")
            and not item.get("intro")
            and not no_detail
        )
        if old and old.get("outline") and not refresh and not need_infoq_summary and not need_intro:
            item["outline"] = old["outline"]
            old_summary = old.get("summary", "")
            if not item.get("summary") and not old_summary.startswith("点击查看原文"):
                item["summary"] = old_summary
            if old.get("published_at") and not item.get("published_at"):
                item["published_at"] = old["published_at"]
        elif no_detail:
            continue
        else:
            enrich_candidate(item, source, client)
            if item.get("outline"):
                enriched += 1
    return enriched


def backfill_intros(
    rows: list[dict[str, Any]],
    sources_by_name: dict[str, dict[str, Any]],
    client: PoliteClient,
    limit: int = 70,
) -> dict[str, int]:
    """Fetch detail pages for stored rows that still miss an intro."""
    attempted = filled = errors = 0
    for row in rows:
        if row.get("intro") or attempted >= limit:
            continue
        host = urlsplit(row.get("url") or "").netloc.lower()
        if host == "mp.weixin.qq.com":
            continue
        source = sources_by_name.get(row.get("source") or "")
        if not source or source.get("adapter") in ("wechat_rss", "juejin", "hunyuan"):
            continue
        attempted += 1
        client.set_source_timeout(
            source.get("connect_timeout_sec", 15),
            source.get("timeout_sec", 30),
        )
        old_outline = row.get("outline") or []
        enrich_candidate(row, source, client, force_intro=True)
        if len(row.get("outline") or []) < len(old_outline):
            row["outline"] = old_outline
        if row.get("_detail_error"):
            errors += 1
            row.pop("_detail_error", None)
        elif row.get("intro"):
            filled += 1
    return {"attempted": attempted, "filled": filled, "errors": errors}


def crawl_all(args: argparse.Namespace) -> int:
    root = project_root()
    cfg = load_json(root / "config" / "sources.json")
    if not cfg:
        log.error("config/sources.json missing")
        return 2

    configured_since = cfg["window"]["since"]
    since = effective_window_since(configured_since)
    log.info("crawl window since %s (config floor %s)", since, configured_since)
    defaults = cfg["defaults"]
    topics = load_topics()
    tombstones = load_tombstones()
    existing_list, tombstoned = filter_deleted(load_articles(), tombstones)
    if tombstoned:
        log.warning("dropped %d tombstoned rows from local dataset", len(tombstoned))
    existing = {row["id"]: row for row in existing_list}

    client = PoliteClient(
        user_agent=defaults["user_agent"],
        timeout=int(defaults.get("timeout_sec", 30)),
        connect_timeout=int(defaults.get("connect_timeout_sec", 15)),
        min_delay=float(defaults.get("min_delay_sec", 2.2)),
        respect_robots=bool(defaults.get("respect_robots", True)),
        http_cache=ConditionalCache(root / "data" / "http-cache.json"),
    )

    selected = cfg["sources"]
    if args.sources != "all":
        wanted = {s.strip() for s in args.sources.split(",") if s.strip()}
        selected = [s for s in selected if s["id"] in wanted]
        missing = wanted - {s["id"] for s in selected}
        if missing:
            log.warning("unknown/disabled source ids: %s", ", ".join(sorted(missing)))

    overrides = load_overrides()
    override_hits: dict[str, dict[str, Any]] = {}
    for row in apply_overrides(existing_list, overrides, topics.names):
        override_hits[row["id"]] = row

    sources_by_name = {s["name"]: s for s in cfg["sources"]}
    intro_backfill = {"attempted": 0, "filled": 0, "errors": 0}
    if not args.no_detail:
        intro_backfill = backfill_intros(existing_list, sources_by_name, client)
        log.info(
            "intro backfill: attempted=%d filled=%d errors=%d",
            intro_backfill["attempted"], intro_backfill["filled"], intro_backfill["errors"],
        )

    report: dict[str, Any] = {
        "generated_at": now_iso(),
        "window_since": since,
        "classification": args.llm,
        "sources": [],
        "disabled_sources": cfg.get("disabled_sources", []),
        "skipped_sources": cfg.get("skipped_sources", []),
        "intro_backfill": intro_backfill,
    }
    all_kept: list[dict[str, Any]] = []

    def host_key(source: dict[str, Any]) -> str:
        raw = source.get("list_url") or source.get("rss") or source.get("api") or ""
        return urlsplit(raw).netloc.lower() or source["id"]

    def skip_reason(source: dict[str, Any]) -> str:
        rule = (cfg.get("skip_sources") or {}).get(source["id"])
        if not isinstance(rule, dict):
            return ""
        until = str(rule.get("until") or "").strip()
        if until:
            try:
                if datetime.now(CST).date() > date.fromisoformat(until):
                    return ""
            except ValueError:
                pass
        return str(rule.get("reason") or "按配置跳过")

    def process_source(source: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        entry: dict[str, Any] = {
            "id": source["id"],
            "name": source["name"],
            "company": source["company"],
            "status": "ok",
            "fetched": 0,
            "kept": 0,
            "outlines": 0,
            "errors": [],
            "notes": [],
        }
        if not source.get("enabled", True):
            entry["status"] = "disabled"
            return entry, []
        reason = skip_reason(source)
        if reason:
            entry["status"] = "skipped"
            entry["notes"].append(f"配置跳过：{reason}")
            entry["duration_sec"] = 0
            entry["attempts"] = 0
            entry["retries"] = 0
            entry["error"] = ""
            return entry, []

        log.info("=== %s (%s) ===", source["name"], source["id"])
        client.set_source_timeout(
            source.get("connect_timeout_sec", defaults.get("connect_timeout_sec", 15)),
            source.get("timeout_sec", defaults.get("timeout_sec", 30)),
        )
        client.begin_source()
        started = time.time()
        kept: list[dict[str, Any]] = []
        detail_errors: list[str] = []
        try:
            effective = {**source, "max_pages": args.max_pages} if args.max_pages else source
            raw = crawl_source(effective, client, cfg.get("official_accounts", {}).get("aliyun", []))
            entry["fetched"] = len(raw)
            kept, counts = prefilter(raw, cfg, since)
            entry.update(counts)
            if effective.get("adapter") == "aliyun_feed":
                entry["notes"].append("仅官方号白名单；营销/SEO 标题已过滤")
            if args.max_per_source:
                kept = kept[: args.max_per_source]
            kept, deleted_skipped = filter_deleted(kept, tombstones)
            entry["deleted_skipped"] = len(deleted_skipped)
            entry["kept"] = len(kept)
            if not kept:
                entry["status"] = "empty"
                entry["notes"].append("窗口与 Agent 关键词过滤后无文章")
            enriched = enrich_all(
                kept,
                effective,
                client,
                existing,
                no_detail=args.no_detail,
                refresh=args.refresh_details,
            )
            entry["outlines"] = sum(1 for item in kept if item.get("outline"))
            detail_errors = [item.get("_detail_error") for item in kept if item.get("_detail_error")]
            if detail_errors:
                entry["errors"].extend(detail_errors[:5])
                entry["notes"].append(f"{len(detail_errors)} 篇详情页抓取失败，大纲留空")
            entry["detail_enriched"] = enriched
            log.info(
                "%s: fetched=%d window=%d kept=%d outlines=%d",
                source["id"], len(raw), counts["fetched"] - counts["no_date"] - counts["out_of_window"],
                len(kept), entry["outlines"],
            )
        except NotModified:
            entry["status"] = "not_modified"
            entry["notes"].append("条件请求返回 304，列表未变更")
        except Exception as exc:  # noqa: BLE001 - one bad source must not stop the run
            entry["status"] = "error"
            entry["errors"].append(f"{type(exc).__name__}: {exc}")
            log.exception("source %s failed", source["id"])
        if client.cache:
            if entry["status"] == "error" or detail_errors:
                client.cache.rollback()
            else:
                client.cache.commit()
        entry["attempts"] = client.attempts
        entry["retries"] = client.retries
        entry["error"] = "; ".join(entry["errors"][:3]) or (client.request_errors[-1] if client.request_errors else "")
        entry["duration_sec"] = round(time.time() - started, 1)
        return entry, kept

    workers = int(args.workers or defaults.get("concurrency", 5))
    workers = max(1, min(8, workers, max(1, len(selected))))
    pending = list(selected)
    active: set[str] = set()
    results: dict[int, tuple[dict[str, Any], list[dict[str, Any]]]] = {}
    order = {source["id"]: index for index, source in enumerate(selected)}
    scheduler = threading.Condition()

    def worker() -> None:
        while True:
            with scheduler:
                if not pending:
                    return
                pick = None
                for index, source in enumerate(pending):
                    if host_key(source) not in active:
                        pick = index
                        break
                if pick is None:
                    scheduler.wait()
                    continue
                source = pending.pop(pick)
                key = host_key(source)
                active.add(key)
            try:
                entry, kept = process_source(source)
                results[order[source["id"]]] = (entry, kept)
            except Exception as exc:  # noqa: BLE001 - keep other workers running
                entry = {
                    "id": source["id"],
                    "name": source["name"],
                    "company": source.get("company", ""),
                    "status": "error",
                    "fetched": 0,
                    "kept": 0,
                    "outlines": 0,
                    "errors": [f"{type(exc).__name__}: {exc}"],
                    "notes": [],
                    "error": str(exc),
                    "duration_sec": 0,
                    "attempts": 0,
                    "retries": 0,
                }
                results[order[source["id"]]] = (entry, [])
            finally:
                with scheduler:
                    active.discard(key)
                    scheduler.notify_all()

    if selected:
        log.info("crawling %d sources with %d workers", len(selected), workers)
        threads = [threading.Thread(target=worker, daemon=True) for _ in range(workers)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

    for index, source in enumerate(selected):
        if index not in results:
            results[index] = (
                {
                    "id": source["id"],
                    "name": source["name"],
                    "company": source.get("company", ""),
                    "status": "error",
                    "fetched": 0,
                    "kept": 0,
                    "outlines": 0,
                    "errors": ["worker did not finish"],
                    "notes": [],
                    "error": "worker did not finish",
                    "duration_sec": 0,
                    "attempts": 0,
                    "retries": 0,
                },
                [],
            )
    report["sources"] = [results[index][0] for index in range(len(selected))]
    report["concurrency"] = workers
    all_kept = [item for index in range(len(selected)) for item in results[index][1]]

    all_kept = dedupe_across(all_kept)
    all_kept, duplicates = drop_existing_duplicates(all_kept, existing_list)
    all_kept, deleted_skipped = filter_deleted(all_kept, tombstones)
    report["deleted_skipped"] = len(deleted_skipped)
    for row in apply_overrides(all_kept, overrides, topics.names):
        override_hits[row["id"]] = row

    existing_by_id = {row["id"]: row for row in existing_list}
    to_classify: list[dict[str, Any]] = []
    for item in all_kept:
        old = existing_by_id.get(item["id"])
        if old and old.get("tag_status") in ("done", "tip"):
            item["tags"] = old.get("tags", [])
            item["is_agent"] = old.get("is_agent")
            item["agent_confidence"] = old.get("agent_confidence")
            item["agent_reason"] = old.get("agent_reason", "")
            item["tag_status"] = old.get("tag_status")
            for key in ("confidence", "relevance_confidence"):
                if old.get(key):
                    item[key] = old[key]
        else:
            to_classify.append(item)

    kept_ids = {item["id"] for item in all_kept}
    for row in existing_list:
        if row["id"] not in kept_ids and row.get("tag_status") in ("pending", "pending_relevance", "pending_tag"):
            retry = {**row}
            all_kept.append(retry)
            to_classify.append(retry)

    llm_stats = classify_articles(to_classify, topics, mode=args.llm)
    if llm_stats.get("llm_ok"):
        change = maybe_add_topic(topics, all_kept) or maybe_merge_topics(topics, all_kept)
        if change:
            llm_stats["tag_change"] = change
    report["classification_stats"] = llm_stats

    by_override: dict[str, int] = {}
    for row in override_hits.values():
        for tag in row.get("tags") or []:
            by_override[tag] = by_override.get(tag, 0) + 1
    report["tag_overrides"] = {
        "count": len(override_hits),
        "by_tag": by_override,
        "articles": [
            {"id": row["id"], "title": row.get("title"), "url": row.get("url"), "tags": row.get("tags")}
            for row in sorted(override_hits.values(), key=lambda item: item.get("published_at") or "", reverse=True)
        ],
    }

    report["finished_at"] = now_iso()
    report["failed_sources"] = [row["id"] for row in report["sources"] if row.get("status") == "error"]

    if args.dry_run:
        report["dry_run"] = True
        report["stats"] = dataset_stats(all_kept)
        dump_json(REPORT_PATH, report)
        print_summary(report)
        return 0

    merged, merge_stats = merge_articles(existing_list, all_kept)
    save_articles(merged)
    if client.cache:
        client.cache.save()
    report["merge"] = {**merge_stats, "duplicate": duplicates}
    report["stats"] = dataset_stats(merged)
    by_tag = report["stats"].get("by_tag", {})
    report["tag_support"] = {
        "topic_count": len(topics.names),
        "active_count": sum(1 for count in by_tag.values() if count >= 3),
        "active": {name: count for name, count in by_tag.items() if count >= 3},
        "below_min": {name: count for name, count in by_tag.items() if count < 3},
    }
    dump_json(REPORT_PATH, report)
    print_summary(report)
    return 0


def ingest_single(args: argparse.Namespace) -> int:
    root = project_root()
    cfg = load_json(root / "config" / "sources.json")
    defaults = cfg["defaults"]
    topics = load_topics()
    tombstones = load_tombstones()
    if is_deleted({"id": article_id(args.url), "url": args.url}, tombstones):
        report = {
            "generated_at": now_iso(),
            "url": args.url,
            "status": "deleted",
            "error": "文章已在删除名单中，拒绝重新收录",
        }
        dump_json(REPORT_PATH, report)
        print("skipped: article was permanently deleted and will not be re-added")
        return 0
    client = PoliteClient(
        user_agent=defaults["user_agent"],
        timeout=int(defaults.get("timeout_sec", 30)),
        connect_timeout=int(defaults.get("connect_timeout_sec", 15)),
        min_delay=float(defaults.get("min_delay_sec", 2.2)),
        respect_robots=bool(defaults.get("respect_robots", True)),
    )
    try:
        candidate = ingest_url(args.url, client, topics, mode=args.llm, title=args.title)
    except Exception as exc:  # noqa: BLE001
        log.error("ingest failed: %s", exc)
        report = {
            "generated_at": now_iso(),
            "url": args.url,
            "status": "error",
            "error": f"{type(exc).__name__}: {exc}",
        }
        dump_json(REPORT_PATH, report)
        return 1

    existing, _ = filter_deleted(load_articles(), tombstones)
    merged, merge_stats = merge_articles(existing, [candidate])
    if not args.dry_run:
        save_articles(merged)
    report = {
        "generated_at": now_iso(),
        "url": args.url,
        "status": "ok",
        "article": {
            k: candidate.get(k)
            for k in (
                "id", "company", "source", "account", "title", "url", "published_at",
                "intro", "tags", "tag_status", "confidence", "relevance_confidence",
                "manual_status", "robots_exception",
            )
        },
        "merge": merge_stats,
        "stats": dataset_stats(merged),
    }
    dump_json(REPORT_PATH, report)
    print(f"ingested: {candidate['title']} ({candidate['company']})")
    print(f"tags: {', '.join(candidate.get('tags', []))}")
    return 0


def print_summary(report: dict[str, Any]) -> None:
    print("\n=== crawl summary ===")
    print(f"{'source':30} {'fetched':>8} {'kept':>5} {'outline':>8} {'status':>8}")
    for entry in report.get("sources", []):
        print(
            f"{entry['id'][:30]:30} {entry.get('fetched', 0):>8} {entry.get('kept', 0):>5} "
            f"{entry.get('outlines', 0):>8} {entry.get('status', ''):>8}"
        )
    stats = report.get("stats", {})
    print(f"\ntotal articles: {stats.get('total')} | with outline: {stats.get('with_outline')}")
    print("by company:", stats.get("by_company"))
    print("by tag:", stats.get("by_tag"))
    if report.get("merge"):
        print("merge:", report["merge"])
    if report.get("classification_stats"):
        print("classification:", report["classification_stats"])


def main() -> int:
    args = parse_args()
    configure_logging(args.verbose)
    if args.url:
        return ingest_single(args)
    return crawl_all(args)


if __name__ == "__main__":
    raise SystemExit(main())
