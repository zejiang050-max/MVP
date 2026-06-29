from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
DB_PATH = DATA_DIR / "docnode_assistant.sqlite3"


@dataclass(frozen=True)
class SavedExtraction:
    id: int
    created_at: str
    title: str
    query: str
    mode: str
    document_count: int
    node_count: int
    documents: list[dict[str, Any]]
    result: dict[str, Any]


@dataclass(frozen=True)
class SavedDocument:
    id: int
    created_at: str
    owner_username: str
    title: str
    filename: str
    file_type: str
    file_size: str
    segment_count: int
    segments: list[dict[str, str]]
    warnings: list[str]


@dataclass(frozen=True)
class BatchJob:
    id: int
    created_at: str
    updated_at: str
    title: str
    template_id: str
    template_name: str
    template_version: str
    status: str
    total_count: int
    completed_count: int
    failed_count: int
    review_count: int


@dataclass(frozen=True)
class BatchItem:
    id: int
    job_id: int
    created_at: str
    updated_at: str
    source_filename: str
    template_id: str
    template_name: str
    template_version: str
    file_type: str
    processing_status: str
    review_status: str
    validation_status: str
    validation_issue_count: int
    mode: str
    error_message: str
    documents: list[dict[str, Any]]
    result: dict[str, Any]
    segments: list[dict[str, str]]
    processing_seconds: float = 0.0
    error_category: str = ""


@dataclass(frozen=True)
class PilotFeedback:
    id: int
    created_at: str
    username: str
    document_id: str
    extraction_id: str
    batch_job_id: str
    template_name: str
    template_version: str
    usefulness: str
    saved_minutes: int
    issue_type: str
    comment: str


def init_db(db_path: Path = DB_PATH) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db_path)) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS saved_extractions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                title TEXT NOT NULL,
                query TEXT NOT NULL,
                mode TEXT NOT NULL,
                document_count INTEGER NOT NULL,
                node_count INTEGER NOT NULL,
                documents_json TEXT NOT NULL,
                result_json TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS saved_documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                title TEXT NOT NULL,
                filename TEXT NOT NULL,
                file_type TEXT NOT NULL,
                file_size TEXT NOT NULL,
                segment_count INTEGER NOT NULL,
                segments_json TEXT NOT NULL,
                warnings_json TEXT NOT NULL
            )
            """
        )
        _ensure_column(connection, "saved_documents", "owner_username", "TEXT NOT NULL DEFAULT 'admin'")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS batch_jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                title TEXT NOT NULL,
                template_id TEXT NOT NULL,
                template_name TEXT NOT NULL,
                status TEXT NOT NULL,
                total_count INTEGER NOT NULL,
                completed_count INTEGER NOT NULL,
                failed_count INTEGER NOT NULL,
                review_count INTEGER NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS batch_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                source_filename TEXT NOT NULL,
                template_id TEXT NOT NULL,
                template_name TEXT NOT NULL,
                file_type TEXT NOT NULL,
                processing_status TEXT NOT NULL,
                review_status TEXT NOT NULL,
                validation_status TEXT NOT NULL,
                validation_issue_count INTEGER NOT NULL,
                mode TEXT NOT NULL,
                error_message TEXT NOT NULL,
                documents_json TEXT NOT NULL,
                result_json TEXT NOT NULL,
                segments_json TEXT NOT NULL,
                FOREIGN KEY(job_id) REFERENCES batch_jobs(id) ON DELETE CASCADE
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS pilot_feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                username TEXT NOT NULL,
                document_id TEXT NOT NULL,
                extraction_id TEXT NOT NULL,
                batch_job_id TEXT NOT NULL,
                template_name TEXT NOT NULL,
                template_version TEXT NOT NULL,
                usefulness TEXT NOT NULL,
                saved_minutes INTEGER NOT NULL,
                issue_type TEXT NOT NULL,
                comment TEXT NOT NULL
            )
            """
        )
        _ensure_column(connection, "batch_jobs", "template_version", "TEXT NOT NULL DEFAULT 'v1'")
        _ensure_column(connection, "batch_items", "template_version", "TEXT NOT NULL DEFAULT 'v1'")
        _ensure_column(connection, "batch_items", "processing_seconds", "REAL NOT NULL DEFAULT 0")
        _ensure_column(connection, "batch_items", "error_category", "TEXT NOT NULL DEFAULT ''")
        connection.commit()


