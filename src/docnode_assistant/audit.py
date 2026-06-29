from __future__ import annotations

import csv
import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from io import StringIO
from pathlib import Path
from typing import Any

from .exporters import build_workbook_xlsx
from .storage import DB_PATH


@dataclass(frozen=True)
class AuditLog:
    id: int
    created_at: str
    username: str
    role: str
    action: str
    target_type: str
    target_id: str
    target_name: str
    status: str
    message: str
    metadata: dict[str, Any]


def init_audit_db(db_path: Path = DB_PATH) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db_path)) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                username TEXT NOT NULL,
                role TEXT NOT NULL,
                action TEXT NOT NULL,
                target_type TEXT NOT NULL,
                target_id TEXT NOT NULL,
                target_name TEXT NOT NULL,
                status TEXT NOT NULL,
                message TEXT NOT NULL,
                metadata_json TEXT NOT NULL
            )
            """
        )
        connection.commit()


def log_audit(
    *,
    username: str,
    role: str,
    action: str,
    target_type: str = "",
    target_id: str | int = "",
    target_name: str = "",
    status: str = "success",
    message: str = "",
    metadata: dict[str, Any] | None = None,
    db_path: Path = DB_PATH,
) -> int:
    init_audit_db(db_path)
    created_at = datetime.now().isoformat(timespec="seconds")
    with closing(sqlite3.connect(db_path)) as connection:
        cursor = connection.execute(
            """
            INSERT INTO audit_logs (
                created_at, username, role, action, target_type, target_id,
                target_name, status, message, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                created_at,
                username,
                role,
                action,
                target_type,
                str(target_id),
                target_name,
                status,
                message,
                json.dumps(metadata or {}, ensure_ascii=False),
            ),
        )
        connection.commit()
        return int(cursor.lastrowid)


def list_audit_logs(
    *,
    username_exact: str = "",
    username_search: str = "",
    action: str = "",
    status: str = "",
    limit: int = 200,
    db_path: Path = DB_PATH,
) -> list[AuditLog]:
    init_audit_db(db_path)
    where_parts: list[str] = []
    params: list[Any] = []
    if username_exact.strip():
        where_parts.append("username = ?")
        params.append(username_exact.strip())
    if username_search.strip():
        where_parts.append("lower(username) LIKE ? ESCAPE '\\'")
        params.append(_search_like_pattern(username_search.strip().lower()))
    if action.strip():
        where_parts.append("action = ?")
        params.append(action.strip())
    if status.strip():
        where_parts.append("status = ?")
        params.append(status.strip())
    where_sql = f"WHERE {' AND '.join(where_parts)}" if where_parts else ""
    with closing(sqlite3.connect(db_path)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            f"""
            SELECT *
            FROM audit_logs
            {where_sql}
            ORDER BY id DESC
            LIMIT ?
            """,
            (*params, limit),
        ).fetchall()
    return [_row_to_audit_log(row) for row in rows]


def audit_logs_to_rows(logs: list[AuditLog]) -> list[dict[str, object]]:
    return [
        {
            "id": log.id,
            "created_at": log.created_at,
            "username": log.username,
            "role": log.role,
            "action": log.action,
            "target_type": log.target_type,
            "target_id": log.target_id,
            "target_name": log.target_name,
            "status": log.status,
            "message": log.message,
            "metadata_json": json.dumps(log.metadata, ensure_ascii=False),
        }
        for log in logs
    ]


def export_audit_csv(logs: list[AuditLog]) -> str:
    output = StringIO()
    rows = audit_logs_to_rows(logs)
    fieldnames = list(rows[0].keys()) if rows else [
        "id",
        "created_at",
        "username",
        "role",
        "action",
        "target_type",
        "target_id",
        "target_name",
        "status",
        "message",
        "metadata_json",
    ]
    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


def export_audit_xlsx(logs: list[AuditLog]) -> bytes:
    return build_workbook_xlsx([("审计日志", audit_logs_to_rows(logs))])


def _row_to_audit_log(row: sqlite3.Row) -> AuditLog:
    return AuditLog(
        id=int(row["id"]),
        created_at=str(row["created_at"]),
        username=str(row["username"]),
        role=str(row["role"]),
        action=str(row["action"]),
        target_type=str(row["target_type"]),
        target_id=str(row["target_id"]),
        target_name=str(row["target_name"]),
        status=str(row["status"]),
        message=str(row["message"]),
        metadata=json.loads(row["metadata_json"]),
    )


def _search_like_pattern(search_term: str) -> str:
    escaped = search_term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"
