"""Tests for the incremental crawl window."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from crawler.crawl_state import WINDOW_OVERLAP_HOURS, effective_window_since
from crawler.util import in_window


class EffectiveWindowTests(unittest.TestCase):
    def test_last_success_uses_48_hour_overlap(self):
        self.assertEqual(WINDOW_OVERLAP_HOURS, 48)
        self.assertEqual(
            effective_window_since(
                "2025-12-12", {"last_success_at": "2026-12-14T09:47:34+08:00"}
            ),
            "2026-12-12T09:47:34+08:00",
        )

    def test_missing_state_uses_config_floor(self):
        self.assertEqual(
            effective_window_since("2025-12-12", {}),
            "2025-12-12T00:00:00+08:00",
        )

    def test_overlap_never_goes_before_config_floor(self):
        self.assertEqual(
            effective_window_since(
                "2025-12-12", {"last_success_at": "2025-12-13T00:00:00+08:00"}
            ),
            "2025-12-12T00:00:00+08:00",
        )

    def test_overlap_equal_to_floor_is_kept(self):
        self.assertEqual(
            effective_window_since(
                "2025-12-12", {"last_success_at": "2025-12-14T00:00:00+08:00"}
            ),
            "2025-12-12T00:00:00+08:00",
        )

    def test_non_beijing_timestamp_is_normalized(self):
        self.assertEqual(
            effective_window_since(
                "2025-12-12", {"last_success_at": "2026-12-14T01:47:34Z"}
            ),
            "2026-12-12T09:47:34+08:00",
        )
        self.assertEqual(
            effective_window_since(
                "2025-12-12", {"last_success_at": "2026-12-14T09:47:34-05:00"}
            ),
            "2026-12-12T22:47:34+08:00",
        )

    def test_invalid_last_success_falls_back_to_floor(self):
        for value in ("", "not-a-date", None):
            with self.subTest(value=value):
                self.assertEqual(
                    effective_window_since(
                        "2025-12-12", {"last_success_at": value}
                    ),
                    "2025-12-12T00:00:00+08:00",
                )

    def test_state_path_is_read_when_state_not_passed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "last-crawl.json"
            path.write_text(
                json.dumps({"last_success_at": "2026-12-14T09:47:34+08:00"}),
                encoding="utf-8",
            )
            self.assertEqual(
                effective_window_since("2025-12-12", path=path),
                "2026-12-12T09:47:34+08:00",
            )

    def test_invalid_config_floor_raises(self):
        with self.assertRaises(ValueError):
            effective_window_since("", {})


class InWindowTests(unittest.TestCase):
    def test_compares_actual_time_not_just_date(self):
        since = "2026-12-12T12:00:00+08:00"
        self.assertFalse(in_window("2026-12-12T03:59:00Z", since))
        self.assertTrue(in_window("2026-12-12T04:00:00Z", since))

    def test_cross_timezone_boundary(self):
        since = "2026-12-12T00:00:00+08:00"
        self.assertTrue(in_window("2026-12-11T16:30:00Z", since))
        self.assertFalse(in_window("2026-12-11T15:30:00Z", since))

    def test_date_only_config_floor(self):
        self.assertTrue(in_window("2025-12-12T00:00:00+08:00", "2025-12-12"))
        self.assertFalse(in_window("2025-12-11T23:59:59+08:00", "2025-12-12"))

    def test_missing_inputs_are_out_of_window(self):
        self.assertFalse(in_window(None, "2025-12-12"))
        self.assertFalse(in_window("", "2025-12-12"))
        self.assertFalse(in_window("2025-12-12", ""))


if __name__ == "__main__":
    unittest.main()
