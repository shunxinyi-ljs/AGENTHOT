"""Tests for Worker-driven quick favorites/deletion sync."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from crawler.quick_sync import parse_ids, sync


def articles():
    return [
        {"id": "aaaa1111aaaa1111", "title": "A", "url": "https://example.com/a", "tags": ["infra"]},
        {"id": "bbbb2222bbbb2222", "title": "B", "url": "https://example.com/b", "tags": []},
        {"id": "cccc3333cccc3333", "title": "C", "url": "https://example.com/c", "tags": []},
    ]


class ParseIdsTests(unittest.TestCase):
    def test_splits_dedupes_and_rejects_invalid(self):
        ids, invalid = parse_ids(
            "aaaa1111aaaa1111, bbbb2222bbbb2222，aaaa1111aaaa1111 bad id!"
        )
        self.assertEqual(ids, ["aaaa1111aaaa1111", "bbbb2222bbbb2222"])
        self.assertTrue(invalid)

    def test_list_input(self):
        ids, invalid = parse_ids(["aaaa1111aaaa1111", "aaaa1111aaaa1111", "bad!"])
        self.assertEqual(ids, ["aaaa1111aaaa1111"])
        self.assertEqual(invalid, ["bad!"])


class QuickFavoriteTests(unittest.TestCase):
    def test_add_then_idempotent_and_unknown_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "articles.json"
            path.write_text(json.dumps(articles(), ensure_ascii=False), encoding="utf-8")

            first = sync(
                "favorite_add",
                "aaaa1111aaaa1111,ffff9999ffff9999",
                data_path=path,
            )
            self.assertEqual(first["status"], "ok")
            self.assertTrue(first["changed"])
            self.assertEqual(first["added"], ["aaaa1111aaaa1111"])
            self.assertEqual(first["unknown"], ["ffff9999ffff9999"])
            stored = json.loads(path.read_text(encoding="utf-8"))
            self.assertTrue(stored[0]["favorite"])

            second = sync("favorite_add", "aaaa1111aaaa1111", data_path=path)
            self.assertFalse(second["changed"])
            self.assertEqual(second["noop"], ["aaaa1111aaaa1111"])

    def test_remove_favorite(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "articles.json"
            rows = articles()
            rows[0]["favorite"] = True
            path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")

            report = sync("favorite_remove", "aaaa1111aaaa1111", data_path=path)
            self.assertTrue(report["changed"])
            self.assertEqual(report["removed"], ["aaaa1111aaaa1111"])
            stored = json.loads(path.read_text(encoding="utf-8"))
            self.assertFalse(stored[0]["favorite"])

    def test_unsupported_action_is_error(self):
        report = sync("bogus", "aaaa1111aaaa1111")
        self.assertEqual(report["status"], "error")
        self.assertIn("unsupported action", report["error"])


class QuickDeleteTests(unittest.TestCase):
    def test_delete_writes_tombstone_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_path = Path(tmp) / "articles.json"
            deleted_path = Path(tmp) / "deleted.json"
            data_path.write_text(json.dumps(articles(), ensure_ascii=False), encoding="utf-8")
            deleted_path.write_text("[]\n", encoding="utf-8")

            first = sync(
                "delete",
                "aaaa1111aaaa1111,ffff9999ffff9999",
                data_path=data_path,
                deleted_path=deleted_path,
            )
            self.assertTrue(first["changed"])
            self.assertEqual(first["deleted"], ["aaaa1111aaaa1111"])
            self.assertEqual(first["unknown"], ["ffff9999ffff9999"])
            stored = json.loads(data_path.read_text(encoding="utf-8"))
            self.assertNotIn("aaaa1111aaaa1111", [row["id"] for row in stored])
            tombstones = json.loads(deleted_path.read_text(encoding="utf-8"))
            self.assertEqual([row["id"] for row in tombstones], ["aaaa1111aaaa1111"])

            second = sync(
                "delete",
                "aaaa1111aaaa1111",
                data_path=data_path,
                deleted_path=deleted_path,
            )
            self.assertFalse(second["changed"])
            self.assertEqual(second["already_deleted"], ["aaaa1111aaaa1111"])

    def test_dry_run_does_not_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_path = Path(tmp) / "articles.json"
            deleted_path = Path(tmp) / "deleted.json"
            original = json.dumps(articles(), ensure_ascii=False)
            data_path.write_text(original, encoding="utf-8")
            report = sync(
                "delete",
                "aaaa1111aaaa1111",
                data_path=data_path,
                deleted_path=deleted_path,
                dry_run=True,
            )
            self.assertTrue(report["changed"])
            self.assertEqual(data_path.read_text(encoding="utf-8"), original)
            self.assertFalse(deleted_path.exists())


if __name__ == "__main__":
    unittest.main()
