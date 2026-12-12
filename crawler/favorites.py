"""Sync the protected "我的收藏" category from a GitHub issue body.

Issue body format::

    <!-- favorites-sync -->
    add: <id1>,<id2>
    remove: <id3>

Articles carry an independent ``favorite`` boolean; the value never enters the
``tags`` array, so the tag model can neither see nor overwrite it.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Iterable

from .store import load_articles, save_articles

MARKER = "<!-- favorites-sync -->"
MAX_IDS = 500
ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")
ACTION_RE = re.compile(r"^\s*(add|remove)\s*[:：]\s*(.*)$", re.IGNORECASE)
SPLIT_RE = re.compile(r"[,，、\s]+")


def has_marker(body: str | None) -> bool:
    return MARKER in (body or "")


def _tokens(raw: str) -> list[str]:
    return [token for token in SPLIT_RE.split(raw or "") if token]


def parse_issue_body(body: str | None) -> dict[str, Any]:
    """Return add/remove ids plus rejected tokens; order is preserved and deduped."""
    text = body or ""
    parsed: dict[str, Any] = {
        "marker": has_marker(text),
        "add": [],
        "remove": [],
        "invalid": [],
    }
    if not text:
        return parsed

    add: list[str] = []
    remove: list[str] = []
    invalid: list[str] = []
    for line in text.splitlines():
        match = ACTION_RE.match(line)
        if not match:
            continue
        action = match.group(1).lower()
        target = add if action == "add" else remove
        for token in _tokens(match.group(2)):
            if not ID_RE.match(token):
                if token not in invalid:
                    invalid.append(token)
            elif token not in target:
                target.append(token)

    parsed["add"] = add[:MAX_IDS]
    parsed["remove"] = remove[:MAX_IDS]
    parsed["invalid"] = invalid[:MAX_IDS]
    return parsed


def _as_id_list(values: Iterable[Any]) -> list[str]:
    out: list[str] = []
    for value in values:
        token = str(value or "").strip()
        if ID_RE.match(token) and token not in out:
            out.append(token)
    return out


def apply_favorites(
    articles: list[dict[str, Any]],
    add: Iterable[str],
    remove: Iterable[str],
) -> dict[str, Any]:
    """Set favorite=true/false for known ids. Idempotent: repeats become no-ops."""
    by_id = {row.get("id"): row for row in articles if row.get("id")}
    add_ids = _as_id_list(add)
    remove_ids = _as_id_list(remove)

    both = [aid for aid in add_ids if aid in set(remove_ids)]
    add_ids = [aid for aid in add_ids if aid not in both]
    remove_ids = [aid for aid in remove_ids if aid not in both]

    unknown = [aid for aid in [*add_ids, *remove_ids] if aid not in by_id]
    added: list[str] = []
    removed: list[str] = []
    noop: list[str] = []

    for aid in add_ids:
        row = by_id.get(aid)
        if row is None:
            continue
        if row.get("favorite") is True:
            noop.append(aid)
        else:
            row["favorite"] = True
            added.append(aid)

    for aid in remove_ids:
        row = by_id.get(aid)
        if row is None:
            continue
        if row.get("favorite") is True:
            row["favorite"] = False
            removed.append(aid)
        else:
            noop.append(aid)

    return {
        "add_requested": add_ids,
        "remove_requested": remove_ids,
        "added": added,
        "removed": removed,
        "noop": noop,
        "unknown": unknown,
        "conflicts": both,
        "total_favorites": sum(1 for row in articles if row.get("favorite") is True),
        "changed": bool(added or removed),
    }


def sync(
    body: str | None,
    data_path: Path | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    parsed = parse_issue_body(body)
    report: dict[str, Any] = {
        "status": "ok",
        "marker": parsed["marker"],
        "invalid": parsed["invalid"],
        "add_requested": parsed["add"],
        "remove_requested": parsed["remove"],
        "added": [],
        "removed": [],
        "noop": [],
        "unknown": [],
        "conflicts": [],
        "total_favorites": 0,
        "changed": False,
        "dry_run": dry_run,
    }
    if not parsed["marker"]:
        report["status"] = "skipped"
        report["error"] = "missing <!-- favorites-sync --> marker"
        return report

    articles = load_articles(data_path)
    result = apply_favorites(articles, parsed["add"], parsed["remove"])
    report.update(result)
    if report["changed"] and not dry_run:
        save_articles(articles, data_path)
    return report


def render_comment(report: dict[str, Any]) -> str:
    lines = ["### 收藏同步结果", ""]
    if report.get("status") == "skipped":
        lines.append(f"未处理：{report.get('error', '缺少标记')}")
        lines.append("")
        lines.append("<!-- agenthot-favorites-result -->")
        return "\n".join(lines)

    lines.append(f"- 新增收藏：**{len(report['added'])}** 条")
    lines.append(f"- 取消收藏：**{len(report['removed'])}** 条")
    if report["noop"]:
        lines.append(f"- 无需变更：{len(report['noop'])} 条")
    if report["conflicts"]:
        lines.append(f"- 同时出现在 add/remove，已忽略：{', '.join(report['conflicts'])}")
    if report["unknown"]:
        lines.append(f"- 未知文章 id，已忽略：{', '.join(report['unknown'])}")
    if report["invalid"]:
        lines.append(f"- 格式不合法，已忽略：{', '.join(report['invalid'])}")
    lines.append("")
    if report["changed"]:
        lines.append(
            f"已更新 `data/articles.json`，当前「我的收藏」共 **{report['total_favorites']}** 篇，"
            "一两分钟后两端都能看到。"
        )
    else:
        lines.append("本次没有产生数据变更（重复提交不会重复修改）。")
    lines.append("")
    lines.append("<!-- agenthot-favorites-result -->")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="sync protected favorites from issue body")
    parser.add_argument("--body-file", required=True)
    parser.add_argument("--report", default="")
    parser.add_argument("--data", default="")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--comment-out", default="")
    args = parser.parse_args()

    body = Path(args.body_file).read_text(encoding="utf-8")
    report = sync(
        body,
        data_path=Path(args.data) if args.data else None,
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
