import unittest
from io import BytesIO
from zipfile import ZipFile

from src.docnode_assistant.pilot import (
    build_pilot_metrics,
    build_pilot_report_xlsx,
    build_template_version_comparison,
    filter_pilot_data,
)
from src.docnode_assistant.storage import BatchItem, PilotFeedback


class PilotTests(unittest.TestCase):
    def test_metrics_count_quality_review_and_template_version(self):
        item = BatchItem(
            id=1,
            job_id=10,
            created_at="2026-01-01T00:00:00",
            updated_at="2026-01-01T00:00:10",
            source_filename="contract.txt",
            template_id="contract_key_info",
            template_name="合同关键信息",
            template_version="v1",
            file_type="TXT",
            processing_status="已完成",
            review_status="待复核",
            validation_status="需复核",
            validation_issue_count=1,
            mode="heuristic",
            error_message="",
            processing_seconds=10.0,
            documents=[],
            result={
                "nodes": [
                    {
                        "name": "合同金额",
                        "value": "100万元",
                        "evidence": "合同金额100万元",
                        "confidence": "高",
                        "validation_status": "通过",
                        "validation_message": "证据已定位：全文",
                        "evidence_status": "已定位",
                        "review_status": "已确认",
                    },
                    {
                        "name": "甲方",
                        "value": "未找到",
                        "evidence": "未找到",
                        "confidence": "低",
                        "validation_status": "缺失",
                        "validation_message": "合同主体字段缺失",
                        "evidence_status": "字段缺失",
                        "review_status": "需修改",
                    },
                ]
            },
            segments=[],
        )
        feedback = PilotFeedback(
            id=1,
            created_at="2026-01-01T00:01:00",
            username="reviewer",
            document_id="1",
            extraction_id="",
            batch_job_id="10",
            template_name="合同关键信息",
            template_version="v1",
            usefulness="有用",
            saved_minutes=20,
            issue_type="字段缺失",
            comment="ok",
        )

        metrics = build_pilot_metrics([item], [feedback])

        self.assertEqual(metrics["overall"]["已处理文档数"], 1)
        self.assertEqual(metrics["overall"]["总反馈数"], 1)
        self.assertEqual(metrics["overall"]["已确认结果数"], 1)
        self.assertEqual(metrics["overall"]["需修改结果数"], 1)
        self.assertEqual(metrics["overall"]["平均处理耗时"], "10.0 秒")
        self.assertEqual(metrics["overall"]["Top 问题类型"], "字段缺失: 1")
        self.assertEqual(metrics["overall"]["人工修改最多的字段"], "甲方: 1")
        self.assertEqual(metrics["quality"]["字段通过率"], "50.00%")
        self.assertEqual(metrics["quality"]["字段缺失率"], "50.00%")
        self.assertEqual(metrics["quality"]["evidence 可定位率"], "100.00%")
        self.assertEqual(metrics["quality"]["evidence 已定位数"], 1)
        self.assertEqual(metrics["by_template"][0]["模板版本"], "v1")
        self.assertEqual(metrics["by_template"][0]["平均节省时间"], 20.0)

    def test_pilot_report_xlsx_has_three_sheets(self):
        metrics = {
            "overall": {"已处理文档数": 1},
            "quality": {"字段通过率": "100.00%"},
            "by_template": [
                {
                    "模板名称": "合同关键信息",
                    "模板版本": "v1",
                    "文档数量": 1,
                    "字段总数": 1,
                    "通过率": "100.00%",
                    "缺失率": "0.00%",
                    "evidence 命中率": "100.00%",
                    "人工确认率": "100.00%",
                    "平均节省时间": 5,
                }
            ],
            "feedback_rows": [{"用户": "reviewer", "是否有用": "有用"}],
            "template_version_comparison": [{"模板名称": "合同关键信息", "模板版本": "v1"}],
            "evidence_status_distribution": [{"evidence_status": "已定位", "数量": 1}],
            "issue_type_rows": [{"问题类型": "字段缺失", "数量": 1}],
            "manual_change_fields": [{"字段名称": "甲方", "数量": 1}],
            "evidence_failure_fields": [{"字段名称": "乙方", "数量": 1}],
        }

        payload = build_pilot_report_xlsx(metrics)

        with ZipFile(BytesIO(payload)) as archive:
            workbook = archive.read("xl/workbook.xml").decode("utf-8")
            sheet3 = archive.read("xl/worksheets/sheet3.xml").decode("utf-8")

        self.assertIn("总体指标", workbook)
        self.assertIn("按模板统计", workbook)
        self.assertIn("用户反馈明细", workbook)
        self.assertIn("模板版本比较", workbook)
        self.assertIn("Evidence状态分布", workbook)
        self.assertIn("是否有用", sheet3)

    def test_metrics_filter_by_time_template_version_user_and_issue_type(self):
        item_v1 = BatchItem(
            id=1,
            job_id=1,
            created_at="2026-01-05T10:00:00",
            updated_at="2026-01-05T10:00:02",
            source_filename="a.txt",
            template_id="contract_key_info",
            template_name="合同关键信息",
            template_version="v1",
            file_type="TXT",
            processing_status="已完成",
            review_status="已确认",
            validation_status="通过",
            validation_issue_count=0,
            mode="heuristic",
            error_message="",
            documents=[],
            result={"nodes": []},
            segments=[],
        )
        item_v2 = BatchItem(
            id=2,
            job_id=1,
            created_at="2026-02-05T10:00:00",
            updated_at="2026-02-05T10:00:02",
            source_filename="b.txt",
            template_id="company_policy",
            template_name="公司制度/规定",
            template_version="v2",
            file_type="TXT",
            processing_status="已完成",
            review_status="已确认",
            validation_status="通过",
            validation_issue_count=0,
            mode="heuristic",
            error_message="",
            documents=[],
            result={"nodes": []},
            segments=[],
        )
        feedback_v1 = PilotFeedback(1, "2026-01-05T11:00:00", "alice", "1", "", "1", "合同关键信息", "v1", "有用", 10, "字段缺失", "")
        feedback_v2 = PilotFeedback(2, "2026-02-05T11:00:00", "bob", "2", "", "1", "公司制度/规定", "v2", "无用", 5, "OCR 错误", "")

        items, feedbacks = filter_pilot_data(
            [item_v1, item_v2],
            [feedback_v1, feedback_v2],
            start_date="2026-01-01",
            end_date="2026-01-31",
            template_name="合同关键信息",
            template_version="v1",
            username="alice",
            issue_type="字段缺失",
        )

        self.assertEqual([item.id for item in items], [1])
        self.assertEqual([feedback.id for feedback in feedbacks], [1])

    def test_template_version_comparison(self):
        def item(version: str, status: str, evidence_status: str, review_status: str, saved_minutes: int) -> tuple[BatchItem, PilotFeedback]:
            batch_item = BatchItem(
                id=1 if version == "v1" else 2,
                job_id=1,
                created_at="2026-01-01T00:00:00",
                updated_at="2026-01-01T00:00:01",
                source_filename=f"{version}.txt",
                template_id="contract_key_info",
                template_name="合同关键信息",
                template_version=version,
                file_type="TXT",
                processing_status="已完成",
                review_status=review_status,
                validation_status=status,
                validation_issue_count=0 if status == "通过" else 1,
                mode="heuristic",
                error_message="",
                documents=[],
                result={"nodes": [{"name": "甲方", "validation_status": status, "evidence": "甲方", "evidence_status": evidence_status, "review_status": review_status}]},
                segments=[],
            )
            feedback = PilotFeedback(batch_item.id, "2026-01-01T00:01:00", "reviewer", str(batch_item.id), "", "1", "合同关键信息", version, "有用", saved_minutes, "抽取错误", "")
            return batch_item, feedback

        item_v1, feedback_v1 = item("v1", "缺失", "证据未定位", "需修改", 5)
        item_v2, feedback_v2 = item("v2", "通过", "已定位", "已确认", 15)

        rows = build_template_version_comparison([item_v1, item_v2], [feedback_v1, feedback_v2])

        rows_by_version = {row["模板版本"]: row for row in rows}
        self.assertEqual(rows_by_version["v1"]["字段通过率"], "0.00%")
        self.assertEqual(rows_by_version["v2"]["字段通过率"], "100.00%")
        self.assertEqual(rows_by_version["v1"]["人工修改率"], "100.00%")
        self.assertEqual(rows_by_version["v2"]["平均节省时间"], 15.0)


if __name__ == "__main__":
    unittest.main()
