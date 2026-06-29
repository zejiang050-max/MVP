from __future__ import annotations

import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.docnode_assistant.audit import log_audit
from src.docnode_assistant.config import load_config
from src.docnode_assistant.storage import DB_PATH, init_db


def main() -> int:
    config = load_config()
    init_db()
    cutoff = (datetime.now() - timedelta(days=config.data_retention_days)).isoformat(timespec="seconds")
    targets = {
        "saved_extractions": "created_at",
        "saved_documents": "created_at",
        "batch_items": "created_at",
        "batch_jobs": "created_at",
    }
    planned: dict[str, int] = {}
    deleted: dict[str, int] = {}
    failures: list[str] = []
    with closing(sqlite3.connect(DB_PATH)) as connection:
        for table, column in targets.items():
            try:
                planned[table] = int(
                    connection.execute(f"SELECT COUNT(*) FROM {table} WHERE {column} < ?", (cutoff,)).fetchone()[0]
                )
            except Exception as exc:
                planned[table] = 0
                failures.append(f"{table}: {exc}")
        print(f"DATA_RETENTION_DAYS={config.data_retention_days}")
        print(f"cutoff={cutoff}")
        print("清理范围：saved_extractions、saved_documents、batch_items、batch_jobs。")
        print("会删除保存记录中的识别文本和批量文本片段；不会删除 audit_logs、.env、logs/ 或 exports/ 文件。")
        print("将清理的记录数量：")
        for table, count in planned.items():
            print(f"- {table}: {count}")
        for table, column in targets.items():
            try:
                cursor = connection.execute(f"DELETE FROM {table} WHERE {column} < ?", (cutoff,))
                deleted[table] = cursor.rowcount
            except Exception as exc:
                deleted[table] = 0
                failures.append(f"{table}: {exc}")
        connection.commit()

    log_audit(
        username="system",
        role="system",
        action="cleanup_old_records",
        target_type="database",
        status="failed" if failures else "success",
        message=f"retention_days={config.data_retention_days}",
        metadata={"planned": planned, "deleted": deleted, "failures": failures},
    )
    print("实际清理数量：")
    for table, count in deleted.items():
        print(f"- {table}: {count}")
    print(f"是否有失败项：{'是' if failures else '否'}")
    for failure in failures:
        print(f"- {failure}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
