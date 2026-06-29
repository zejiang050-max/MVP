import importlib
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from src.docnode_assistant import api as api_module

fastapi_available = importlib.util.find_spec("fastapi") is not None
if fastapi_available:
    from fastapi.testclient import TestClient

    app = api_module.app


class ApiTokenConfigTests(unittest.TestCase):
    def test_api_token_uses_loaded_config(self):
        with patch.object(api_module, "load_config", return_value=SimpleNamespace(api_token="configured-token")):
            self.assertEqual(api_module._api_token(), "configured-token")


@unittest.skipUnless(fastapi_available, "FastAPI is not installed in this environment")
class ApiTests(unittest.TestCase):
    def test_health_allows_local_dev_without_token(self):
        with patch.object(api_module, "load_config", return_value=SimpleNamespace(api_token="")):
            response = TestClient(app).get("/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")

    def test_templates_returns_builtin_templates(self):
        with patch.object(api_module, "load_config", return_value=SimpleNamespace(api_token="")):
            response = TestClient(app).get("/templates")

        self.assertEqual(response.status_code, 200)
        ids = {template["id"] for template in response.json()["templates"]}
        self.assertIn("contract_key_info", ids)

    def test_api_token_authentication(self):
        with patch.object(api_module, "load_config", return_value=SimpleNamespace(api_token="secret-token")):
            client = TestClient(app)
            rejected = client.get("/health")
            accepted = client.get("/health", headers={"Authorization": "Bearer secret-token"})

        self.assertEqual(rejected.status_code, 401)
        self.assertEqual(accepted.status_code, 200)


if __name__ == "__main__":
    unittest.main()
