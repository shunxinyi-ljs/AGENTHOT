import unittest

from crawler.store import merge_articles


def row(**overrides):
    base = {
        "id": "art-1",
        "url": "https://tech.example.com/agent-eval",
        "title": "Agent 评测体系实践",
        "company": "示例公司",
        "source": "示例技术号",
        "tags": ["infra"],
        "tag_status": "done",
        "is_agent": True,
    }
    base.update(overrides)
    return base


class ConfidenceMergeTest(unittest.TestCase):
    def test_old_done_without_confidence_stays_normal(self):
        merged, stats = merge_articles([row()], [row()])
        self.assertEqual(stats["unchanged"], 1)
        self.assertNotIn("confidence", merged[0])

    def test_low_confidence_is_written(self):
        merged, _ = merge_articles([row()], [row(confidence="low")])
        self.assertEqual(merged[0]["confidence"], "low")

    def test_reclassified_normal_clears_low_confidence(self):
        merged, _ = merge_articles([row(confidence="low", relevance_confidence="low")], [row()])
        self.assertNotIn("confidence", merged[0])
        self.assertNotIn("relevance_confidence", merged[0])

    def test_non_agent_low_relevance_is_recorded(self):
        merged, _ = merge_articles(
            [row(is_agent=False, tags=[], relevance_confidence="low")],
            [row(is_agent=False, tags=[], relevance_confidence="low")],
        )
        self.assertEqual(merged[0]["relevance_confidence"], "low")

    def test_new_low_confidence_article_keeps_field(self):
        merged, stats = merge_articles([], [row(confidence="low")])
        self.assertEqual(stats["new"], 1)
        self.assertEqual(merged[0]["confidence"], "low")


if __name__ == "__main__":
    unittest.main()
