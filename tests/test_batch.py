import unittest

from src.docnode_assistant.batch import (
    BatchDocumentResult,
    build_detail_rows,
    build_ledger_rows,
    classify_failure,
    count_validation_issues,
    derive_processing_status,
    validation_issue_summary,
)


class BatchTests(unittest.TestCase):
    def test_ledger_uses_template_fields_as_columns(self):
        result = BatchDocumentResult(
            filename="contract.txt",
            template_id="contract_key_info",
            template_name="合同关键信息",
            processing_status="已完成",
            records=[
                {"name": "合同名称", "value": "服务合同", "validation_status": "通过", "review_status": "已确认"},
                {"name": "甲方", "value": "甲方公司", "validation_status": "通过", "review_status": "已确认"},
            ],
        )

        rows = build_ledger_rows([result])

        self.assertEqual(rows[0]["文件名"], "contract.txt")
        self.assertIn("合同金额", rows[0])
        self.assertEqual(rows[0]["合同名称"], "服务合同")

    def test_ledger_prefers_normalized_value(self):
        result = BatchDocumentResult(
            filename="contract.txt",
            template_id="contract_key_info",
            template_name="合同关键信息",
            processing_status="已完成",
            records=[
                {
                    "name": "合同金额",
                    "value": "合同金额：人民币1,000万元",
                    "normalized_value": "人民币1000万元",
                    "validation_status": "通过",
                    "review_status": "已确认",
                }
            ],
        )

        rows = build_ledger_rows([result])

        self.assertEqual(rows[0]["合同金额"], "人民币1000万元")

    def test_validation_issue_count_and_processing_status(self):
        records = [
            {"name": "甲方", "validation_status": "通过", "review_status": "已确认"},
            {"name": "乙方", "validation_status": "缺失", "review_status": "待复核"},
        ]

        self.assertEqual(count_validation_issues(records), 1)
        self.assertEqual(derive_processing_status("已完成", records), "需复核")
        self.assertEqual(derive_processing_status("失败", records, "OCR failed"), "失败")

    def test_detail_rows_include_validation_and_review_fields(self):
        result = BatchDocumentResult(
            filename="rules.txt",
            template_id="regulatory_compliance",
            template_name="法规/合规条款",
            processing_status="需复核",
            records=[
                {
                    "name": "处罚措施",
                    "value": "罚款",
                    "normalized_value": "",
                    "evidence": "可以处罚",
                    "location": "第 1 页",
                    "confidence": "中",
                    "validation_status": "需复核",
                    "validation_message": "高关注字段",
                    "review_status": "待复核",
                }
            ],
        )

        rows = build_detail_rows([result])

        self.assertEqual(rows[0]["字段名"], "处罚措施")
        self.assertEqual(rows[0]["校验状态"], "需复核")
        self.assertEqual(rows[0]["复核状态"], "待复核")

    def test_review_items_show_validation_summary_not_failure_category(self):
        result = BatchDocumentResult(
            filename="rules.txt",
            template_id="regulatory_compliance",
            template_name="法规/合规条款",
            processing_status="需复核",
            error_category="字段校验失败",
            records=[
                {
                    "name": "处罚措施",
                    "value": "未找到",
                    "validation_status": "缺失",
                    "validation_message": "高关注合规字段缺失",
                    "review_status": "待复核",
                }
            ],
        )

        rows = build_ledger_rows([result])

        self.assertEqual(rows[0]["失败分类"], "")
        self.assertEqual(rows[0]["失败原因"], "")
        self.assertIn("处罚措施", rows[0]["校验问题摘要"])

    def test_ledger_and_detail_include_failure_category_and_processing_seconds(self):
        result = BatchDocumentResult(
            filename="broken.pdf",
            template_id="contract_key_info",
            template_name="合同关键信息",
            processing_status="失败",
            error_message="PDF parse failed",
            error_category="文件解析失败",
            processing_seconds=3.456,
        )

        ledger_rows = build_ledger_rows([result])
        detail_rows = build_detail_rows([result])

        self.assertEqual(ledger_rows[0]["失败分类"], "文件解析失败")
        self.assertEqual(ledger_rows[0]["处理耗时(秒)"], 3.46)
        self.assertEqual(detail_rows, [])

    def test_failure_reason_classification(self):
        self.assertEqual(classify_failure("PDF parse failed"), "文件解析失败")
        self.assertEqual(classify_failure("OCR engine failed"), "OCR 失败")
        self.assertEqual(classify_failure("OpenAI timeout"), "LLM 调用失败")
        self.assertEqual(classify_failure("", validation_issue_count=2), "")
        self.assertEqual(classify_failure("unexpected boom"), "未知错误")

    def test_validation_issue_summary(self):
        records = [
            {"name": "甲方", "validation_status": "缺失", "validation_message": "合同主体字段缺失"},
            {"name": "乙方", "validation_status": "通过", "validation_message": "基础校验通过"},
        ]

        self.assertEqual(validation_issue_summary(records), "甲方：合同主体字段缺失")


if __name__ == "__main__":
    unittest.main()