def save_extraction(
    *,
    title: str,
    query: str,
    mode: str,
    documents: list[dict[str, Any]],
    result: dict[str, Any],
    db_path: Path = DB_PATH,
) -> int:
    init_db(db_path)
    created_at = datetime.now().isoformat(timespec="seconds")
    node_count = len(result.get("nodes", [])) if isinstance(result, dict) else 0
    with closing(sqlite3.connect(db_path)) as connection:
        cursor = connection.execute(
            """
            INSERT INTO saved_extractions (
                created_at,
                title,
                query,
                mode,
                document_count,
                node_count,
                documents_json,
                result_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                created_at,
                title,
                query,
                mode,
                len(documents),
                node_count,
                json.dumps(documents, ensure_ascii=False),
                json.dumps(result, ensure_ascii=False),
            ),
        )
        connection.commit()
        return int(cursor.lastrowid)


def save_recognized_document(
    *,
    title: str,
    filename: str,
    file_type: str,
    file_size: str,
    segments: list[dict[str, str]],
    warnings: list[str] | None = None,
    owner_username: str = "admin",
    db_path: Path = DB_PATH,
) -> int:
    init_db(db_path)
    created_at = datetime.now().isoformat(timespec="seconds")
    clean_title = title.strip() or filename
    clean_owner = owner_username.strip() or "admin"
    normalized_segments = _normalize_segments(segments)
    normalized_warnings = [str(warning) for warning in (warnings or []) if str(warning).strip()]
    with closing(sqlite3.connect(db_path)) as connection:
        cursor = connection.execute(
            """
            INSERT INTO saved_documents (
                created_at,
                owner_username,
                title,
                filename,
                file_type,
                file_size,
                segment_count,
                segments_json,
                warnings_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                created_at,
                clean_owner,
                clean_title,
                filename,
                file_type,
                file_size,
                len(normalized_segments),
                json.dumps(normalized_segments, ensure_ascii=False),
                json.dumps(normalized_warnings, ensure_ascii=False),
            ),
        )
        connection.commit()
        return int(cursor.lastrowid)


def create_batch_job(
    *,
    title: str,
    template_id: str,
    template_name: str,
    template_version: str = "v1",
    total_count: int,
    status: str = "待处理",
    db_path: Path = DB_PATH,
) -> int:
    init_db(db_path)
    now = datetime.now().isoformat(timespec="seconds")
    with closing(sqlite3.connect(db_path)) as connection:
        cursor = connection.execute(
            """
            INSERT INTO batch_jobs (
                created_at, updated_at, title, template_id, template_name, template_version, status,
                total_count, completed_count, failed_count, review_count
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0)
            """,
            (
                now,
                now,
                title.strip() or "批量抽取任务",
                template_id,
                template_name,
                template_version or "v1",
                status,
                total_count,
            ),
        )
        connection.commit()
        return int(cursor.lastrowid)


