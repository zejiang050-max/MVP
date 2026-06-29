import unittest

from src.docnode_assistant.security import (
    has_permission,
    mask_secret,
    safe_export_filename,
    sanitize_error_message,
    validate_upload_file,
)


class SecurityTests(unittest.TestCase):
    def test_role_permissions(self):
        self.assertTrue(has_permission("admin", "manage_users"))
        self.assertTrue(has_permission("reviewer", "modify_review"))
        self.assertFalse(has_permission("reviewer", "manage_users"))
        self.assertFalse(has_permission("viewer", "upload"))

    def test_upload_file_size_limit(self):
        result = validate_upload_file(
            "demo.pdf",
            2 * 1024 * 1024,
            max_file_size_mb=1,
            allowed_extensions=("pdf",),
        )

        self.assertFalse(result.allowed)
        self.assertIn("大小限制", result.message)

    def test_extension_limit(self):
        result = validate_upload_file(
            "demo.exe",
            10,
            max_file_size_mb=1,
            allowed_extensions=("pdf", "txt"),
        )

        self.assertFalse(result.allowed)
        self.assertIn("不在允许范围", result.message)

    def test_secret_masking_and_error_sanitizing(self):
        secret = "sk-abcdefghijklmnopqrstuvwxyz"

        self.assertNotIn("mnopqrstuvwxyz", mask_secret(secret))
        self.assertNotIn(secret, sanitize_error_message(f"bad key {secret}", [secret]))

    def test_safe_export_filename(self):
        self.assertEqual(safe_export_filename("a/b:c.xlsx"), "a_b_c.xlsx")
        self.assertEqual(safe_export_filename("   "), "export.xlsx")


if __name__ == "__main__":
    unittest.main()
