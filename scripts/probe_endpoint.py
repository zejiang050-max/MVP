from __future__ import annotations

import json
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.docnode_assistant.config import load_config


def main() -> int:
    config = load_config()
    if not config.openai_base_url:
        print("result=FAILED")
        print("reason=OPENAI_BASE_URL is empty")
        return 1

    try:
        import httpx
    except ImportError:
        print("result=FAILED")
        print("reason=httpx is not installed")
        return 1

    base_url = config.openai_base_url.rstrip("/")
    root_url = base_url[:-3] if base_url.endswith("/v1") else base_url
    print(f"base_url={base_url}")
    print(f"model={config.openai_model}")
    print(f"key_configured={bool(config.openai_api_key)}")
    print(f"timeout_seconds={config.llm_timeout_seconds:g}")

    client = httpx.Client(timeout=config.llm_timeout_seconds, follow_redirects=False)
    checks = [
        ("GET root", "GET", root_url, None),
        ("GET models", "GET", f"{base_url}/models", None),
        (
            "POST chat",
            "POST",
            f"{base_url}/chat/completions",
            {
                "model": config.openai_model,
                "messages": [{"role": "user", "content": "ping"}],
                "temperature": 0,
                "max_tokens": 8,
            },
        ),
    ]

    headers = {}
    if config.openai_api_key:
        headers["Authorization"] = f"Bearer {config.openai_api_key}"

    for label, method, url, payload in checks:
        print(f"\ncheck={label}")
        print(f"url={url}")
        try:
            if method == "GET":
                response = client.get(url, headers=headers)
            else:
                response = client.post(url, headers={**headers, "Content-Type": "application/json"}, json=payload)
        except Exception as exc:
            print("status=ERROR")
            print(f"error_type={exc.__class__.__name__}")
            print(f"error={exc}")
            continue

        content_type = response.headers.get("content-type", "")
        preview = response.text[:300].replace("\r", " ").replace("\n", " ")
        print(f"status={response.status_code}")
        print(f"content_type={content_type}")
        print(f"body_preview={preview}")

        if label == "POST chat" and "application/json" in content_type:
            try:
                data = response.json()
                print("json_keys=" + ",".join(data.keys()) if isinstance(data, dict) else "json_type=list")
                if isinstance(data, dict) and "choices" in data:
                    print("chat_compatible=True")
            except json.JSONDecodeError:
                print("json_parse=FAILED")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