def save_batch_item(
    *,
    job_id: int,
    source_filename: str,
    template_id: str,
    template_name: str,
    template_version: str = "v1",
    file_type: str,
    processing_status: str,
    review_status: str,
    validation_status: str,
    validation_issue_count: int,
    mode: str,
    error_message: str = "",
    processing_seconds: float = 0.0,
    error_category: str = "",
    documents: list[dict[str, Any]] | None = None,
    result: dict[str, Any] | None = None,
    segments: list[dict[str, str]] | None = None,
    db_path: Path = DB_PATH,
) -> int:
    init_db(db_path)
    now = datetime.now().isoformat(timespec="seconds")
    result_payload = result or {"nodes": []}
    if isinstance(result_payload, dict):
        result_payload.setdefault("template_version", template_version or "v1")
    with closing(sqlite3.connect(db_path)) as connection:
        cursor = connection.execute(
            """
            INSERT INTO batch_items (
                job_id, created_at, updated_at, source_filename, template_id, template_name, template_version,
                file_type, processing_status, review_status, validation_status,
                validation_issue_count, mode, error_message, processing_seconds, error_category,
                documents_json, result_json, segments_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                now,
                now,
                source_filename,
                template_id,
                template_name,
                template_version or "v1",
                file_type,
                processing_status,
                review_status,
                validation_status,
                validation_issue_count,
                mode,
                error_message,
                max(0.0, float(processing_seconds or 0.0)),
                error_category,
                json.dumps(documents or [], ensure_ascii=False),
                json.dumps(result_payload, ensure_ascii=False),
                json.dumps(_normalize_segments(segments or []), ensure_ascii=False),
            ),
        )
        connection.commit()
        return int(cursor.lastrowid)


def update_batch_item(
    item_id: int,
    *,
    processing_status: str,
    review_status: str,
    validation_status: str,
    validation_issue_count: int,
    mode: str,
    error_message: str,
    documents: list[dict[str, Any]],
    result: dict[str, Any],
    segments: list[dict[str, str]],
    processing_seconds: float = 0.0,
    error_category: str = "",
    template_version: str = "v1",
    db_path: Path = DB_PATH,
) -> bool:
    init_db(db_path)
    now = datetime.now().isoformat(timespec="seconds")
    if isinstance(result, dict):
        result.setdefault("template_version", template_version or "v1")
    with closing(sqlite3.connect(db_path)) as connection:
        cursor = connection.execute(
            """
            UPDATE batch_items
            SET updated_at = ?,
                template_version = ?,
                processing_status = ?,
                review_status = ?,
                validation_status = ?,
                validation_issue_count = ?,
                mode = ?,
                error_message = ?,
                processing_seconds = ?,
                error_category = ?,
                documents_json = ?,
                result_json = ?,
                segments_json = ?
            WHERE id = ?
            """,
            (
                now,
                template_version or "v1",
                processing_status,
                review_status,
                validation_status,
                validation_issue_count,
                mode,
                error_message,
                max(0.0, float(processing_seconds or 0.0)),
                error_category,
                json.dumps(documents, ensure_ascii=False),
                json.dumps(result, ensure_ascii=False),
                json.dumps(_normalize_segments(segments), ensure_ascii=False),
                item_id,
            ),
        )
        connection.commit()
        return cursor.rowcount > 0


def list_saved_extractions(
    limit: int = 20,
    db_path: Path = DB_PATH,
    search: str = "",
) -> list[SavedExtraction]:
    init_db(db_path)
    search_term = search.strip().lower()
    where_sql = ""
    params: list[Any] = []
    if search_term:
        pattern = _search_like_pattern(search_term)
        where_sql = """
            WHERE lower(title) LIKE ? ESCAPE '\\'
               OR lower(query) LIKE ? ESCAPE '\\'
               OR lower(mode) LIKE ? ESCAPE '\\'
               OR lower(documents_json) LIKE ? ESCAPE '\\'
               OR lower(result_json) LIKE ? ESCAPE '\\'
            """
        params.extend([pattern] * 5)

    with closing(sqlite3.connect(db_path)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            f"""
            SELECT *
            FROM saved_extractions
            {where_sql}
            ORDER BY id DESC
            LIMIT ?
            """,
            (*params, limit),
        ).fetchall()
    return [_row_to_saved_extraction(row) for row in rows]


def list_saved_documents(
    limit: int = 50,
    db_path: Path = DB_PATH,
    search: str = "",
    owner_username: str = "",
) -> list[SavedDocument]:
    init_db(db_path)
    search_term = search.strip().lower()
    where_parts: list[str] = []
    params: list[Any] = []
    if owner_username.strip():
        where_parts.append("owner_username = ?")
        params.append(owner_username.strip())
    if search_term:
        pattern = _search_like_pattern(search_term)
        where_parts.append(
            """
            (
               lower(title) LIKE ? ESCAPE '\\'
               OR lower(filename) LIKE ? ESCAPE '\\'
               OR lower(file_type) LIKE ? ESCAPE '\\'
               OR lower(segments_json) LIKE ? ESCAPE '\\'
               OR lower(warnings_json) LIKE ? ESCAPE '\\'
            )
            """
        )
        params.extend([pattern] * 5)
    where_sql = f"WHERE {' AND '.join(where_parts)}" if where_parts else ""

    with closing(sqlite3.connect(db_path)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            f"""
            SELECT *
            FROM saved_documents
            {where_sql}
            ORDER BY id DESC
            LIMIT ?
            """,
            (*params, limit),
        ).fetchall()
    return [_row_to_saved_document(row) for row in rows]


def list_batch_jobs(limit: int = 20, db_path: Path = DB_PATH) -> list[BatchJob]:
    init_db(db_path)
    with closing(sqlite3.connect(db_path)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """
            SELECT *
            FROM batch_jobs
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [_row_to_batch_job(row) for row in rows]


def get_batch_job(job_id: int, db_path: Path = DB_PATH) -> BatchJob | None:
    init_db(db_path)
    with closing(sqlite3.connect(db_path)) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute("SELECT * FROM batch_jobs WHERE id = ?", (job_id,)).fetchone()
    if row is None:
        return None
    return _row_to_batch_job(row)


def update_batch_job_counts(job_id: int, db_path: Path = DB_PATH) -> bool:
    init_db(db_path)
    now = datetime.now().isoformat(timespec="seconds")
    with closing(sqlite3.connect(db_path)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            "SELECT processing_status FROM batch_items WHERE job_id = ?",
            (job_id,),
        ).fetchall()
        total_count = len(rows)
        completed_count = sum(1 for row in rows if row["processing_status"] == "已完成")
        failed_count = sum(1 for row in rows if row["processing_status"] == "失败")
        review_count = sum(1 for row in rows if row["processing_status"] == "需复核")
        if failed_count:
            status = "失败" if failed_count == total_count else "需复核"
        elif review_count:
            status = "需复核"
        elif completed_count == total_count and total_count > 0:
            status = "已完成"
        else:
            status = "处理中"
        cursor = connection.execute(
            """
            UPDATE batch_jobs
            SET updated_at = ?, status = ?, total_count = ?, completed_count = ?, failed_count = ?, review_count = ?
            WHERE id = ?
            """,
            (now, status, total_count, completed_count, failed_count, review_count, job_id),
        )
        connection.commit()
        return cursor.rowcount > 0


def list_batch_items(
    *,
    job_id: int | None = None,
    limit: int = 100,
    search: str = "",
    template_id: str = "",
    template_name: str = "",
    template_version: str = "",
    review_status: str = "",
    validation_status: str = "",
    start_date: str = "",
    end_date: str = "",
    db_path: Path = DB_PATH,
) -> list[BatchItem]:
    init_db(db_path)
    where_parts: list[str] = []
    params: list[Any] = []
    if job_id is not None:
        where_parts.append("job_id = ?")
        params.append(job_id)
    if search.strip():
        where_parts.append("lower(source_filename) LIKE ? ESCAPE '\\'")
        params.append(_search_like_pattern(search.strip().lower()))
    if template_id.strip():
        where_parts.append("template_id = ?")
        params.append(template_id.strip())
    if template_name.strip():
        where_parts.append("template_name = ?")
        params.append(template_name.strip())
    if template_version.strip():
        where_parts.append("template_version = ?")
        params.append(template_version.strip())
    if review_status.strip():
        where_parts.append("review_status = ?")
        params.append(review_status.strip())
    if validation_status.strip():
        where_parts.append("validation_status = ?")
        params.append(validation_status.strip())
    if start_date.strip():
        where_parts.append("created_at >= ?")
        params.append(_start_datetime_filter(start_date))
    if end_date.strip():
        where_parts.append("created_at <= ?")
        params.append(_end_datetime_filter(end_date))

    where_sql = f"WHERE {' AND '.join(where_parts)}" if where_parts else ""
    with closing(sqlite3.connect(db_path)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            f"""
            SELECT *
            FROM batch_items
            {where_sql}
            ORDER BY id DESC
            LIMIT ?
            """,
            (*params, limit),
        ).fetchall()
    return [_row_to_batch_item(row) for row in rows]


def get_batch_item(item_id: int, db_path: Path = DB_PATH) -> BatchItem | None:
    init_db(db_path)
    with closing(sqlite3.connect(db_path)) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute("SELECT * FROM batch_items WHERE id = ?", (item_id,)).fetchone()
    if row is None:
        return None
    return _row_to_batch_item(row)


def delete_batch_item(item_id: int, db_path: Path = DB_PATH) -> bool:
    init_db(db_path)
    with closing(sqlite3.connect(db_path)) as connection:
        row = connection.execute("SELECT job_id FROM batch_items WHERE id = ?", (item_id,)).fetchone()
        cursor = connection.execute("DELETE FROM batch_items WHERE id = ?", (item_id,))
        connection.commit()
        deleted = cursor.rowcount > 0
    if deleted and row is not None:
        update_batch_job_counts(int(row[0]), db_path=db_path)
    return deleted


def get_saved_extraction(saved_id: int, db_path: Path = DB_PATH) -> SavedExtraction | None:
    init_db(db_path)
    with closing(sqlite3.connect(db_path)) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            "SELECT * FROM saved_extractions WHERE id = ?",
            (saved_id,),
        ).fetchone()
    if row is None:
        return None
    return _row_to_saved_extraction(row)


