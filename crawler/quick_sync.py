"""Apply quick favorite/deletion updates dispatched by the Cloudflare Worker."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Iterable

from .deleted import (
    MAX_IDS as MAX_DELETE_IDS,
    apply_deletions,
    load_tombstones,
)
from .favorites import MAX_IDS as MAX_FAVORITE_IDS, apply_favorites
from .store import load_articles, save_articles
from .util import dump_json, project_root

ACTIONS = ("favorite_add", "favorite_remove", "delete")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")
SPLIT_RE = re.compile(r"[,，、\s]+")
DELETED_PATH = project_root() / "data" / "deleted.json"


def parse_ids(raw: str | Iterable[str] | None) -> tuple[list[str], list[str]]:
    if isinstance(raw, str):
        tokens = [token for token in SPLIT_RE.split(raw.strip()) if token]
    else:
        tokens = [str(token).strip() for token in (raw or []) if str(token).strip()]
    ids: list[str] = []
    invalid: list[str] = []
    for token in tokens:
        if not ID_RE.match(token):
            if token not in invalid:
                invalid.append(token)
        elif token not in ids:
            ids.append(token)
    return ids, invalid


def sync(
    action: str,
    ids: str | Iterable[str] | None,
    data_path: Path | None = None,
    deleted_path: Path | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    report: dict[str, Any] = {
        "status": "ok",
        "action": action,
        "requested": [],
        "invalid": [],
        "changed": False,
        "dry_run": dry_run,
    }
    if action not in ACTIONS:
        report["status"] = "error"
        report["error"] = f"unsupported action: {action}"
        return report

    parsed, invalid = parse_ids(ids)
    limit = MAX_DELETE_IDS if action == "delete" else MAX_FAVORITE_IDS
    report["requested"] = parsed[:limit]
    report["invalid"] = invalid[:limit]

    articles = load_articles(data_path)
    if action in ("favorite_add", "favorite_remove"):
        add = report["requested"] if action == "favorite_add" else []
        remove = report["requested"] if action == "favorite_remove" else []
        result = apply_favorites(articles, add, remove)
        report.update(result)
        report["requested"] = parsed[:limit]
        report["action"] = action
        report["invalid"] = invalid[:limit]
        if result["changed"] and not dry_run:
            save_articles(articles, data_path)
        return report

    tombstones = load_tombstones(deleted_path)
    result = apply_deletions(articles, report["requested"], tombstones)
    report.update(result)
    report["requested"] = parsed[:limit]
    report["action"] = action
    report["invalid"] = invalid[:limit]
    if result["changed"] and not dry_run:
        save_articles(articles, data_path)
        dump_json(Path(deleted_path) if deleted_path else DELETED_PATH, tombstones)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="apply quick favorites/deletion sync")
    parser.add_argument("--action", required=True)
    parser.add_argument("--ids", required=True)
    parser.add_argument("--report", default="")
    parser.add_argument("--data", default="")
    parser.add_argument("--deleted", default="")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    report = sync(
        args.action,
        args.ids,
        data_path=Path(args.data) if args.data else None,
        deleted_path=Path(args.deleted) if args.deleted else None,
        dry_run=args.dry_run,
    )
    if args.report:
        Path(args.report).write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
