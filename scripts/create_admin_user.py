from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.docnode_assistant.auth import ensure_admin_user
from src.docnode_assistant.config import load_config


def main() -> int:
    config = load_config()
    status = ensure_admin_user(config.admin_username, config.admin_password)
    if status == "missing_admin_password":
        print("ADMIN_PASSWORD 未配置，无法初始化管理员账号。")
        return 1
    print(f"管理员初始化状态：{status}，账号：{config.admin_username}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