def get_saved_document(saved_id: int, db_path: Path = DB_PATH, owner_username: str = "") -> SavedDocument | None:
    init_db(db_path)
    where_sql = "id = ?"
    params: list[Any] = [saved_id]
    if owner_username.strip():
        where_sql += " AND owner_username = ?"
        params.append(owner_username.strip())
    with closing(sqlite3.connect(db_path)) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            f"SELECT * FROM saved_documents WHERE {where_sql}",
            params,
        ).fetchone()
    if row is None:
        return None
    return _row_to_saved_document(row)


def rename_saved_extraction(saved_id: int, title: str, db_path: Path = DB_PATH) -> bool:
    clean_title = title.strip()
    if not clean_title:
        return False

    init_db(db_path)
    with closing(sqlite3.connect(db_path)) as connection:
        cursor = connection.execute(
            "UPDATE saved_extractions SET title = ? WHERE id = ?",
            (clean_title, saved_id),
        )
        connection.commit()
        return cursor.rowcount > 0


def rename_saved_document(saved_id: int, title: str, db_path: Path = DB_PATH, owner_username: str = "") -> bool:
    clean_title = title.strip()
    if not clean_title:
        return False

    init_db(db_path)
    where_sql = "id = ?"
    params: list[Any] = [clean_title, saved_id]
    if owner_username.strip():
        where_sql += " AND owner_username = ?"
        params.append(owner_username.strip())
    with closing(sqlite3.connect(db_path)) as connection:
        cursor = connection.execute(
            f"UPDATE saved_documents SET title = ? WHERE {where_sql}",
            params,
        )
        connection.commit()
        return cursor.rowcount > 0


