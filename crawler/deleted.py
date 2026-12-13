"""Permanently delete articles from a GitHub issue body.

Issue body format::

    <!-- deleted-sync -->
    delete: <id1>,<id2>

Tombstones live in ``data/deleted.json`` as
``{id, url, title, deleted_at}`` records. Matching uses both the article id and
the normalized URL, so later crawls cannot re-add a deleted article even if the
link gains tracking parameters or a duplicate row exists under another id.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Iterable

from .util import article_id, dump_json, load_json, normalize_url, now_iso, project_root

MARKER = "<!-- deleted-sync -->"
RESULT_MARKER = "<!-- agenthot-deleted-result -->"
MAX_IDS = 200
DELETED_PATH = project_root() / "data" / "deleted.json"
ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")
ACTION_RE = re.compile(r"^\s*(delete|deleted|删除)\s*[:：]\s*(.*)$", re.IGNORECASE)
SPLIT_RE = re.compile(r"[,，、\s]+")


def has_marker(body: str | None) -> bool:
    return MARKER in (body or "")


def _tokens(raw: str) -> list[str]:
    return [token for token in SPLIT_RE.split(raw or "") if token]


def parse_issue_body(body: str | None) -> dict[str, Any]:
    """Return requested delete ids plus rejected tokens; deduped, order kept."""
    text = body or ""
    parsed: dict[str, Any] = {
        "marker": has_marker(text),
        "delete": [],
        "invalid": [],
    }
    if not text:
        return parsed

    delete: list[str] = []
    invalid: list[str] = []
    for line in text.splitlines():
        match = ACTION_RE.match(line)
        if not match:
            continue
        for token in _tokens(match.group(2)):
            if not ID_RE.match(token):
                if token not in invalid:
                    invalid.append(token)
            elif token not in delete:
                delete.append(token)

    parsed["delete"] = delete[:MAX_IDS]
    parsed["invalid"] = invalid[:MAX_IDS]
    return parsed


def _as_id_list(values: Iterable[Any]) -> list[str]:
    out: list[str] = []
    for value in values:
        token = str(value or "").strip()
        if ID_RE.match(token) and token not in out:
            out.append(token)
    return out


def load_tombstones(path: Path | str | None = None) -> list[dict[str, Any]]:
    data = load_json(Path(path) if path else DELETED_PATH, default=[])
    if isinstance(data, dict):
        data = data.get("deleted", [])
    tombstones: list[dict[str, Any]] = []
    for row in data if isinstance(data, list) else []:
        if not isinstance(row, dict):
            continue
        url = normalize_url(str(row.get("url") or ""))
        aid = str(row.get("id") or "")
        if not aid and url:
            aid = article_id(url)
        if not aid and not url:
            continue
        tombstones.append(
            {
                "id": aid,
                "url": url,
                "title": str(row.get("title") or ""),
                "deleted_at": str(row.get("deleted_at") or ""),
            }
        )
    return tombstones


def tombstone_index(tombstones: Iterable[dict[str, Any]]) -> tuple[set[str], set[str]]:
    ids: set[str] = set()
    urls: set[str] = set()
    for row in tombstones:
        if row.get("id"):
            ids.add(str(row["id"]))
        if row.get("url"):
            normal = normalize_url(str(row["url"]))
            if normal:
                urls.add(normal)
    return ids, urls


def is_deleted(article: dict[str, Any], tombstones: Iterable[dict[str, Any]]) -> bool:
    ids, urls = tombstone_index(tombstones)
    aid = str(article.get("id") or "") or article_id(str(article.get("url") or ""))
    normal = normalize_url(str(article.get("url") or ""))
    return bool((aid and aid in ids) or (normal and normal in urls))


def filter_deleted(
    articles: Iterable[dict[str, Any]],
    tombstones: Iterable[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Split articles into kept rows and tombstoned rows (id or URL match)."""
    tombstone_list = list(tombstones)
    ids, urls = tombstone_index(tombstone_list)
    if not ids and not urls:
        rows = list(articles)
        return rows, []

    kept: list[dict[str, Any]] = []
    removed: list[dict[str, Any]] = []
    for row in articles:
        aid = str(row.get("id") or "") or article_id(str(row.get("url") or ""))
        normal = normalize_url(str(row.get("url") or ""))
        if (aid and aid in ids) or (normal and normal in urls):
            removed.append(row)
        else:
            kept.append(row)
    return kept, removed


