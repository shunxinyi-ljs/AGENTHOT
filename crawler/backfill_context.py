"""One-off context backfill for stored articles that lack intro/summary/outline.

Selects pending articles whose intro+summary+outline is under 80 chars, refetches
the public detail page, and only fills intro/summary/outline. WeChat articles are
skipped because mp.weixin.qq.com disallows crawling.

Examples:
  python -m crawler.backfill_context --dry-run
  python -m crawler.backfill_context --max-seconds 600
"""

from __future__ import annotations

import argparse
import json
import logging
import time
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .classify import DONE_STATUSES, MIN_CONTEXT_CHARS, has_enough_context
from .extract import extract_headings, extract_intro_block, extract_summary, soup_of
from .fetch import FetchError, PlaywrightSession, PoliteClient
from .sources import enrich_candidate
from .store import DATA_PATH
from .util import dump_json, load_json, now_iso, project_root

log = logging.getLogger("agentbot.backfill")

INTRO_LIMIT = 500
REQUEST_TIMEOUT = 15
RETRIES = 1


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Backfill intro/summary/outline for short-context articles")
    parser.add_argument("--max-seconds", type=int, default=600, help="stop after this many seconds (default 600)")
    parser.add_argument("--limit", type=int, default=0, help="process at most N articles (debug)")
    parser.add_argument("--dry-run", action="store_true", help="only list candidates, do not fetch")
    parser.add_argument("--report", default="", help="optional path to write a JSON report")
    parser.add_argument("--data", default=str(DATA_PATH), help="articles.json path")
    return parser.parse_args()


def _host(url: str) -> str:
    return urlsplit(url or "").netloc.lower()


def _is_wechat(url: str) -> bool:
    return _host(url) == "mp.weixin.qq.com"


def build_client(cfg: dict[str, Any]) -> PoliteClient:
    defaults = cfg.get("defaults", {})
    client = PoliteClient(
        defaults.get("user_agent", "AGENTHOT/1.0"),
        REQUEST_TIMEOUT,
        REQUEST_TIMEOUT,
        float(defaults.get("min_delay_sec", 2.2)),
        bool(defaults.get("respect_robots", True)),
    )
    client.set_source_timeout(REQUEST_TIMEOUT, REQUEST_TIMEOUT)
    return client


def _juejin_detail(url: str, client: PoliteClient, playwright: PlaywrightSession) -> dict[str, Any]:
    if not client.allowed(url):
        raise FetchError(url, "blocked by robots.txt")
    last_exc: Exception | None = None
    html = ""
    for attempt in range(RETRIES + 1):
        page = playwright.new_page()
        try:
            page.set_default_timeout(REQUEST_TIMEOUT * 1000)
            client.wait(url)
            page.goto(url, wait_until="domcontentloaded", timeout=REQUEST_TIMEOUT * 1000)
            page.wait_for_timeout(2500)
            html = page.content()
            break
        except Exception as exc:  # noqa: BLE001 - retry once, then report and skip
            last_exc = exc
            if attempt < RETRIES:
                time.sleep(2)
        finally:
            page.close()
    if not html:
        raise FetchError(url, f"playwright failed: {last_exc}")

    soup = soup_of(html)
    selector = "article" if soup.select_one("article") else None
    return {
        "intro": extract_intro_block(soup, selector, limit=INTRO_LIMIT, max_paragraphs=4),
        "summary": extract_summary(soup, selector),
        "outline": extract_headings(soup, selector),
    }


def _http_detail(
    row: dict[str, Any],
    source: dict[str, Any],
    client: PoliteClient,
) -> dict[str, Any]:
    candidate = {
        "id": row.get("id"),
        "url": row["url"],
        "title": row.get("title", ""),
        "intro": "",
        "summary": "",
        "outline": [],
    }
    enrich_candidate(
        candidate,
        source,
        client,
        force_intro=True,
        retries=RETRIES,
        intro_limit=INTRO_LIMIT,
        intro_paragraphs=4,
    )
    if candidate.get("_detail_error"):
        raise FetchError(row["url"], str(candidate["_detail_error"]))
    return {
        "intro": candidate.get("intro") or "",
        "summary": candidate.get("summary") or "",
        "outline": candidate.get("outline") or [],
    }


def fetch_detail(
    row: dict[str, Any],
    source: dict[str, Any],
    client: PoliteClient,
    playwright: PlaywrightSession | None,
) -> dict[str, Any]:
    adapter = source.get("adapter")
    if adapter == "juejin" or _host(row["url"]) == "juejin.cn":
        if playwright is None:
            raise RuntimeError("playwright session unavailable")
        return _juejin_detail(row["url"], client, playwright)
    return _http_detail(row, source, client)


