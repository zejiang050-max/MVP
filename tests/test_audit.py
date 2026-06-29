import tempfile
import unittest
from pathlib import Path

from src.docnode_assistant.audit import export_audit_csv, list_audit_logs, log_audit


class AuditTests(unittest.TestCase):
    def test_audit_log_write_and_filter(self):
        temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        db_path = Path(temp_dir.name) / "test.sqlite3"
        log_id = log_audit(
            username="admin",
            role="admin",
            action="login_success",
            target_type="user",
            target_name="admin",
            status="success",
            metadata={"ip": "local"},
            db_path=db_path,
        )

        logs = list_audit_logs(username_search="adm", action="login_success", status="success", db_path=db_path)
        csv_text = export_audit_csv(logs)
        temp_dir.cleanup()

        self.assertEqual(logs[0].id, log_id)
        self.assertEqual(logs[0].metadata["ip"], "local")
        self.assertIn("login_success", csv_text)

    def test_audit_log_can_be_scoped_to_exact_username(self):
        temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        db_path = Path(temp_dir.name) / "test.sqlite3"
        log_audit(
            username="admin",
            role="admin",
            action="login_success",
            target_type="user",
            target_name="admin",
            status="success",
            db_path=db_path,
        )
        own_log_id = log_audit(
            username="chenyang",
            role="admin",
            action="login_success",
            target_type="user",
            target_name="chenyang",
            status="success",
            db_path=db_path,
        )

        logs = list_audit_logs(username_exact="chenyang", db_path=db_path)
        temp_dir.cleanup()

        self.assertEqual([log.id for log in logs], [own_log_id])
        self.assertEqual(logs[0].username, "chenyang")


if __name__ == "__main__":
    unittest.main()
