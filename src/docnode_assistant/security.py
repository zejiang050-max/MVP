from __future__ import annotations

import re
from dataclasses import dataclass


ROLE_ADMIN = "admin"
ROLE_REVIEWER = "reviewer"
ROLE_VIEWER = "viewer"
ROLES = (ROLE_ADMIN, ROLE_REVIEWER, ROLE_VIEWER)

PERMISSIONS: dict[str, set[str]] = {
    ROLE_ADMIN: {
        "upload",
        "extract",
        "view_history_all",
        "delete",
        "manage_users",
        "export",
        "view_audit",
        "modify_review",
        "retry",
    },
    ROLE_REVIEWER: {
        "upload",
        "extract",
        "view_history",
        "export",
        "modify_review",
        "retry",
    },
    ROLE_VIEWER: {
        "view_history",
        "view_evidence",
    },
}


@dataclass(frozen=True)
class UploadValidation:
    allowed: bool
    message: str = ""


def has_permission(role: str, permission: str) -> bool:
    return permission in PERMISSIONS.get(role, set())


def validate_upload_file(
    filename: str,
    size_bytes: int,
    *,
    max_file_size_mb: float,
    allowed_extensions: tuple[str, ...],
) -> UploadValidation:
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    normalized_extensions = tuple(item.lower().lstrip(".") for item in allowed_extensions)
    if extension not in normalized_extensions:
        return UploadValidation(False, f"文件类型 .{extension or 'unknown'} 不在允许范围内")
    max_bytes = int(max_file_size_mb * 1024 * 1024)
    if size_bytes > max_bytes:
        return UploadValidation(False, f"文件超过大小限制 {max_file_size_mb:g} MB")
    return UploadValidation(True)


def validate_batch_file_count(count: int, max_batch_files: int) -> UploadValidation:
    if count > max_batch_files:
        return UploadValidation(False, f"批量文件数量超过限制 {max_batch_files}")
    return UploadValidation(True)


def mask_secret(value: str, visible_prefix: int = 4, visible_suffix: int = 4) -> str:
    text = value or ""
    if not text:
        return ""
    if len(text) <= visible_prefix + visible_suffix:
        return "*" * len(text)
    return f"{text[:visible_prefix]}{'*' * 8}{text[-visible_suffix:]}"


def sanitize_error_message(message: str, secrets: list[str] | None = None) -> str:
    sanitized = str(message or "")
    for secret in secrets or []:
        if secret:
            sanitized = sanitized.replace(secret, mask_secret(secret))
    sanitized = re.sub(r"sk-[A-Za-z0-9_-]{12,}", "sk-********", sanitized)
    return sanitized


def safe_export_filename(filename: str, default: str = "export.xlsx") -> str:
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", filename or "")
    clean = clean.strip(" .")
    return clean or default