def apply_deletions(
    articles: list[dict[str, Any]],
    request_ids: Iterable[str],
    tombstones: list[dict[str, Any]],
    deleted_at: str | None = None,
) -> dict[str, Any]:
    """Remove requested articles (and same-URL duplicates) from the dataset.

    Mutates ``articles`` and ``tombstones`` in place. Unknown ids are reported
    but never create tombstones; already-deleted ids are no-ops, so repeated
    issues stay idempotent.
    """
    stamp = deleted_at or now_iso()
    ids, urls = tombstone_index(tombstones)
    requested = _as_id_list(request_ids)
    by_id = {row.get("id"): row for row in articles if row.get("id")}

    removed_rows: list[dict[str, Any]] = []
    removed_keys: set[str] = set()
    deleted: list[str] = []
    unknown: list[str] = []
    already_deleted: list[str] = []

    for aid in requested:
        row = by_id.get(aid)
        if row is None:
            if aid in ids:
                already_deleted.append(aid)
            else:
                unknown.append(aid)
            continue

        target_url = normalize_url(str(row.get("url") or ""))
        matched = [
            item
            for item in articles
            if item.get("id") == aid
            or (target_url and normalize_url(str(item.get("url") or "")) == target_url)
        ]
        for item in matched:
            normal = normalize_url(str(item.get("url") or ""))
            item_id = str(item.get("id") or "") or (article_id(normal) if normal else "")
            key = item_id or normal
            if not key or key in removed_keys:
                continue
            removed_keys.add(key)
            removed_rows.append(item)
            if item_id:
                ids.add(item_id)
            if normal:
                urls.add(normal)
            if item_id and not any(t.get("id") == item_id for t in tombstones):
                tombstones.append(
                    {
                        "id": item_id,
                        "url": normal,
                        "title": str(item.get("title") or ""),
                        "deleted_at": stamp,
                    }
                )
        deleted.append(aid)

    if removed_rows:
        removed_ids = {id(item) for item in removed_rows}
        articles[:] = [row for row in articles if id(row) not in removed_ids]

    return {
        "requested": requested,
        "deleted": deleted,
        "removed": [str(item.get("id") or "") for item in removed_rows],
        "removed_count": len(removed_rows),
        "unknown": unknown,
        "already_deleted": already_deleted,
        "noop": list(already_deleted),
        "tombstones": len(tombstones),
        "total": len(articles),
        "changed": bool(removed_rows),
    }


def sync(
    body: str | None,
    data_path: Path | None = None,
    deleted_path: Path | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    parsed = parse_issue_body(body)
    report: dict[str, Any] = {
        "status": "ok",
        "marker": parsed["marker"],
        "invalid": parsed["invalid"],
        "requested": parsed["delete"],
        "deleted": [],
        "removed": [],
        "removed_count": 0,
        "unknown": [],
        "already_deleted": [],
        "noop": [],
        "tombstones": 0,
        "total": 0,
        "changed": False,
        "dry_run": dry_run,
    }
    if not parsed["marker"]:
        report["status"] = "skipped"
        report["error"] = "missing <!-- deleted-sync --> marker"
        return report

    from .store import load_articles, save_articles

    articles = load_articles(data_path)
    tombstones = load_tombstones(deleted_path)
    result = apply_deletions(articles, parsed["delete"], tombstones)
    report.update(result)
    if report["changed"] and not dry_run:
        save_articles(articles, data_path)
        dump_json(Path(deleted_path) if deleted_path else DELETED_PATH, tombstones)
    return report


def render_comment(report: dict[str, Any]) -> str:
    lines = ["### 删除同步结果", ""]
    if report.get("status") == "skipped":
        lines.append(f"未处理：{report.get('error', '缺少标记')}")
        lines.append("")
        lines.append(RESULT_MARKER)
        return "\n".join(lines)

    lines.append(f"- 删除文章：**{len(report['deleted'])}** 条")
    if report["removed_count"] != len(report["deleted"]):
        lines.append(f"- 实际移除记录：**{report['removed_count']}** 条（含同链接重复）")
    if report["unknown"]:
        lines.append(f"- 未知文章 id，已忽略：{', '.join(report['unknown'])}")
    if report["already_deleted"]:
        lines.append(f"- 已在删除名单，无需重复处理：{', '.join(report['already_deleted'])}")
    if report["invalid"]:
        lines.append(f"- 格式不合法，已忽略：{', '.join(report['invalid'])}")
    lines.append("")
    if report["changed"]:
        lines.append(
            f"已从 `data/articles.json` 永久移除，并写入 `data/deleted.json`（共 {report['tombstones']} 条墓碑），"
            "后续抓取不会再次收录。"
        )
        lines.append("删除不可恢复；一两分钟后所有设备都会同步。")
    else:
        lines.append("本次没有产生数据变更（重复提交不会重复删除）。")
    lines.append("")
    lines.append(RESULT_MARKER)
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="permanently delete articles from issue body")
    parser.add_argument("--body-file", required=True)
    parser.add_argument("--report", default="")
    parser.add_argument("--data", default="")
    parser.add_argument("--deleted", default="")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--comment-out", default="")
    args = parser.parse_args()

    body = Path(args.body_file).read_text(encoding="utf-8")
    report = sync(
        body,
        data_path=Path(args.data) if args.data else None,
        deleted_path=Path(args.deleted) if args.deleted else None,
        dry_run=args.dry_run,
    )
    if args.report:
        Path(args.report).write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    if args.comment_out:
        Path(args.comment_out).write_text(render_comment(report) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
