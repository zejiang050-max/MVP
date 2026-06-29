import unittest

from src.docnode_assistant.models import TextSegment
from src.docnode_assistant.validators import (
    EVIDENCE_STATUS_HIT,
    EVIDENCE_STATUS_MISSING_FIELD,
    EVIDENCE_STATUS_NOT_APPLICABLE,
    EVIDENCE_STATUS_UNLOCATED,
    EVIDENCE_STATUS_VALUE_MISMATCH,
    EvidenceMatch,
    apply_review_decisions,
    classify_evidence_status,
    count_effective_validation_issues,
    find_evidence,
    normalize_amount,
    normalize_clause_number,
    normalize_date,
    validate_records,
)


class ValidatorTests(unittest.TestCase):
    def test_normalize_amount_supports_rmb_units(self):
        self.assertEqual(normalize_amount("合同金额：人民币1,200.50万元"), "人民币1200.50万元")
        self.assertEqual(normalize_amount("RMB 300000 元"), "人民币300000元")
        self.assertEqual(normalize_amount("¥5000"), "人民币5000")

    def test_normalize_date_supports_common_formats(self):
        self.assertEqual(normalize_date("2026年6月1日"), "2026-06-01")
        self.assertEqual(normalize_date("2026/06/01"), "2026-06-01")
        self.assertEqual(normalize_date("20260601"), "2026-06-01")
        self.assertEqual(normalize_date("2026-02-31"), "")

    def test_missing_required_contract_party_is_marked_missing(self):
        records = [
            {
                "name": "甲方",
                "value": "未找到",
                "evidence": "未找到",
                "location": "未定位",
                "confidence": "低",
            }
        ]

        validated = validate_records("contract_key_info", records, [])

        self.assertEqual(validated[0]["validation_status"], "缺失")
        self.assertIn("合同主体字段缺失", validated[0]["validation_message"])

    def test_evidence_can_be_located_exactly(self):
        segments = [TextSegment(text="甲方：北京示例科技有限公司。", location="demo.txt / 第 1 页")]

        match = find_evidence("甲方：北京示例科技有限公司", segments)

        self.assertTrue(match.found)
        self.assertEqual(match.location, "demo.txt / 第 1 页")
        self.assertIn("甲方", match.context_text)

    def test_missing_evidence_marks_record_for_review(self):
        records = [
            {
                "name": "合同金额",
                "value": "人民币100万元",
                "evidence": "合同金额：人民币100万元",
                "location": "第 1 页",
                "confidence": "高",
            }
        ]
        segments = [TextSegment(text="本文没有金额。", location="demo.txt / 第 1 页")]

        validated = validate_records("contract_key_info", records, segments)

        self.assertEqual(validated[0]["normalized_value"], "人民币100万元")
        self.assertEqual(validated[0]["validation_status"], "需复核")
        self.assertEqual(validated[0]["evidence_status"], EVIDENCE_STATUS_UNLOCATED)
        self.assertIn("未能在原文中定位证据", validated[0]["validation_message"])

    def test_evidence_status_distinguishes_missing_not_applicable_and_mismatch(self):
        self.assertEqual(
            classify_evidence_status(value="未找到", evidence="未找到"),
            EVIDENCE_STATUS_MISSING_FIELD,
        )
        self.assertEqual(
            classify_evidence_status(value="不适用", evidence="不适用", review_status="不适用"),
            EVIDENCE_STATUS_NOT_APPLICABLE,
        )
        self.assertEqual(
            classify_evidence_status(value="甲公司", evidence="乙公司", evidence_match=EvidenceMatch(True, "p1", "乙公司", "exact", "乙公司")),
            EVIDENCE_STATUS_VALUE_MISMATCH,
        )
        self.assertEqual(
            classify_evidence_status(value="甲公司", evidence="甲公司", evidence_match=EvidenceMatch(True, "p1", "甲公司", "exact", "甲公司")),
            EVIDENCE_STATUS_HIT,
        )

    def test_validated_record_includes_evidence_context(self):
        records = [
            {
                "name": "甲方",
                "value": "北京示例科技有限公司",
                "evidence": "甲方：北京示例科技有限公司",
                "location": "第 1 页",
                "confidence": "高",
            }
        ]
        segments = [TextSegment(text="合同正文开始。甲方：北京示例科技有限公司。乙方：上海示例公司。", location="demo.txt / 第 1 页")]

        validated = validate_records("contract_key_info", records, segments)

        self.assertEqual(validated[0]["evidence_status"], EVIDENCE_STATUS_HIT)
        self.assertIn("合同正文开始", validated[0]["evidence_context"])

    def test_review_decision_updates_validation_status(self):
        records = apply_review_decisions(
            [
                {"name": "甲方", "validation_status": "需复核", "validation_message": "证据不一致", "review_status": "已确认"},
                {"name": "乙方", "validation_status": "缺失", "validation_message": "未找到", "review_status": "不适用"},
                {"name": "金额", "validation_status": "通过", "validation_message": "", "review_status": "需修改"},
            ]
        )

        self.assertEqual(records[0]["validation_status"], "通过")
        self.assertIn("人工复核已确认", records[0]["validation_message"])
        self.assertEqual(records[1]["validation_status"], "不适用")
        self.assertEqual(records[2]["validation_status"], "需复核")
        self.assertEqual(count_effective_validation_issues(records), 1)

    def test_regulatory_clause_number_normalization(self):
        self.assertEqual(normalize_clause_number("第 十二 条"), "第十二条")
        self.assertEqual(normalize_clause_number("第三章第十五条"), "第三章第十五条")

    def test_regulatory_high_attention_missing_field(self):
        records = [
            {
                "name": "处罚措施",
                "value": "未找到",
                "evidence": "未找到",
                "location": "未定位",
                "confidence": "低",
            }
        ]

        validated = validate_records("regulatory_compliance", records, [])

        self.assertEqual(validated[0]["validation_status"], "缺失")
        self.assertIn("高关注合规字段缺失", validated[0]["validation_message"])


if __name__ == "__main__":
    unittest.main()
