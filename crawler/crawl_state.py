"""Daily crawl idempotency marker.

The scheduled workflow runs at 08:00/09:00/10:00/11:00 Beijing time. The
first successful crawl records the Beijing date in ``data/last-crawl.json``;
later runs on the same date exit before crawling. Failed crawls never write the
marker, so the next time slot can retry.
"""

from __future__ import annotations

import argparse
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Sequence

from .util import CST, dump_json, load_json, parse_datetime, project_root

STATE_PATH = project_root() / "data" / "last-crawl.json"
WINDOW_OVERLAP_HOURS = 48


def beijing_today(now: datetime | None = None) -> str:
    current = now or datetime.now(CST)
    if current.tzinfo is None:
        current = current.replace(tzinfo=CST)
    return current.astimezone(CST).date().isoformat()


def read_state(path: Path | str | None = None) -> dict[str, Any]:
    target = Path(path) if path else STATE_PATH
    try:
        data = load_json(target, default={})
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def last_success_date(path: Path | str | None = None) -> str:
    value = read_state(path).get("last_success_date")
    return value if isinstance(value, str) else ""


def effective_window_since(
    config_since: str,
    state: dict[str, Any] | None = None,
    path: Path | str | None = None,
) -> str:
    """Return the crawl lower bound: 48h before the last success, clamped to config."""
    floor = parse_datetime(config_since)
    if floor is None:
        raise ValueError(f"invalid window.since: {config_since!r}")
    current = state if isinstance(state, dict) else read_state(path)
    last = parse_datetime(current.get("last_success_at"))
    if last is None:
        return floor.isoformat(timespec="seconds")
    overlap = last - timedelta(hours=WINDOW_OVERLAP_HOURS)
    return max(floor, overlap).isoformat(timespec="seconds")


def parse_bool(value: Any) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def should_skip(force: bool = False, today: str | None = None, path: Path | str | None = None) -> bool:
    if force:
        return False
    return last_success_date(path) == (today or beijing_today())


def mark_success(
    today: str | None = None,
    now: datetime | None = None,
    path: Path | str | None = None,
) -> dict[str, Any]:
    current = now or datetime.now(CST)
    if current.tzinfo is None:
        current = current.replace(tzinfo=CST)
    current = current.astimezone(CST)
    state: dict[str, Any] = {
        "last_success_date": today or current.date().isoformat(),
        "last_success_at": current.isoformat(timespec="seconds"),
    }
    run_id = (os.environ.get("GITHUB_RUN_ID") or "").strip()
    repo = (os.environ.get("GITHUB_REPOSITORY") or "").strip()
    if run_id:
        state["run_id"] = run_id
        if repo:
            server = (os.environ.get("GITHUB_SERVER_URL") or "https://github.com").rstrip("/")
            state["run_url"] = f"{server}/{repo}/actions/runs/{run_id}"
    dump_json(Path(path) if path else STATE_PATH, state)
    return state


def write_github_output(path: str | None, skip: bool) -> None:
    if not path:
        return
    with Path(path).open("a", encoding="utf-8") as handle:
        handle.write(f"skip={'true' if skip else 'false'}\n")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser("check", help="exit with skip=true when today's crawl already succeeded")
    check.add_argument("--force", default="false", help="true/1/yes bypasses the daily marker")
    check.add_argument("--today", default="", help="override today's Beijing date (YYYY-MM-DD)")
    check.add_argument("--state", default="", help="state file path")
    check.add_argument("--github-output", default=os.environ.get("GITHUB_OUTPUT", ""))

    mark = sub.add_parser("mark", help="record a successful crawl for the current Beijing date")
    mark.add_argument("--today", default="", help="override today's Beijing date (YYYY-MM-DD)")
    mark.add_argument("--state", default="", help="state file path")

    args = parser.parse_args(argv)

    if args.command == "check":
        day = args.today or beijing_today()
        previous = last_success_date(args.state or None)
        skip = should_skip(parse_bool(args.force), day, args.state or None)
        if skip:
            print(f"::notice::AGENTHOT already completed its crawl for {day} (Beijing); skipping this run.")
        else:
            print(f"AGENTHOT crawl pending for {day} (Beijing); last success: {previous or 'none'}.")
        write_github_output(args.github_output, skip)
        return 0

    state = mark_success(today=args.today or None, path=args.state or None)
    print(f"Recorded AGENTHOT crawl success for {state['last_success_date']} (Beijing).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