def delete_saved_extraction(saved_id: int, db_path: Path = DB_PATH) -> bool:
    init_db(db_path)
    with closing(sqlite3.connect(db_path)) as connection:
        cursor = connection.execute(
            "DELETE FROM saved_extractions WHERE id = ?",
            (saved_id,),
        )
        connection.commit()
        return cursor.rowcount > 0


def delete_saved_document(saved_id: int, db_path: Path = DB_PATH, owner_username: str = "") -> bool:
    init_db(db_path)
    where_sql = "id = ?"
    params: list[Any] = [saved_id]
    if owner_username.strip():
        where_sql += " AND owner_username = ?"
        params.append(owner_username.strip())
    with closing(sqlite3.connect(db_path)) as connection:
        cursor = connection.execute(
            f"DELETE FROM saved_documents WHERE {where_sql}",
            params,
        )
        connection.commit()
        return cursor.rowcount > 0


def save_pilot_feedback(
    *,
    username: str,
    document_id: str | int = "",
    extraction_id: str | int = "",
    batch_job_id: str | int = "",
    template_name: str = "",
    template_version: str = "v1",
    usefulness: str,
    saved_minutes: int,
    issue_type: str,
    comment: str = "",
    db_path: Path = DB_PATH,
) -> int:
    init_db(db_path)
    now = datetime.now().isoformat(timespec="seconds")
    with closing(sqlite3.connect(db_path)) as connection:
        cursor = connection.execute(
            """
            INSERT INTO pilot_feedback (
                created_at, username, document_id, extraction_id, batch_job_id,
                template_name, template_version, usefulness, saved_minutes, issue_type, comment
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                now,
                str(username or ""),
                str(document_id or ""),
                str(extraction_id or ""),
                str(batch_job_id or ""),
                template_name or "",
                template_version or "v1",
                usefulness,
                max(0, int(saved_minutes or 0)),
                issue_type,
                comment,
            ),
        )
        connection.commit()
        return int(cursor.lastrowid)


def list_pilot_feedback(
    limit: int = 500,
    db_path: Path = DB_PATH,
    start_date: str = "",
    end_date: str = "",
    template_name: str = "",
    template_version: str = "",
    username: str = "",
    issue_type: str = "",
) -> list[PilotFeedback]:
    init_db(db_path)
    where_parts: list[str] = []
    params: list[Any] = []
    if start_date.strip():
        where_parts.append("created_at >= ?")
        params.append(_start_datetime_filter(start_date))
    if end_date.strip():
        where_parts.append("created_at <= ?")
        params.append(_end_datetime_filter(end_date))
    if template_name.strip():
        where_parts.append("template_name = ?")
        params.append(template_name.strip())
    if template_version.strip():
        where_parts.append("template_version = ?")
        params.append(template_version.strip())
    if username.strip():
        where_parts.append("username = ?")
        params.append(username.strip())
    if issue_type.strip():
        where_parts.append("issue_type = ?")
        params.append(issue_type.strip())
    where_sql = f"WHERE {' AND '.join(where_parts)}" if where_parts else ""
    with closing(sqlite3.connect(db_path)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            f"""
            SELECT *
            FROM pilot_feedback
            {where_sql}
            ORDER BY id DESC
            LIMIT ?
            """,
            (*params, limit),
        ).fetchall()
    return [_row_to_pilot_feedback(row) for row in rows]


def _ensure_column(connection: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    rows = connection.execute(f"PRAGMA table_info({table})").fetchall()
    existing = {str(row[1]) for row in rows}
    if column not in existing:
        connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def _search_like_pattern(search_term: str) -> str:
    escaped = search_term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _start_datetime_filter(value: str) -> str:
    text = value.strip()
    return f"{text}T00:00:00" if len(text) == 10 else text


def _end_datetime_filter(value: str) -> str:
    text = value.strip()
    return f"{text}T23:59:59" if len(text) == 10 else text


def _normalize_segments(segments: list[dict[str, str]]) -> list[dict[str, str]]:
    normalized: list[dict[str, str]] = []
    for segment in segments:
        if not isinstance(segment, dict):
            continue
        text = str(segment.get("text", ""))
        location = str(segment.get("location", ""))
        if not text.strip():
            continue
        normalized.append({"text": text, "location": location})
    return normalized


def _row_to_saved_extraction(row: sqlite3.Row) -> SavedExtraction:
    return SavedExtraction(
        id=int(row["id"]),
        created_at=str(row["created_at"]),
        title=str(row["title"]),
        query=str(row["query"]),
        mode=str(row["mode"]),
        document_count=int(row["document_count"]),
        node_count=int(row["node_count"]),
        documents=json.loads(row["documents_json"]),
        result=json.loads(row["result_json"]),
    )


def _row_to_batch_job(row: sqlite3.Row) -> BatchJob:
    return BatchJob(
        id=int(row["id"]),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
        title=str(row["title"]),
        template_id=str(row["template_id"]),
        template_name=str(row["template_name"]),
        template_version=str(row["template_version"] or "v1"),
        status=str(row["status"]),
        total_count=int(row["total_count"]),
        completed_count=int(row["completed_count"]),
        failed_count=int(row["failed_count"]),
        review_count=int(row["review_count"]),
    )


def _row_to_batch_item(row: sqlite3.Row) -> BatchItem:
    result = json.loads(row["result_json"])
    if isinstance(result, dict):
        result["nodes"] = [_normalize_result_record(record) for record in result.get("nodes", [])]
    return BatchItem(
        id=int(row["id"]),
        job_id=int(row["job_id"]),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
        source_filename=str(row["source_filename"]),
        template_id=str(row["template_id"]),
        template_name=str(row["template_name"]),
        template_version=str(row["template_version"] or result.get("template_version") or "v1"),
        file_type=str(row["file_type"]),
        processing_status=str(row["processing_status"]),
        review_status=str(row["review_status"]),
        validation_status=str(row["validation_status"]),
        validation_issue_count=int(row["validation_issue_count"]),
        mode=str(row["mode"]),
        error_message=str(row["error_message"]),
        processing_seconds=float(row["processing_seconds"] or 0.0),
        error_category=str(row["error_category"] or ""),
        documents=json.loads(row["documents_json"]),
        result=result,
        segments=json.loads(row["segments_json"]),
    )


def _row_to_saved_document(row: sqlite3.Row) -> SavedDocument:
    return SavedDocument(
        id=int(row["id"]),
        created_at=str(row["created_at"]),
        owner_username=str(row["owner_username"]),
        title=str(row["title"]),
        filename=str(row["filename"]),
        file_type=str(row["file_type"]),
        file_size=str(row["file_size"]),
        segment_count=int(row["segment_count"]),
        segments=json.loads(row["segments_json"]),
        warnings=json.loads(row["warnings_json"]),
    )


def _row_to_pilot_feedback(row: sqlite3.Row) -> PilotFeedback:
    return PilotFeedback(
        id=int(row["id"]),
        created_at=str(row["created_at"]),
        username=str(row["username"]),
        document_id=str(row["document_id"]),
        extraction_id=str(row["extraction_id"]),
        batch_job_id=str(row["batch_job_id"]),
        template_name=str(row["template_name"]),
        template_version=str(row["template_version"] or "v1"),
        usefulness=str(row["usefulness"]),
        saved_minutes=int(row["saved_minutes"]),
        issue_type=str(row["issue_type"]),
        comment=str(row["comment"]),
    )


def _normalize_result_record(record: Any) -> dict[str, Any]:
    if not isinstance(record, dict):
        record = {}
    return {
        "name": str(record.get("name") or "未命名节点"),
        "value": str(record.get("value") or "未找到"),
        "evidence": str(record.get("evidence") or "未找到"),
        "location": str(record.get("location") or "未定位"),
        "confidence": str(record.get("confidence") or "低"),
        "review_status": str(record.get("review_status") or "待复核"),
        "normalized_value": str(record.get("normalized_value") or ""),
        "validation_status": str(record.get("validation_status") or ""),
        "validation_message": str(record.get("validation_message") or ""),
        "evidence_status": str(record.get("evidence_status") or ""),
        "evidence_context": str(record.get("evidence_context") or ""),
    }