def apply_detail(row: dict[str, Any], detail: dict[str, Any]) -> list[str]:
    changed: list[str] = []
    old_intro = str(row.get("intro") or "").strip()
    new_intro = str(detail.get("intro") or "").strip()
    if new_intro and len(old_intro) < MIN_CONTEXT_CHARS and len(new_intro) > len(old_intro):
        row["intro"] = new_intro
        changed.append("intro")

    old_summary = str(row.get("summary") or "").strip()
    new_summary = str(detail.get("summary") or "").strip()
    if new_summary and len(new_summary) > len(old_summary):
        row["summary"] = new_summary
        changed.append("summary")

    old_outline = row.get("outline") or []
    new_outline = detail.get("outline") or []
    if len(new_outline) > len(old_outline):
        row["outline"] = new_outline
        changed.append("outline")
    return changed


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = parse_args()
    started = time.monotonic()
    data_path = Path(args.data)
    rows = load_json(data_path, default=[])
    if not isinstance(rows, list):
        raise SystemExit(f"unexpected articles payload: {args.data}")

    candidates = [
        row for row in rows
        if row.get("tag_status") not in DONE_STATUSES and not has_enough_context(row)
    ]
    wechat = [row for row in candidates if _is_wechat(row.get("url", ""))]
    targets = [row for row in candidates if not _is_wechat(row.get("url", ""))]
    if args.limit:
        targets = targets[: args.limit]

    print(json.dumps({
        "total_articles": len(rows),
        "short_context_pending": len(candidates),
        "wechat_skipped": len(wechat),
        "fetch_targets": len(targets),
        "by_source": dict(Counter(row.get("source") or "?" for row in targets)),
    }, ensure_ascii=False, indent=2))
    if args.dry_run:
        return 0

    cfg = load_json(project_root() / "config" / "sources.json", default={})
    sources_by_name = {s.get("name"): s for s in cfg.get("sources", [])}
    client = build_client(cfg)
    failures: list[dict[str, str]] = []
    no_content: list[str] = []
    updated = 0
    resolved = 0
    processed = 0
    unprocessed: list[str] = []

    with ExitStack() as stack:
        playwright: PlaywrightSession | None = None
        for index, row in enumerate(targets):
            if time.monotonic() - started >= args.max_seconds:
                unprocessed = [item.get("id", "") for item in targets[index:]]
                log.warning("time budget reached; %d targets left", len(unprocessed))
                break
            url = row.get("url") or ""
            source = sources_by_name.get(row.get("source") or "")
            if source is None:
                source = {"adapter": "generic", "name": row.get("source") or ""}
            adapter = source.get("adapter")
            if adapter == "juejin" or _host(url) == "juejin.cn":
                if playwright is None:
                    playwright = stack.enter_context(PlaywrightSession(client.user_agent, client))
            processed += 1
            try:
                detail = fetch_detail(row, source, client, playwright)
            except Exception as exc:  # noqa: BLE001 - skip failures and continue
                log.warning("backfill failed for %s: %s", url, exc)
                failures.append({"id": row.get("id", ""), "url": url, "error": str(exc)[:300]})
                continue
            changed = apply_detail(row, detail)
            if not changed:
                no_content.append(row.get("id", ""))
                continue
            dump_json(data_path, rows)
            updated += 1
            if has_enough_context(row):
                resolved += 1
            log.info("backfilled %s (%s)", row.get("id"), ",".join(changed))

    remaining = [
        row for row in rows
        if row.get("tag_status") not in DONE_STATUSES and not has_enough_context(row)
    ]
    report = {
        "started_at": now_iso(),
        "elapsed_sec": round(time.monotonic() - started, 1),
        "short_context_pending_before": len(candidates),
        "wechat_skipped": len(wechat),
        "targets": len(targets),
        "processed": processed,
        "updated": updated,
        "resolved": resolved,
        "no_content": len(no_content),
        "failed": len(failures),
        "failures": failures,
        "unprocessed": len(unprocessed),
        "unprocessed_ids": unprocessed,
        "remaining_short_total": len(remaining),
        "remaining_short_by_source": dict(Counter(row.get("source") or "?" for row in remaining)),
        "remaining_wechat": sum(1 for row in remaining if _is_wechat(row.get("url", ""))),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.report:
        dump_json(project_root() / args.report, report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
