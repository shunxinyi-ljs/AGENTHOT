"""Offline golden tests for the unified site/detail extraction paths.

Fixtures are synthesized from production article rows; expected fields are read
from ``data/articles.json`` so the tests pin real crawled output without any
network access.
"""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

from crawler import sites
from crawler.classify import load_topics
from crawler.sources import enrich_candidate
from crawler.url_ingest import ingest_url
from crawler.util import load_json

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures"
ARTICLES = {row["id"]: row for row in load_json(ROOT / "data" / "articles.json", default=[])}
SOURCES = {
    source["name"]: source
    for source in load_json(ROOT / "config" / "sources.json", default={}).get("sources", [])
}


def expected_row(article_id: str) -> dict:
    if article_id in ARTICLES:
        return ARTICLES[article_id]
    archived = load_json(FIXTURES / f"{article_id}.json", default={})
    if archived:
        return archived
    raise KeyError(article_id)

PROFILE_CASES = (
    ("3f1a07cbc9c8206f", "meituan_detail.html", "meituan"),
    ("edc03780ca99fe48", "dewu_detail.html", "dewu"),
    ("7e64eac1ffa15e78", "aliyun_detail.html", "aliyun_feed"),
    ("05e5361701de3114", "tencent_detail.html", "tencent_community"),
    ("57e77f2880aa61df", "infoq_detail.html", "infoq"),
    ("7b260297ee5e1213", "hunyuan_detail.html", "hunyuan"),
)


class FakeClient:
    user_agent = "AGENTHOT-test"

    def __init__(self, html: str):
        self.html = html
        self.calls: list[str] = []

    def get_text(self, url: str, **_: object) -> str:
        self.calls.append(url)
        return self.html


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


class SiteExtractionTest(unittest.TestCase):
    def test_profile_extraction_matches_production(self) -> None:
        for article_id, fixture_name, adapter in PROFILE_CASES:
            with self.subTest(article=article_id):
                row = expected_row(article_id)
                profile = sites.match(row["url"])
                self.assertIsNotNone(profile)
                self.assertEqual(profile.adapter, adapter)
                detail = sites.extract_article_html(fixture(fixture_name), profile)
                self.assertEqual(detail["title"], row["title"])
                self.assertEqual(detail["outline"], row["outline"])
                self.assertEqual(detail["summary"], row["summary"])
                if row["source"] != "腾讯混元研究博客":
                    self.assertEqual(detail["published_at"], row["published_at"])
                    self.assertEqual(detail["intro"], row["intro"])

    def test_url_ingest_and_detail_enrichment_agree(self) -> None:
        topics = load_topics()
        for article_id, fixture_name, adapter in PROFILE_CASES:
            if adapter == "hunyuan":
                continue  # Playwright-only site; covered by the direct extraction test
            with self.subTest(article=article_id):
                row = expected_row(article_id)
                source = SOURCES[row["source"]]
                html = fixture(fixture_name)

                with mock.patch("crawler.classify.llm_config", return_value=None):
                    ingested = ingest_url(row["url"], FakeClient(html), topics, mode="off")

                candidate = {
                    "title": row["title"],
                    "url": row["url"],
                    "published_at": row["published_at"],
                    "summary": row["summary"],
                    "outline": [],
                }
                enrich_candidate(candidate, source, FakeClient(html))

                self.assertEqual(ingested["title"], row["title"])
                self.assertEqual(ingested["summary"], row["summary"])
                self.assertEqual(ingested["published_at"], row["published_at"])
                self.assertEqual(ingested["outline"], row["outline"])
                self.assertEqual(ingested["title"], candidate["title"])
                self.assertEqual(ingested["outline"], candidate["outline"])
                self.assertEqual(candidate["summary"], row["summary"])
                self.assertEqual(candidate["intro"], row["intro"])
                self.assertNotIn("_detail_error", candidate)

    def test_single_article_ingest_without_site_rule(self) -> None:
        topics = load_topics()
        html = fixture("generic_article.html")
        with mock.patch("crawler.classify.llm_config", return_value=None):
            candidate = ingest_url(
                "https://example.com/blog/agent-observability",
                FakeClient(html),
                topics,
                mode="off",
            )
        self.assertEqual(candidate["title"], "Agent 可观测性实践")
        self.assertEqual(candidate["company"], "其他")
        self.assertEqual(candidate["source"], "手动提交")
        self.assertEqual(candidate["published_at"], "2026-12-01T09:30:00+08:00")
        self.assertEqual(
            candidate["summary"],
            "介绍 Agent 链路的日志、指标与追踪建设，覆盖工具调用、上下文与成本的三层观测。",
        )
        self.assertEqual(
            candidate["outline"],
            ["为什么 Agent 需要新的观测方式", "工具调用链路追踪", "上下文与成本指标"],
        )

    def test_wechat_single_article(self) -> None:
        row = ARTICLES["05b481cb162825a3"]
        topics = load_topics()
        with mock.patch("crawler.classify.llm_config", return_value=None):
            candidate = ingest_url(row["url"], FakeClient(fixture("wechat_article.html")), topics, mode="off")
        self.assertEqual(candidate["title"], row["title"])
        self.assertEqual(candidate["company"], row["company"])
        self.assertEqual(candidate["account"], row["account"])
        self.assertEqual(candidate["source"], "manual")
        self.assertEqual(candidate["published_at"], row["published_at"])
        self.assertEqual(candidate["summary"], row["summary"])
        self.assertEqual(candidate["intro"], row["intro"])
        self.assertEqual(candidate["manual_status"], "parsed")
        self.assertTrue(candidate["robots_exception"])

    def test_site_profiles_cover_configured_adapters(self) -> None:
        adapters = {profile.adapter for profile in sites.profiles()}
        self.assertEqual(adapters, sites.SITE_ADAPTERS)
        self.assertIsNotNone(sites.match("https://www.infoq.cn/article/example"))
        self.assertIsNotNone(sites.match("https://tech.meituan.com/2026/01/01/example.html"))
        self.assertIsNone(sites.match("https://example.com/blog/agent"))


if __name__ == "__main__":
    unittest.main()
