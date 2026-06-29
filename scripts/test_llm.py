from __future__ import annotations

import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.docnode_assistant.config import load_config
from src.docnode_assistant.llm_client import (
    describe_openai_error,
    extract_chat_content,
    looks_like_html,
    summarize_exception_chain,
)


def main() -> int:
    config = load_config()
    print(f"env_file={config.env_file}")
    print(f"key_configured={bool(config.openai_api_key)}")
    print(f"key_len={len(config.openai_api_key)}")
    print(f"model={config.openai_model}")
    print(f"base_url={config.openai_base_url or 'https://api.openai.com/v1'}")
    print(f"timeout_seconds={config.llm_timeout_seconds:g}")

    if not config.openai_api_key:
        print("result=FAILED")
        print("reason=OPENAI_API_KEY is empty")
        return 1

    try:
        from openai import OpenAI
    except ImportError:
        print("result=FAILED")
        print("reason=openai package is not installed")
        return 1

    client_kwargs = {"api_key": config.openai_api_key}
    if config.openai_base_url:
        client_kwargs["base_url"] = config.openai_base_url
    client = OpenAI(**client_kwargs, timeout=config.llm_timeout_seconds, max_retries=0)

    try:
        print("sending_request=True", flush=True)
        response = client.chat.completions.create(
            model=config.openai_model,
            messages=[
                {"role": "system", "content": "Reply with OK only."},
                {"role": "user", "content": "ping"},
            ],
            temperature=0,
            max_tokens=8,
        )
    except Exception as exc:
        print("result=FAILED")
        print(f"error_type={exc.__class__.__name__}")
        print(f"reason={describe_openai_error(exc, config)}")
        print(f"error_chain={summarize_exception_chain(exc)}")
        return 1

    content = extract_chat_content(response)
    if looks_like_html(content):
        print("result=FAILED")
        print("reason=The endpoint returned HTML, not an OpenAI-compatible chat response.")
        print("hint=Set OPENAI_BASE_URL to the API endpoint, usually https://your-domain/v1")
        return 1

    print("result=OK")
    print(f"response={content.strip()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
