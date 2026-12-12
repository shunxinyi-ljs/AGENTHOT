"""Tests for the protected-favorites issue sync."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from crawler.classify import TopicSet, _tag_call
from crawler.favorites import apply_favorites, parse_issue_body, render_comment, sync
from crawler import tags_admin

TAGS = {
    "protected_tags": ["我的收藏"],
    "topics": [
        {"id": "a", "name": "data-agent", "description": "取数"},
        {"id": "b", "name": "infra", "description": "基础设施"},
    ],
}


def articles():
    return [
        {"id": "aaaa1111", "title": "A", "url": "https://example.com/a", "tags": ["infra"]},
        {"id": "bbbb2222", "title": "B", "url": "https://example.com/b", "tags": []},
        {"id": "cccc3333", "title": "C", "url": "https://example.com/c", "tags": []},
    ]


class ParseTests(unittest.TestCase):
    def test_add_and_remove(self):
        body = "<!-- favorites-sync -->\nadd: aaaa1111,bbbb2222\nremove: cccc3333"
        parsed = parse_issue_body(body)
        self.assertTrue(parsed["marker"])
        self.assertEqual(parsed["add"], ["aaaa1111", "bbbb2222"])
        self.assertEqual(parsed["remove"], ["cccc3333"])

    def test_empty_and_no_marker(self):
        self.assertFalse(parse_issue_body("")["marker"])
        self.assertFalse(parse_issue_body("add: aaaa1111")["marker"])
        parsed = parse_issue_body("<!-- favorites-sync -->")
        self.assertEqual(parsed["add"], [])
        self.assertEqual(parsed["remove"], [])

    def test_dedupes_and_rejects_invalid(self):
        body = "<!-- favorites-sync -->\nadd: aaaa1111 aaaa1111, bad id!\nremove：cccc3333，cccc3333"
        parsed = parse_issue_body(body)
        self.assertEqual(parsed["add"], ["aaaa1111"])
        self.assertEqual(parsed["remove"], ["cccc3333"])
        self.assertTrue(parsed["invalid"])

    def test_extra_text_ignored(self):
        body = "<!-- favorites-sync -->\n\nadd: aaaa1111\n\nThanks!"
        self.assertEqual(parse_issue_body(body)["add"], ["aaaa1111"])


class ApplyTests(unittest.TestCase):
    def test_add_remove_and_unknown(self):
        rows = articles()
        report = apply_favorites(rows, ["aaaa1111", "ffff9999"], ["cccc3333"])
        self.assertEqual(report["added"], ["aaaa1111"])
        self.assertEqual(report["unknown"], ["ffff9999"])
        self.assertEqual(report["removed"], [])
        self.assertEqual(report["total_favorites"], 1)
        self.assertTrue(rows[0]["favorite"])
        self.assertNotIn("我的收藏", rows[0]["tags"])

    def test_idempotent(self):
        rows = articles()
        apply_favorites(rows, ["aaaa1111"], [])
        again = apply_favorites(rows, ["aaaa1111"], [])
        self.assertFalse(again["changed"])
        self.assertEqual(again["noop"], ["aaaa1111"])

    def test_remove_then_readd(self):
        rows = articles()
        apply_favorites(rows, ["aaaa1111"], [])
        apply_favorites(rows, [], ["aaaa1111"])
        self.assertFalse(rows[0]["favorite"])
        report = apply_favorites(rows, ["aaaa1111"], [])
        self.assertEqual(report["added"], ["aaaa1111"])

    def test_conflict_ignored(self):
        rows = articles()
        report = apply_favorites(rows, ["aaaa1111"], ["aaaa1111"])
        self.assertEqual(report["conflicts"], ["aaaa1111"])
        self.assertFalse(report["changed"])

    def test_remove_missing_is_noop(self):
        report = apply_favorites(articles(), [], ["bbbb2222"])
        self.assertFalse(report["changed"])
        self.assertEqual(report["noop"], ["bbbb2222"])


class SyncFileTests(unittest.TestCase):
    def test_sync_writes_then_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "articles.json"
            path.write_text(json.dumps(articles(), ensure_ascii=False), encoding="utf-8")
            body = "<!-- favorites-sync -->\nadd: aaaa1111\nremove: cccc3333"

            first = sync(body, data_path=path)
            self.assertTrue(first["changed"])
            stored = json.loads(path.read_text(encoding="utf-8"))
            self.assertTrue(stored[0]["favorite"])

            second = sync(body, data_path=path)
            self.assertFalse(second["changed"])
            self.assertEqual(render_comment(second).count("没有产生数据变更"), 1)

    def test_dry_run_does_not_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "articles.json"
            original = json.dumps(articles(), ensure_ascii=False)
            path.write_text(original, encoding="utf-8")
            report = sync("<!-- favorites-sync -->\nadd: aaaa1111", data_path=path, dry_run=True)
            self.assertTrue(report["changed"])
            self.assertEqual(path.read_text(encoding="utf-8"), original)

    def test_marker_required(self):
        report = sync("add: aaaa1111")
        self.assertEqual(report["status"], "skipped")
        self.assertFalse(report["changed"])


class ProtectedTagTests(unittest.TestCase):
    def test_protected_not_selectable_or_prompted(self):
        topics = TopicSet(TAGS)
        self.assertTrue(topics.is_protected("我的收藏"))
        self.assertFalse(topics.selectable("我的收藏"))
        self.assertNotIn("我的收藏", topics.prompt_block())

    def test_tag_call_drops_protected(self):
        topics = TopicSet(TAGS)
        batch = [{"id": "aaaa1111", "title": "A", "intro": "x" * 100}]
        model_out = {"results": [{"id": "aaaa1111", "tags": ["我的收藏", "infra", "infra"]}]}
        with mock.patch("crawler.classify.chat_json", return_value=model_out):
            with self.assertLogs("agentbot.classify", level="WARNING") as logs:
                result = _tag_call({}, topics, batch)
        self.assertEqual(result["aaaa1111"], ["infra"])
        self.assertTrue(any("我的收藏" in line for line in logs.output))

    def test_add_topic_rejects_protected_name(self):
        topics = TopicSet(TAGS)
        pool = [{"id": "aaaa1111", "title": "A", "intro": "y" * 200, "is_agent": True, "tags": []}]
        with mock.patch.object(tags_admin, "llm_config", return_value={"model": "m"}):
            with mock.patch.object(
                tags_admin,
                "chat_json",
                return_value={"cluster": {"name": "我的收藏", "description": "x", "evidence": ["aaaa1111"]}},
            ):
                self.assertIsNone(tags_admin.maybe_add_topic(topics, pool))


if __name__ == "__main__":
    unittest.main()
