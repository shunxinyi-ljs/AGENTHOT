"""Tests for the daily crawl idempotency marker."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path

from crawler.crawl_state import (
    beijing_today,
    last_success_date,
    main,
    mark_success,
    parse_bool,
    read_state,
    should_skip,
)
from crawler.util import CST


class BeijingDateTests(unittest.TestCase):
    def test_utc_to_beijing_rollover(self):
        self.assertEqual(beijing_today(datetime(2026, 12, 13, 15, 59, tzinfo=timezone.utc)), "2026-12-13")
        self.assertEqual(beijing_today(datetime(2026, 12, 13, 16, 0, tzinfo=timezone.utc)), "2026-12-14")

    def test_naive_time_is_treated_as_beijing(self):
        self.assertEqual(beijing_today(datetime(2026, 12, 14, 8, 5)), "2026-12-14")

    def test_parse_bool(self):
        for value in ("true", "1", "YES", "on", True):
            self.assertTrue(parse_bool(value))
        for value in ("false", "0", "no", "", None, False):
            self.assertFalse(parse_bool(value))


class StateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "last-crawl.json"

    def tearDown(self):
        self.tmp.cleanup()

    def write_state(self, payload):
        self.path.write_text(json.dumps(payload), encoding="utf-8")

    def test_missing_state_does_not_skip(self):
        self.assertEqual(read_state(self.path), {})
        self.assertEqual(last_success_date(self.path), "")
        self.assertFalse(should_skip(today="2026-12-14", path=self.path))

    def test_corrupt_state_does_not_skip(self):
        self.path.write_text("{not json", encoding="utf-8")
        self.assertEqual(read_state(self.path), {})
        self.assertFalse(should_skip(today="2026-12-14", path=self.path))
        self.path.write_text("[]", encoding="utf-8")
        self.assertFalse(should_skip(today="2026-12-14", path=self.path))

    def test_same_day_skips_but_next_day_retries(self):
        self.write_state({"last_success_date": "2026-12-14"})
        self.assertTrue(should_skip(today="2026-12-14", path=self.path))
        self.assertFalse(should_skip(today="2026-12-15", path=self.path))

    def test_force_bypasses_marker(self):
        self.write_state({"last_success_date": "2026-12-14"})
        self.assertFalse(should_skip(force=True, today="2026-12-14", path=self.path))

    def test_mark_writes_today_and_makes_later_runs_skip(self):
        state = mark_success(
            today="2026-12-14",
            now=datetime(2026, 12, 14, 8, 3, tzinfo=CST),
            path=self.path,
        )
        self.assertEqual(state["last_success_date"], "2026-12-14")
        self.assertEqual(state["last_success_at"], "2026-12-14T08:03:00+08:00")
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["last_success_date"], "2026-12-14")
        self.assertTrue(should_skip(today="2026-12-14", path=self.path))
        self.assertFalse(should_skip(today="2026-12-15", path=self.path))


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.state = self.root / "last-crawl.json"
        self.output = self.root / "github-output"

    def tearDown(self):
        self.tmp.cleanup()

    def run_check(self, *extra):
        self.output.unlink(missing_ok=True)
        args = [
            "check",
            "--state", str(self.state),
            "--today", "2026-12-14",
            "--github-output", str(self.output),
            *extra,
        ]
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(args), 0)
        return self.output.read_text(encoding="utf-8")

    def test_cli_writes_skip_false_then_true(self):
        self.assertEqual(self.run_check(), "skip=false\n")
        mark_success(today="2026-12-14", path=self.state)
        self.assertEqual(self.run_check(), "skip=true\n")

    def test_cli_force_writes_skip_false(self):
        mark_success(today="2026-12-14", path=self.state)
        self.assertEqual(self.run_check("--force", "true"), "skip=false\n")


if __name__ == "__main__":
    unittest.main()
