import tempfile
import unittest
from pathlib import Path

from src.docnode_assistant.auth import (
    authenticate,
    create_auth_session,
    create_user,
    ensure_admin_user,
    get_user_by_session_token,
    hash_password,
    revoke_auth_session,
    set_user_active,
    verify_password,
)


class AuthTests(unittest.TestCase):
    def test_password_hash_and_verify(self):
        hashed = hash_password("secret")

        self.assertNotIn("secret", hashed)
        self.assertTrue(verify_password("secret", hashed))
        self.assertFalse(verify_password("wrong", hashed))

    def test_inactive_user_cannot_login(self):
        temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        db_path = Path(temp_dir.name) / "test.sqlite3"
        user_id = create_user(
            username="reviewer",
            password="pw",
            role="reviewer",
            display_name="Reviewer",
            db_path=db_path,
        )
        set_user_active(user_id, False, db_path=db_path)

        result = authenticate("reviewer", "pw", db_path=db_path)
        temp_dir.cleanup()

        self.assertFalse(result.ok)
        self.assertIn("停用", result.message)

    def test_ensure_admin_requires_password_when_missing(self):
        temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        db_path = Path(temp_dir.name) / "test.sqlite3"

        status = ensure_admin_user("admin", "", db_path=db_path)
        created = ensure_admin_user("admin", "pw", db_path=db_path)
        login = authenticate("admin", "pw", db_path=db_path)
        temp_dir.cleanup()

        self.assertEqual(status, "missing_admin_password")
        self.assertEqual(created, "created")
        self.assertTrue(login.ok)

    def test_session_token_restores_active_user(self):
        temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        db_path = Path(temp_dir.name) / "test.sqlite3"
        user_id = create_user(
            username="reviewer",
            password="pw",
            role="reviewer",
            display_name="Reviewer",
            db_path=db_path,
        )

        token = create_auth_session(user_id, db_path=db_path)
        user = get_user_by_session_token(token, db_path=db_path)
        temp_dir.cleanup()

        self.assertIsNotNone(user)
        assert user is not None
        self.assertEqual(user.username, "reviewer")

    def test_revoked_session_token_cannot_restore_user(self):
        temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        db_path = Path(temp_dir.name) / "test.sqlite3"
        user_id = create_user(
            username="reviewer",
            password="pw",
            role="reviewer",
            display_name="Reviewer",
            db_path=db_path,
        )

        token = create_auth_session(user_id, db_path=db_path)
        revoked = revoke_auth_session(token, db_path=db_path)
        user = get_user_by_session_token(token, db_path=db_path)
        temp_dir.cleanup()

        self.assertTrue(revoked)
        self.assertIsNone(user)

    def test_inactive_user_cannot_restore_session(self):
        temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        db_path = Path(temp_dir.name) / "test.sqlite3"
        user_id = create_user(
            username="reviewer",
            password="pw",
            role="reviewer",
            display_name="Reviewer",
            db_path=db_path,
        )
        token = create_auth_session(user_id, db_path=db_path)
        set_user_active(user_id, False, db_path=db_path)

        user = get_user_by_session_token(token, db_path=db_path)
        temp_dir.cleanup()

        self.assertIsNone(user)


if __name__ == "__main__":
    unittest.main()
