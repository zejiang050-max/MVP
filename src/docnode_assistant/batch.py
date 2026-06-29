from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .models import REVIEW_STATUS_OPTIONS
from .templates import get_template
from .validators import VALIDATION_NOT_APPLICABLE, VALIDATION_PASSED


BATCH_STATUS_PENDING = "待处理"
BATCH_STATUS_PROCESSING = "处理中"
BATCH_STATUS_COMPLETED = "已完成"
BATCH_STATUS_FAILED = "失败"
BATCH_STATUS_REVIEW = "需复核"
FAILURE_PARSE = "文件解析失败"
FAILURE_OCR = "OCR 失败"
FAILURE_LLM = "LLM 调用失败"
FAILURE_VALIDATION = "字段校验失败"
FAILURE_UNKNOWN = "未知错误"
BATCH_STATUS_OPTIONS = (
    BATCH_STATUS_PENDING,
    BATCH_STATUS_PROCESSING,
    BATCH_STATUS_COMPLETED,
    BATCH_STATUS_FAILED,
    BATCH_STATUS_REVIEW,
)


@dataclass(frozen=True)
class BatchDocumentResult:
    filename: str
    template_id: str
    template_name: str
    processing_status: str
    records: list[dict[str, Any]] = field(default_factory=list)
    template_version: str = "v1"
    error_message: str = ""
    file_type: str = ""
    created_at: str = ""
    updated_at: str = ""
    mode: str = ""
    processing_seconds: float = 0.0
    error_category: str = ""


def template_field_names(template_id: str, records: list[dict[str, Any]] | None = None) -> list[str]:
    template = get_template(template_id)
    if template is not None:
        return list(template.fields)
    names: list[str] = []
    for record in records or []:
        name = str(record.get("name", ""))
        if name and name not in names:
            names.append(name)
    return names


def summarize_review_status(records: list[dict[str, Any]]) -> str:
    statuses = [str(record.get("review_status") or REVIEW_STATUS_OPTIONS[0]) for record in records]
    if not statuses:
        return REVIEW_STATUS_OPTIONS[0]
    if any(status == "需修改" for status in statuses):
        return "需修改"
    if any(status == "待复核" for status in statuses):
        return "待复核"
    if all(status == "不适用" for status in statuses):
        return "不适用"
    if all(status in {"已确认", "不适用"} for status in statuses):
        return "已确认"
    return "待复核"


def count_validation_issues(records: list[dict[str, Any]]) -> int:
    return sum(
        1
        for record in records
        if str(record.get("validation_status", "")) not in {VALIDATION_PASSED, VALIDATION_NOT_APPLICABLE}
    )


def validation_issue_summary(records: list[dict[str, Any]], limit: int = 3) -> str:
    counts: dict[str, int] = {}
    for record in records:
        status = str(record.get("validation_status", ""))
        if status == VALIDATION_PASSED:
            continue
        name = str(record.get("name") or "未命名字段")
        message = str(record.get("validation_message") or status or "需复核").strip()
        key = f"{name}：{message}" if message else name
        counts[key] = counts.get(key, 0) + 1
    top_items = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:limit]
    return "；".join(f"{key} ×{count}" if count > 1 else key for key, count in top_items)


def derive_processing_status(status: str, records: list[dict[str, Any]], error_message: str = "") -> str:
    if error_message:
        return BATCH_STATUS_FAILED
    if status == BATCH_STATUS_FAILED:
        return BATCH_STATUS_FAILED
    if any(str(record.get("validation_status", "")) != VALIDATION_PASSED for record in records):
        return BATCH_STATUS_REVIEW
    if any(str(record.get("review_status", "")) in {"待复核", "需修改"} for record in records):
        return BATCH_STATUS_REVIEW
    return BATCH_STATUS_COMPLETED


def preferred_field_value(record: dict[str, Any]) -> str:
    normalized = str(record.get("normalized_value") or "").strip()
    if normalized:
        return normalized
    return str(record.get("value") or "")


def build_ledger_rows(results: list[BatchDocumentResult]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for result in results:
        fields = template_field_names(result.template_id, result.records)
        row: dict[str, Any] = {
            "文件名": result.filename,
            "模板名称": result.template_name,
            "模板版本": result.template_version or "v1",
            "处理状态": result.processing_status,
            "复核状态": summarize_review_status(result.records),
            "校验问题数": count_validation_issues(result.records),
            "校验问题摘要": validation_issue_summary(result.records),
            "失败分类": result.error_category if result.processing_status == BATCH_STATUS_FAILED else "",
            "失败原因": result.error_message if result.processing_status == BATCH_STATUS_FAILED else "",
            "处理耗时(秒)": _round_seconds(result.processing_seconds),
        }
        records_by_name = {str(record.get("name", "")): record for record in result.records}
        for field_name in fields:
            row[field_name] = preferred_field_value(records_by_name.get(field_name, {}))
        rows.append(row)
    return rows


def build_detail_rows(results: list[BatchDocumentResult]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for result in results:
        for record in result.records:
            rows.append(
                {
                    "文件名": result.filename,
                    "模板名称": result.template_name,
                    "模板版本": result.template_version or "v1",
                    "字段名": record.get("name", ""),
                    "抽取值": record.get("value", ""),
                    "规范化值": record.get("normalized_value", ""),
                    "原文依据": record.get("evidence", ""),
                    "位置": record.get("location", ""),
                    "置信度": record.get("confidence", ""),
                    "校验状态": record.get("validation_status", ""),
                    "校验说明": record.get("validation_message", ""),
                    "evidence_status": record.get("evidence_status", ""),
                    "evidence_context": record.get("evidence_context", ""),
                    "复核状态": record.get("review_status", REVIEW_STATUS_OPTIONS[0]),
                    "失败分类": result.error_category if result.processing_status == BATCH_STATUS_FAILED else "",
                    "失败原因": result.error_message if result.processing_status == BATCH_STATUS_FAILED else "",
                    "处理耗时(秒)": _round_seconds(result.processing_seconds),
                }
            )
    return rows


def build_batch_summary(results: list[BatchDocumentResult]) -> dict[str, int]:
    summary = {status: 0 for status in BATCH_STATUS_OPTIONS}
    for result in results:
        status = result.processing_status if result.processing_status in summary else BATCH_STATUS_REVIEW
        summary[status] += 1
    return summary


def classify_failure(error_message: str, validation_issue_count: int = 0) -> str:
    text = str(error_message or "").lower()
    if not text:
        return ""
    if any(token in text for token in ("ocr", "tesseract", "easyocr", "paddleocr", "windows ocr", "图像识别", "文字识别")):
        return FAILURE_OCR
    if any(token in text for token in ("openai", "api", "token", "model", "llm", "timeout", "timed out", "rate limit", "429", "502", "503", "504", "模型")):
        return FAILURE_LLM
    if any(token in text for token in ("unsupported", "pdf", "docx", "decode", "parse", "读取", "解析", "文件类型", "无法读取")):
        return FAILURE_PARSE
    if validation_issue_count:
        return FAILURE_VALIDATION
    return FAILURE_UNKNOWN


def _round_seconds(value: float) -> float:
    return round(max(0.0, float(value or 0.0)), 2)
