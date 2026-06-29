import unittest

from src.docnode_assistant.models import ExtractionNode


class ModelTests(unittest.TestCase):
    def test_extraction_node_defaults_review_status(self):
        node = ExtractionNode(
            name="甲方",
            value="示例公司",
            evidence="甲方：示例公司",
            location="第 1 页",
            confidence="高",
        )

        self.assertEqual(node.to_dict()["review_status"], "待复核")

    def test_extraction_node_normalizes_invalid_review_status(self):
        node = ExtractionNode(
            name="甲方",
            value="示例公司",
            evidence="甲方：示例公司",
            location="第 1 页",
            confidence="高",
            review_status="unknown",
        )

        self.assertEqual(node.to_dict()["review_status"], "待复核")


if __name__ == "__main__":
    unittest.main()
