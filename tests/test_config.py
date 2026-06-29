import os
import unittest
from unittest.mock import patch

from src.docnode_assistant.config import _tuple_env, normalize_openai_base_url


class ConfigTests(unittest.TestCase):
    def test_normalize_openai_base_url_appends_v1(self):
        self.assertEqual(normalize_openai_base_url("https://example.com"), "https://example.com/v1")
        self.assertEqual(normalize_openai_base_url('"https://example.com/"'), "https://example.com/v1")
        self.assertEqual(normalize_openai_base_url("https://example.com/v1"), "https://example.com/v1")
        self.assertEqual(normalize_openai_base_url(""), "")

    def test_tuple_env_parses_allowed_extensions(self):
        with patch.dict(os.environ, {"ALLOWED_EXTENSIONS": "pdf,.txt, JPG"}):
            self.assertEqual(_tuple_env("ALLOWED_EXTENSIONS", ("pdf",)), ("pdf", "txt", "jpg"))


if __name__ == "__main__":
    unittest.main()
