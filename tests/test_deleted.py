"""Tests for the permanent-delete issue sync and tombstone filtering."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from crawler.deleted import (
    MAX_IDS,
    apply_deletions,
    filter_deleted,
    is_deleted,
    load_tombstones,
    parse_issue_body,
    render_comment,
    sync,
)
from crawler.store import merge_articles


def articles():
    return [
        {"id": "aaaa1111", "title": "A", "url": "https://example.com/a?utm_source=x", "tags": ["infra"]},
        {"id": "bbbb2222", "title": "B", "url": "https://example.com/b", "tags": []},
        {"id": "cccc3333", "title": "C", "url": "https://example.com/c/", "tags": ["data-agent"]},
    ]


class ParseTests(unittest.TestCase):
    def test_delete_line(self):
        parsed = parse_issue_body("<!-- deleted-sync -->\ndelete: aaaa1111,bbbb2222")
        self.assertTrue(parsed["marker"])
        self.assertEqual(parsed["delete"], ["aaaa1111", "bbbb2222"])

    def test_empty_and_no_marker(self):
        self.assertFalse(parse_issue_body("")["marker"])
        self.assertFalse(parse_issue_body("delete: aaaa1111")["marker"])
        parsed = parse_issue_body("<!-- deleted-sync -->")
        self.assertEqual(parsed["delete"], [])
        self.assertTrue(parsed["marker"])

    def test_dedupes_and_rejects_invalid(self):
        body = "<!-- deleted-sync -->\ndelete: aaaa1111 aaaa1111, bad id!\n删除：cccc3333，cccc3333"
        parsed = parse_issue_body(body)
        self.assertEqual(parsed["delete"], ["aaaa1111", "cccc3333"])
        self.assertTrue(parsed["invalid"])

    def test_extra_text_ignored(self):
        body = "<!-- deleted-sync -->\n\ndelete: aaaa1111\n\nThanks!"
        self.assertEqual(parse_issue_body(body)["delete"], ["aaaa1111"])

    def test_caps_at_max_ids(self):
        ids = [f"id{index:04d}" for index in range(MAX_IDS + 5)]
        parsed = parse_issue_body(f"<!-- deleted-sync -->\ndelete: {','.join(ids)}")
        self.assertEqual(len(parsed["delete"]), MAX_IDS)
        self.assertEqual(parsed["delete"][0], ids[0])


class ApplyTests(unittest.TestCase):
    def test_removes_row_and_writes_tombstone(self):
        rows = articles()
        tombstones: list[dict] = []
        report = apply_deletions(rows, ["aaaa1111"], tombstones, deleted_at="2026-01-01T00:00:00+08:00")
        self.assertTrue(report["changed"])
        self.assertEqual(report["deleted"], ["aaaa1111"])
        self.assertEqual(report["removed"], ["aaaa1111"])
        self.assertNotIn("aaaa1111", [row["id"] for row in rows])
        self.assertEqual(
            tombstones,
            [
                {
                    "id": "aaaa1111",
                    "url": "https://example.com/a",
                    "title": "A",
                    "deleted_at": "2026-01-01T00:00:00+08:00",
                }
            ],
        )
        self.assertEqual(rows[0]["tags"], [])

    def test_removes_same_normalized_url_duplicates(self):
        rows = articles() + [
            {"id": "dddd4444", "title": "A dup", "url": "https://example.com/a", "tags": []}
        ]
        tombstones: list[dict] = []
        report = apply_deletions(rows, ["aaaa1111"], tombstones)
        self.assertEqual(report["removed_count"], 2)
        self.assertEqual({row["id"] for row in rows}, {"bbbb2222", "cccc3333"})
        self.assertEqual({row["id"] for row in tombstones}, {"aaaa1111", "dddd4444"})
        self.assertTrue(all(row["url"] == "https://example.com/a" for row in tombstones))

    def test_unknown_id_ignored_without_tombstone(self):
        rows = articles()
        tombstones: list[dict] = []
        report = apply_deletions(rows, ["ffff9999"], tombstones)
        self.assertFalse(report["changed"])
        self.assertEqual(report["unknown"], ["ffff9999"])
        self.assertEqual(tombstones, [])
        self.assertEqual(len(rows), 3)

    def test_idempotent(self):
        rows = articles()
        tombstones: list[dict] = []
        apply_deletions(rows, ["aaaa1111"], tombstones)
        again = apply_deletions(rows, ["aaaa1111"], tombstones)
        self.assertFalse(again["changed"])
        self.assertEqual(again["already_deleted"], ["aaaa1111"])
        self.assertEqual(len(tombstones), 1)
        self.assertEqual(len(rows), 2)

    def test_deleting_one_row_keeps_other_tags(self):
        rows = articles()
        apply_deletions(rows, ["bbbb2222"], [])
        self.assertEqual(rows[0]["tags"], ["infra"])
        self.assertEqual(rows[1]["tags"], ["data-agent"])


class FilterTests(unittest.TestCase):
    def make_tombstones(self, path: Path, data):
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return load_tombstones(path)

    def test_id_and_normalized_url_hits(self):
        with tempfile.TemporaryDirectory() as tmp:
            tombstones = self.make_tombstones(
                Path(tmp) / "deleted.json",
                [
                    {"id": "aaaa1111", "url": "https://other.example/x"},
                    {"id": "zzzz9999", "url": "https://example.com/c?utm_medium=y"},
                ],
            )
        kept, removed = filter_deleted(articles(), tombstones)
        self.assertEqual({row["id"] for row in kept}, {"bbbb2222"})
        self.assertEqual({row["id"] for row in removed}, {"aaaa1111", "cccc3333"})

    def test_no_false_positive(self):
        tombstones = [{"id": "zzzz9999", "url": "https://example.com/ab", "title": "", "deleted_at": ""}]
        kept, removed = filter_deleted(articles(), tombstones)
        self.assertEqual(len(kept), 3)
        self.assertEqual(removed, [])

    def test_is_deleted_matches_id_or_url(self):
        tombstones = [{"id": "aaaa1111", "url": "", "title": "", "deleted_at": ""}]
        self.assertTrue(is_deleted({"id": "aaaa1111", "url": "https://example.com/a"}, tombstones))
        by_url = [{"id": "zzzz9999", "url": "https://example.com/a/", "title": "", "deleted_at": ""}]
        self.assertTrue(is_deleted({"id": "bbbb2222", "url": "https://example.com/a"}, by_url))
        self.assertFalse(is_deleted({"id": "bbbb2222", "url": "https://example.com/b"}, by_url))

    def test_crawled_candidate_cannot_revive_deleted_article(self):
        tombstones = [
            {"id": "aaaa1111", "url": "https://example.com/a", "title": "A", "deleted_at": "x"}
        ]
        candidates = [
            {
                "id": "9999aaaa",
                "company": "X",
                "title": "A newly crawled",
                "url": "https://example.com/a?utm_campaign=fresh",
                "published_at": "2026-01-01T08:00:00+08:00",
                "tags": [],
                "tag_status": "done",
            },
            {
                "id": "eeee5555",
                "company": "X",
                "title": "Fresh",
                "url": "https://example.com/fresh",
                "published_at": "2026-01-01T08:00:00+08:00",
                "tags": [],
                "tag_status": "done",
            },
        ]
        kept, blocked = filter_deleted(candidates, tombstones)
        self.assertEqual([row["id"] for row in blocked], ["9999aaaa"])
        merged, _ = merge_articles(filter_deleted(articles(), tombstones)[0], kept)
        self.assertNotIn("https://example.com/a", [row["url"] for row in merged])
        self.assertIn("https://example.com/fresh", [row["url"] for row in merged])


class SyncFileTests(unittest.TestCase):
    def test_sync_writes_articles_and_tombstones_then_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_path = Path(tmp) / "articles.json"
            deleted_path = Path(tmp) / "deleted.json"
            data_path.write_text(json.dumps(articles(), ensure_ascii=False), encoding="utf-8")
            deleted_path.write_text("[]\n", encoding="utf-8")
            body = "<!-- deleted-sync -->\ndelete: aaaa1111"

            first = sync(body, data_path=data_path, deleted_path=deleted_path)
            self.assertTrue(first["changed"])
            stored = json.loads(data_path.read_text(encoding="utf-8"))
            self.assertNotIn("aaaa1111", [row["id"] for row in stored])
            tombstones = json.loads(deleted_path.read_text(encoding="utf-8"))
            self.assertEqual(tombstones[0]["id"], "aaaa1111")
            self.assertEqual(tombstones[0]["url"], "https://example.com/a")
            self.assertEqual(set(tombstones[0]), {"id", "url", "title", "deleted_at"})

            second = sync(body, data_path=data_path, deleted_path=deleted_path)
            self.assertFalse(second["changed"])
            self.assertEqual(second["already_deleted"], ["aaaa1111"])
            self.assertEqual(render_comment(second).count("没有产生数据变更"), 1)

    def test_unknown_id_comment_explains_ignore(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_path = Path(tmp) / "articles.json"
            deleted_path = Path(tmp) / "deleted.json"
            data_path.write_text(json.dumps(articles(), ensure_ascii=False), encoding="utf-8")
            report = sync(
                "<!-- deleted-sync -->\ndelete: ffff9999",
                data_path=data_path,
                deleted_path=deleted_path,
            )
        comment = render_comment(report)
        self.assertIn("未知文章 id", comment)
        self.assertIn("ffff9999", comment)
        self.assertIn("没有产生数据变更", comment)

    def test_dry_run_does_not_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_path = Path(tmp) / "articles.json"
            deleted_path = Path(tmp) / "deleted.json"
            original = json.dumps(articles(), ensure_ascii=False)
            data_path.write_text(original, encoding="utf-8")
            report = sync(
                "<!-- deleted-sync -->\ndelete: aaaa1111",
                data_path=data_path,
                deleted_path=deleted_path,
                dry_run=True,
            )
            self.assertTrue(report["changed"])
            self.assertEqual(data_path.read_text(encoding="utf-8"), original)
            self.assertFalse(deleted_path.exists())

    def test_marker_required(self):
        report = sync("delete: aaaa1111")
        self.assertEqual(report["status"], "skipped")
        self.assertFalse(report["changed"])


if __name__ == "__main__":
    unittest.main()
