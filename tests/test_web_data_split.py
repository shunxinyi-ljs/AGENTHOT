import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "web" / "scripts" / "build-articles.mjs"
META_SCRIPT = ROOT / "web" / "scripts" / "build-site-meta.mjs"
SOURCE = ROOT / "data" / "articles.json"

INDEX_FIELDS = {
    "id",
    "company",
    "source",
    "title",
    "url",
    "published_at",
    "summary",
    "tags",
    "collected_at",
    "tag_status",
    "favorite",
    "is_agent",
    "confidence",
}
DETAIL_FIELDS = {"id", "intro", "outline"}
NOT_USED_BY_WEB = {
    "agent_confidence",
    "agent_reason",
    "relevance_confidence",
    "robots_exception",
    "manual_status",
    "account",
}


class WebDataSplitTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("node"):
            raise unittest.SkipTest("node is not installed")
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name)
        subprocess.run(
            ["node", str(SCRIPT), "--out", str(cls.out)],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
        subprocess.run(
            ["node", str(META_SCRIPT), "--out", str(cls.out)],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
        cls.articles = json.loads(SOURCE.read_text(encoding="utf-8"))
        cls.index = json.loads((cls.out / "articles-index.json").read_text(encoding="utf-8"))
        cls.details = json.loads((cls.out / "articles-details.json").read_text(encoding="utf-8"))
        cls.meta = json.loads((cls.out / "site-meta.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_counts_and_ids_preserved(self):
        self.assertEqual(len(self.index), len(self.articles))
        self.assertEqual(len(self.details), len(self.articles))
        self.assertEqual([row["id"] for row in self.index], [row["id"] for row in self.articles])
        self.assertEqual([row["id"] for row in self.details], [row["id"] for row in self.articles])

    def test_index_fields_match_source(self):
        for card, source in zip(self.index, self.articles):
            self.assertLessEqual(set(card), INDEX_FIELDS)
            for key, value in card.items():
                if key in ("favorite", "is_agent"):
                    continue
                self.assertEqual(value, source[key], f"{source['id']} field {key}")

    def test_favorite_and_agent_flags_preserved(self):
        for card, source in zip(self.index, self.articles):
            self.assertEqual(card.get("favorite"), True if source.get("favorite") is True else None)
            self.assertEqual(card.get("is_agent"), False if source.get("is_agent") is False else None)

    def test_details_match_source(self):
        for detail, source in zip(self.details, self.articles):
            self.assertLessEqual(set(detail), DETAIL_FIELDS)
            self.assertEqual(detail.get("intro"), source.get("intro") or None)
            expected_outline = source.get("outline") if source.get("outline") else None
            self.assertEqual(detail.get("outline"), expected_outline)

    def test_every_source_field_is_kept_or_documented_unused(self):
        for source in self.articles:
            for key in source:
                self.assertIn(
                    key,
                    INDEX_FIELDS | DETAIL_FIELDS | NOT_USED_BY_WEB,
                    f"field {key} is dropped without a documented reason",
                )

    def test_site_meta_matches_sources(self):
        tags = json.loads((ROOT / "config" / "tags.json").read_text(encoding="utf-8"))
        sources = json.loads((ROOT / "config" / "sources.json").read_text(encoding="utf-8"))
        report = json.loads((ROOT / "data" / "crawl-report.json").read_text(encoding="utf-8"))
        history = json.loads((ROOT / "data" / "tags-history.json").read_text(encoding="utf-8"))
        self.assertEqual(self.meta["topics"], tags["topics"])
        self.assertEqual(self.meta["companies"], sources["companies"])
        self.assertEqual(self.meta["report"], report)
        self.assertEqual(self.meta["tagHistory"], history)


if __name__ == "__main__":
    unittest.main()
