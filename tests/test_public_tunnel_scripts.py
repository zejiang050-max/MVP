from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class PublicTunnelScriptTests(unittest.TestCase):
    def test_public_tunnel_script_documents_public_url_and_security_warning(self) -> None:
        script = (ROOT / "scripts" / "start_public_tunnel.ps1").read_text(encoding="utf-8")

        self.assertIn("cloudflared tunnel --protocol http2 --url", script)
        self.assertIn("trycloudflare.com", script)
        self.assertIn("ADMIN_PASSWORD", script)
        self.assertIn("127.0.0.1", script)

    def test_public_tunnel_bat_entrypoint_exists(self) -> None:
        script = (ROOT / "scripts" / "start_public_tunnel.bat").read_text(encoding="utf-8")

        self.assertIn("start_public_tunnel.ps1", script)
        self.assertIn("exit /b %ERRORLEVEL%", script)


if __name__ == "__main__":
    unittest.main()
