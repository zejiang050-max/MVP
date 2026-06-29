import tempfile
import unittest
from pathlib import Path

from src.docnode_assistant.storage import (
    create_batch_job,
    delete_batch_item,
    delete_saved_extraction,
    delete_saved_document,
    get_batch_item,
    get_saved_extraction,
    get_saved_document,
    list_batch_items,
    list_pilot_feedback,
    list_saved_extractions,
    list_saved_documents,
    rename_saved_extraction,
    rename_saved_document,
    save_batch_item,
    save_extraction,
    save_pilot_feedback,
    save_recognized_document,
    update_batch_job_counts,
)


class StorageTests(unittest.TestCase):
    def test_save_and_get_extraction(self):
        temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        db_path = Path(temp_dir.name) / "test.sqlite3"
        saved_id = save_extraction(
            title="测试记录",
            query="提取金额",
            mode="heuristic",
            documents=[{"filename": "demo.txt", "text": "合同金额 100 万元"}],
            result={"nodes": [{"name": "金额", "value": "100 万元"}]},
            db_path=db_path,
        )
        saved = get_saved_extraction(saved_id, db_path=db_path)
        temp_dir.cleanup()

        self.assertIsNotNone(saved)
        assert saved is not None
        self.assertEqual(saved.title, "测试记录")
        self.assertEqual(saved.document_count, 1)
        self.assertEqual(saved.node_count, 1)
        self.assertEqual(saved.documents[0]["filename"], "demo.txt")
        self.assertEqual(saved.result["nodes"][0]["value"], "100 万元")

    def test_list_extractions_orders_latest_first(self):
        temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        db_path = Path(temp_dir.name) / "test.sqlite3"
        first_id = save_extraction(
            title="第一条",
            query="A",
            mode="heuristic",
            documents=[],
            result={"nodes": []},
            db_path=db_path,
        )
        second_id = save_extraction(
            title="第二条",
            query="B",
            mode="llm",
            documents=[],
            result={"nodes": []},
            db_path=db_path,
        )
        saved = list_saved_extractions(db_path=db_path)
        temp_dir.cleanup()

        self.assertEqual([item.id for item in saved], [second_id, first_id])

    def test_search_extractions_matches_title_query_documents_and_result(self):
        temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        db_path = Path(temp_dir.name) / "test.sqlite3"
        amount_id = save_extraction(
            title="合同金额节点",
            query="提取付款信息",
            mode="llm",
            documents=[{"filename": "contract-a.txt", "text_preview": "合同金额 100 万元"}],
            result={"nodes": [{"name": "金额", "value": "100 万元"}]},
            db_path=db_path,
        )
        party_id = save_extraction(
            title="主体信息",
            query="提取甲乙方",
            mode="heuristic",
            documents=[{"filename": "party-list.txt", "text_preview": "甲方示例公司"}],
            result={"nodes": [{"name": "甲方", "value": "示例公司"}]},
            db_path=db_path,
        )

        title_matches = list_saved_extractions(search="金额", db_path=db_path)
        query_matches = list_saved_extractions(search="甲乙方", db_path=db_path)
        document_matches = list_saved_extractions(search="contract-a", db_path=db_path)
        result_matches = list_saved_extractions(search="示例公司", db_path=db_path)
        wildcard_matches = list_saved_extractions(search="%", db_path=db_path)
        temp_dir.cleanup()

        self.assertEqual([item.id for item in title_matches], [amount_id])
        self.assertEqual([item.id for item in query_matches], [party_id])
        self.assertEqual([item.id for item in document_matches], [amount_id])
        self.assertEqual([item.id for item in result_matches], [party_id])
        self.assertEqual(wildcard_matches, [])

    def test_rename_extraction_updates_title(self):
        temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        db_path = Path(temp_dir.name) / "test.sqlite3"
        saved_id = save_extraction(
            title="旧标题",
            query="提取金额",
            mode="heuristic",
            documents=[],
            result={"nodes": []},
            db_path=db_path,
        )

        renamed = rename_saved_extraction(saved_id, " 新标题 ", db_path=db_path)
        empty_renamed = rename_saved_extraction(saved_id, "   ", db_path=db_path)
        missing_renamed = rename_saved_extraction(999, "不存在", db_path=db_path)
        saved = get_saved_extraction(saved_id, db_path=db_path)
        temp_dir.cleanup()

        self.assertTrue(renamed)
        self.assertFalse(empty_renamed)
        self.assertFalse(missing_renamed)
        self.assertIsNotNone(saved)
        assert saved is not None
        self.assertEqual(saved.title, "新标题")

    def test_delete_extraction_removes_record(self):
        temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        db_path = Path(temp_dir.name) / "test.sqlite3"
        saved_id = save_extraction(
            title="待删除",
            query="提取金额",
            mode="heuristic",
            documents=[],
            result={"nodes": []},
            db_path=db_path,
        )

        deleted = delete_saved_extraction(saved_id, db_path=db_path)
        missing_deleted = delete_saved_extraction(saved_id, db_path=db_path)
        saved = get_saved_extraction(saved_id, db_path=db_path)
        temp_dir.cleanup()

        self.assertTrue(deleted)
        self.assertFalse(missing_deleted)
        self.assertIsNone(saved)

    def test_save_and_get_recognized_document(self):
        temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        db_path = Path(temp_dir.name) / "test.sqlite3"
        saved_id = save_recognized_document(
            title="法规文本",
            filename="rules.pdf",
            file_type="PDF",
            file_size="12.3 KB",
            segments=[
                {"text": "小型无人机最大起飞重量不超过 25 千克", "location": "第 1 页"},
                {"text": "   ", "location": "空白"},
            ],
            warnings=["OCR fallback"],
            db_path=db_path,
        )
        saved = get_saved_document(saved_id, db_path=db_path)
        temp_dir.cleanup()

        self.assertIsNotNone(saved)
        assert saved is not None
        self.assertEqual(saved.title, "法规文本")
        self.assertEqual(saved.filename, "rules.pdf")
        self.assertEqual(saved.file_type, "PDF")
        self.assertEqual(saved.file_size, "12.3 KB")
        self.assertEqual(saved.segment_count, 1)
        self.assertEqual(saved.segments[0]["location"], "第 1 页")
        self.assertEqual(saved.warnings, ["OCR fallback"])

    def test_search_documents_matches_title_filename_text_and_warning(self):
        temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        db_path = Path(temp_dir.name) / "test.sqlite3"
        rules_id = save_recognized_document(
            title="无人机法规",
            filename="rules.pdf",
            file_type="PDF",
            file_size="12.3 KB",
            segments=[{"text": "最大起飞重量不超过 25 千克", "location": "第 1 页"}],
            warnings=["OCR fallback"],
            db_path=db_path,
        )
        contract_id = save_recognized_document(
            title="合同样例",
            filename="contract.txt",
            file_type="TXT",
            file_size="1.0 KB",
            segments=[{"text": "合同金额 100 万元", "location": "全文"}],
            warnings=[],
            db_path=db_path,
        )

        title_matches = list_saved_documents(search="法规", db_path=db_path)
        filename_matches = list_saved_documents(search="contract", db_path=db_path)
        text_matches = list_saved_documents(search="100 万元", db_path=db_path)
        warning_matches = list_saved_documents(search="fallback", db_path=db_path)
        wildcard_matches = list_saved_documents(search="_", db_path=db_path)
        temp_dir.cleanup()

        self.assertEqual([item.id for item in title_matches], [rules_id])
        self.assertEqual([item.id for item in filename_matches], [contract_id])
        self.assertEqual([item.id for item in text_matches], [contract_id])
        self.assertEqual([item.id for item in warning_matches], [rules_id])
        self.assertEqual(wildcard_matches, [])

    def test_saved_documents_are_scoped_by_owner(self):
        temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        db_path = Path(temp_dir.name) / "test.sqlite3"
        admin_id = save_recognized_document(
            title="管理员文档",
            filename="admin.txt",
            file_type="TXT",
            file_size="1.0 KB",
            segments=[{"text": "管理员内容", "location": "全文"}],
            owner_username="admin",
            db_path=db_path,
        )
        jiang_id = save_recognized_document(
            title="jiang 文档",
            filename="jiang.txt",
            file_type="TXT",
            file_size="1.0 KB",
            segments=[{"text": "jiang 内容", "location": "全文"}],
            owner_username="jiang",
            db_path=db_path,
        )

        admin_docs = list_saved_documents(owner_username="admin", db_path=db_path)
        jiang_docs = list_saved_documents(owner_username="jiang", db_path=db_path)
        cross_get = get_saved_document(admin_id, owner_username="jiang", db_path=db_path)
        cross_rename = rename_saved_document(admin_id, "越权改名", owner_username="jiang", db_path=db_path)
        cross_delete = delete_saved_document(admin_id, owner_username="jiang", db_path=db_path)
        own_rename = rename_saved_document(jiang_id, "jiang 新文档", owner_username="jiang", db_path=db_path)
        own_delete = delete_saved_document(jiang_id, owner_username="jiang", db_path=db_path)
        admin_saved = get_saved_document(admin_id, owner_username="admin", db_path=db_path)
        jiang_deleted = get_saved_document(jiang_id, owner_username="jiang", db_path=db_path)
        temp_dir.cleanup()

        self.assertEqual([item.id for item in admin_docs], [admin_id])
        self.assertEqual([item.id for item in jiang_docs], [jiang_id])
        self.assertIsNone(cross_get)
        self.assertFalse(cross_rename)
        self.assertFalse(cross_delete)
        self.assertTrue(own_rename)
        self.assertTrue(own_delete)
        self.assertIsNotNone(admin_saved)
        self.assertIsNone(jiang_deleted)

    def test_rename_and_delete_recognized_document(self):
        temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        db_path = Path(temp_dir.name) / "test.sqlite3"
        saved_id = save_recognized_document(
            title="旧文档名",
            filename="demo.txt",
            file_type="TXT",
            file_size="10 B",
            segments=[{"text": "示例文本", "location": "全文"}],
            db_path=db_path,
        )

        renamed = rename_saved_document(saved_id, " 新文档名 ", db_path=db_path)
        empty_renamed = rename_saved_document(saved_id, "   ", db_path=db_path)
        missing_renamed = rename_saved_document(999, "不存在", db_path=db_path)
        saved = get_saved_document(saved_id, db_path=db_path)
        deleted = delete_saved_document(saved_id, db_path=db_path)
        missing_deleted = delete_saved_document(saved_id, db_path=db_path)
        deleted_saved = get_saved_document(saved_id, db_path=db_path)
        temp_dir.cleanup()

        self.assertTrue(renamed)
        self.assertFalse(empty_renamed)
        self.assertFalse(missing_renamed)
        self.assertIsNotNone(saved)
        assert saved is not None
        self.assertEqual(saved.title, "新文档名")
        self.assertTrue(deleted)
        self.assertFalse(missing_deleted)
        self.assertIsNone(deleted_saved)

    def test_batch_item_records_error_message_and_filters(self):
        temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        db_path = Path(temp_dir.name) / "test.sqlite3"
        job_id = create_batch_job(
            title="批量任务",
            template_id="contract_key_info",
            template_name="合同关键信息",
            total_count=1,
            db_path=db_path,
        )
        item_id = save_batch_item(
            job_id=job_id,
            source_filename="contract.txt",
            template_id="contract_key_info",
            template_name="合同关键信息",
            file_type="TXT",
            processing_status="失败",
            review_status="待复核",
            validation_status="需复核",
            validation_issue_count=1,
            mode="heuristic",
            error_message="模型超时",
            processing_seconds=2.5,
            error_category="LLM 调用失败",
            result={"nodes": []},
            db_path=db_path,
        )
        update_batch_job_counts(job_id, db_path=db_path)

        saved = get_batch_item(item_id, db_path=db_path)
        matches = list_batch_items(search="contract", template_id="contract_key_info", db_path=db_path)
        deleted = delete_batch_item(item_id, db_path=db_path)
        temp_dir.cleanup()

        self.assertIsNotNone(saved)
        assert saved is not None
        self.assertEqual(saved.error_message, "模型超时")
        self.assertEqual(saved.processing_seconds, 2.5)
        self.assertEqual(saved.error_category, "LLM 调用失败")
        self.assertEqual(saved.processing_status, "失败")
        self.assertEqual(saved.template_version, "v1")
        self.assertEqual([item.id for item in matches], [item_id])
        self.assertTrue(deleted)

    def test_batch_items_filter_by_template_version_and_dates(self):
        temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        db_path = Path(temp_dir.name) / "test.sqlite3"
        job_id = create_batch_job(
            title="批量任务",
            template_id="contract_key_info",
            template_name="合同关键信息",
            template_version="v2",
            total_count=1,
            db_path=db_path,
        )
        item_id = save_batch_item(
            job_id=job_id,
            source_filename="contract.txt",
            template_id="contract_key_info",
            template_name="合同关键信息",
            template_version="v2",
            file_type="TXT",
            processing_status="已完成",
            review_status="已确认",
            validation_status="通过",
            validation_issue_count=0,
            mode="heuristic",
            result={"nodes": []},
            db_path=db_path,
        )

        matches = list_batch_items(
            template_name="合同关键信息",
            template_version="v2",
            start_date="2000-01-01",
            end_date="2999-12-31T23:59:59",
            db_path=db_path,
        )
        misses = list_batch_items(template_version="v1", db_path=db_path)
        temp_dir.cleanup()

        self.assertEqual([item.id for item in matches], [item_id])
        self.assertEqual(misses, [])

    def test_pilot_feedback_save_and_list(self):
        temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        db_path = Path(temp_dir.name) / "test.sqlite3"
        feedback_id = save_pilot_feedback(
            username="reviewer",
            document_id=12,
            batch_job_id=3,
            template_name="合同关键信息",
            template_version="v1",
            usefulness="有用",
            saved_minutes=15,
            issue_type="字段缺失",
            comment="需要补字段",
            db_path=db_path,
        )

        feedbacks = list_pilot_feedback(db_path=db_path)
        temp_dir.cleanup()

        self.assertEqual([item.id for item in feedbacks], [feedback_id])
        self.assertEqual(feedbacks[0].username, "reviewer")
        self.assertEqual(feedbacks[0].template_version, "v1")
        self.assertEqual(feedbacks[0].saved_minutes, 15)

    def test_pilot_feedback_filters(self):
        temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        db_path = Path(temp_dir.name) / "test.sqlite3"
        feedback_id = save_pilot_feedback(
            username="reviewer",
            template_name="合同关键信息",
            template_version="v2",
            usefulness="有用",
            saved_minutes=15,
            issue_type="字段缺失",
            db_path=db_path,
        )

        matches = list_pilot_feedback(username="reviewer", issue_type="字段缺失", template_version="v2", db_path=db_path)
        misses = list_pilot_feedback(username="other", db_path=db_path)
        temp_dir.cleanup()

        self.assertEqual([feedback.id for feedback in matches], [feedback_id])
        self.assertEqual(misses, [])

    def test_old_batch_schema_gets_template_version_default(self):
        temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        db_path = Path(temp_dir.name) / "legacy.sqlite3"
        import sqlite3

        with sqlite3.connect(db_path) as connection:
            connection.execute(
                """
                CREATE TABLE batch_jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    title TEXT NOT NULL,
                    template_id TEXT NOT NULL,
                    template_name TEXT NOT NULL,
                    status TEXT NOT NULL,
                    total_count INTEGER NOT NULL,
                    completed_count INTEGER NOT NULL,
                    failed_count INTEGER NOT NULL,
                    review_count INTEGER NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE batch_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    source_filename TEXT NOT NULL,
                    template_id TEXT NOT NULL,
                    template_name TEXT NOT NULL,
                    file_type TEXT NOT NULL,
                    processing_status TEXT NOT NULL,
                    review_status TEXT NOT NULL,
                    validation_status TEXT NOT NULL,
                    validation_issue_count INTEGER NOT NULL,
                    mode TEXT NOT NULL,
                    error_message TEXT NOT NULL,
                    documents_json TEXT NOT NULL,
                    result_json TEXT NOT NULL,
                    segments_json TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                INSERT INTO batch_jobs (
                    created_at, updated_at, title, template_id, template_name, status,
                    total_count, completed_count, failed_count, review_count
                )
                VALUES ('2026-01-01T00:00:00', '2026-01-01T00:00:01', '旧任务',
                        'contract_key_info', '合同关键信息', '已完成', 1, 1, 0, 0)
                """
            )
            connection.execute(
                """
                INSERT INTO batch_items (
                    job_id, created_at, updated_at, source_filename, template_id, template_name,
                    file_type, processing_status, review_status, validation_status,
                    validation_issue_count, mode, error_message, documents_json, result_json, segments_json
                )
                VALUES (1, '2026-01-01T00:00:00', '2026-01-01T00:00:01', 'legacy.txt',
                        'contract_key_info', '合同关键信息', 'TXT', '已完成', '已确认',
                        '通过', 0, 'heuristic', '', '[]', '{"nodes":[]}', '[]')
                """
            )

        item = get_batch_item(1, db_path=db_path)
        temp_dir.cleanup()

        self.assertIsNotNone(item)
        assert item is not None
        self.assertEqual(item.template_version, "v1")
        self.assertEqual(item.processing_seconds, 0.0)
        self.assertEqual(item.error_category, "")

    def test_batch_item_reading_old_result_backfills_new_fields(self):
        temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        db_path = Path(temp_dir.name) / "test.sqlite3"
        job_id = create_batch_job(
            title="批量任务",
            template_id="custom",
            template_name="自定义",
            total_count=1,
            db_path=db_path,
        )
        item_id = save_batch_item(
            job_id=job_id,
            source_filename="legacy.txt",
            template_id="custom",
            template_name="自定义",
            file_type="TXT",
            processing_status="已完成",
            review_status="待复核",
            validation_status="",
            validation_issue_count=0,
            mode="heuristic",
            result={"nodes": [{"name": "金额", "value": "100万元"}]},
            db_path=db_path,
        )

        saved = get_batch_item(item_id, db_path=db_path)
        temp_dir.cleanup()

        self.assertIsNotNone(saved)
        assert saved is not None
        node = saved.result["nodes"][0]
        self.assertEqual(node["review_status"], "待复核")
        self.assertEqual(node["normalized_value"], "")
        self.assertEqual(node["validation_status"], "")
        self.assertEqual(node["evidence_status"], "")
        self.assertEqual(node["evidence_context"], "")


if __name__ == "__main__":
    unittest.main()
