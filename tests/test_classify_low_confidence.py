import json
import unittest
from unittest.mock import patch

from crawler.classify import LOW, classify_articles, load_topics

TOPICS = load_topics()
LLM = {"base_url": "https://example.test/v1", "api_key": "test", "model": "test-model"}


def make_article(**overrides):
    article = {
        "id": "art-1",
        "title": "Agent 评测体系实践",
        "url": "https://tech.example.com/agent-eval",
        "company": "示例公司",
        "source": "示例技术号",
        "intro": "",
        "summary": "",
        "outline": [],
    }
    article.update(overrides)
    return article


def items_from(user):
    start = user.index("文章列表：\n") + len("文章列表：\n")
    end = user.index("\n\n输出格式")
    return json.loads(user[start:end])


class FakeLLM:
    """Fake two-stage model that answers relevance and tags separately."""

    def __init__(self, is_agent=True, tags=("infra",)):
        self.is_agent = is_agent
        self.tags = list(tags)
        self.relevance_items = []
        self.tag_items = []
        self.tag_system = ""

    def __call__(self, cfg, system, user, timeout=90):
        items = items_from(user)
        if "主题标注器" not in system:
            self.relevance_items = items
            return {
                "results": [
                    {"id": item["id"], "is_agent": self.is_agent, "confidence": 0.4, "reason": "仅标题"}
                    for item in items
                ]
            }
        self.tag_items = items
        self.tag_system = system
        return {"results": [{"id": item["id"], "tags": self.tags} for item in items]}


class LowConfidenceClassificationTest(unittest.TestCase):
    def run_classify(self, articles, fake):
        with patch("crawler.classify.llm_config", return_value=LLM), patch(
            "crawler.classify.chat_json", side_effect=fake
        ):
            stats = classify_articles(articles, TOPICS)
        return stats

    def test_title_only_is_sent_to_model_with_low_confidence(self):
        article = make_article()
        fake = FakeLLM()
        stats = self.run_classify([article], fake)

        self.assertEqual(len(fake.relevance_items), 1)
        item = fake.relevance_items[0]
        self.assertEqual(item["context"], "title_only")
        self.assertEqual(item["company"], "示例公司")
        self.assertEqual(item["source"], "示例技术号")
        self.assertEqual(item["site"], "tech.example.com")

        self.assertEqual(article["tag_status"], "done")
        self.assertEqual(article["tags"], ["infra"])
        self.assertEqual(article["confidence"], LOW)
        self.assertEqual(article["relevance_confidence"], LOW)
        self.assertEqual(stats["low_context_relevance"], 1)
        self.assertEqual(stats["low_context_tags"], 1)
        self.assertEqual(stats["low_confidence_tags"], 1)

    def test_title_and_source_without_intro_is_low_confidence(self):
        article = make_article(intro="", summary="", outline=[])
        fake = FakeLLM(tags=["产品与落地"])
        stats = self.run_classify([article], fake)

        self.assertEqual(fake.tag_items[0]["context"], "title_only")
        self.assertEqual(article["tags"], ["产品与落地"])
        self.assertEqual(article["confidence"], LOW)
        self.assertEqual(stats["low_confidence_tags"], 1)

    def test_low_confidence_empty_tags_is_done_not_pending(self):
        article = make_article()
        fake = FakeLLM(tags=[])
        stats = self.run_classify([article], fake)

        self.assertEqual(article["tag_status"], "done")
        self.assertEqual(article["tags"], [])
        self.assertEqual(article["confidence"], LOW)
        self.assertEqual(stats["low_confidence_empty"], 1)
        self.assertEqual(stats["pending_tag"], 0)

    def test_tag_prompt_tells_model_to_return_empty_when_unsure(self):
        fake = FakeLLM()
        self.run_classify([make_article()], fake)
        self.assertIn("拿不准就返回空 tags", fake.tag_system)
        self.assertIn("title_only", fake.tag_system)

    def test_low_confidence_non_agent_is_hidden_and_recorded(self):
        article = make_article()
        fake = FakeLLM(is_agent=False)
        stats = self.run_classify([article], fake)

        self.assertIs(article["is_agent"], False)
        self.assertEqual(article["tag_status"], "done")
        self.assertEqual(article["tags"], [])
        self.assertEqual(article["relevance_confidence"], LOW)
        self.assertNotIn("confidence", article)
        self.assertEqual(stats["relevance_confidence_low"], 1)
        self.assertEqual(stats["low_context_tags"], 0)

    def test_normal_context_stays_normal(self):
        article = make_article(intro="这是一段足够长的首段内容，" * 8)
        fake = FakeLLM(tags=["infra"])
        stats = self.run_classify([article], fake)

        self.assertNotIn("context", fake.relevance_items[0])
        self.assertEqual(article["tag_status"], "done")
        self.assertEqual(article["tags"], ["infra"])
        self.assertNotIn("confidence", article)
        self.assertNotIn("relevance_confidence", article)
        self.assertEqual(stats["low_context_tags"], 0)
        self.assertEqual(stats["low_confidence_tags"], 0)

    def test_normal_context_empty_tags_stays_pending(self):
        article = make_article(intro="这是一段足够长的首段内容，" * 8)
        fake = FakeLLM(tags=[])
        stats = self.run_classify([article], fake)

        self.assertEqual(article["tag_status"], "pending_tag")
        self.assertNotIn("confidence", article)
        self.assertEqual(stats["tag_articles_failed"], 1)

    def test_low_context_missing_id_is_not_left_pending(self):
        article = make_article()

        def fake(cfg, system, user, timeout=90):
            if "主题标注器" not in system:
                return {"results": [{"id": article["id"], "is_agent": True, "confidence": 0.3, "reason": "仅标题"}]}
            return {"results": []}

        stats = self.run_classify([article], fake)

        self.assertEqual(article["tag_status"], "done")
        self.assertEqual(article["tags"], [])
        self.assertEqual(article["confidence"], LOW)
        self.assertEqual(stats["low_confidence_empty"], 1)


if __name__ == "__main__":
    unittest.main()
