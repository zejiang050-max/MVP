import json
import unittest
from urllib.error import HTTPError

from scripts.probe_api import build_headers, probe_api


class FakeResponse:
    def __init__(self, status: int, payload: dict[str, object]):
        self.status = status
        self.payload = payload

    def read(self) -> bytes:
        return json.dumps(self.payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class ProbeApiTests(unittest.TestCase):
    def test_build_headers_uses_bearer_token(self):
        self.assertEqual(build_headers("secret"), {"Authorization": "Bearer secret"})
        self.assertEqual(build_headers(""), {})

    def test_probe_checks_health_templates_and_token_auth(self):
        def opener(request, timeout):
            url = request.full_url
            token = request.headers.get("Authorization", "")
            if url.endswith("/health") and token:
                return FakeResponse(200, {"status": "ok"})
            if url.endswith("/templates") and token:
                return FakeResponse(200, {"templates": [{"id": "contract_key_info"}]})
            raise HTTPError(url, 401, "Unauthorized", hdrs=None, fp=None)

        results = probe_api("http://localhost:8000", token="secret", opener=opener)

        self.assertTrue(all(result.ok for result in results))
        self.assertEqual([result.name for result in results], ["health", "templates", "token_auth"])


if __name__ == "__main__":
    unittest.main()
