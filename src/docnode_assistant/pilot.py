from __future__ import annotations

from datetime import datetime
from typing import Any

from .batch import BATCH_STATUS_COMPLETED, BATCH_STATUS_FAILED
from .exporters import build_workbook_xlsx
from .models import REVIEW_STATUS_OPTIONS
from .storage import BatchItem, PilotFeedback
from .validators import (
    EVIDENCE_STATUS_HIT,
    EVIDENCE_STATUS_MISSING_FIELD,
    EVIDENCE_STATUS_NOT_APPLICABLE,
    EVIDENCE_STATUS_UNLOCATED,
    EVIDENCE_STATUS_VALUE_MISMATCH,
    VALIDATION_FORMAT_ERROR,
    VALIDATION_MISSING,
    VALIDATION_PASSED,
    VALIDATION_REVIEW,
    is_missing_value,
    is_not_applicable_value,
)


REVIEW_PENDING = REVIEW_STATUS_OPTIONS[0]
REVIEW_CONFIRMED = REVIEW_STATUS_OPTIONS[1]
REVIEW_NEEDS_CHANGE = REVIEW_STATUS_OPTIONS[2]
REVIEW_NOT_APPLICABLE = REVIEW_STATUS_OPTIONS[3]


def build_pilot_metrics(
    items: list[BatchItem],
    feedbacks: list[PilotFeedback] | None = None,
    *,
    start_date: str = "",
    end_date: str = "",
    template_name: str = "",
    template_version: str = "",
    username: str = "",
    issue_type: str = "",
) -> dict[str, Any]:
    feedbacks = feedbacks or []
    items, feedbacks = filter_pilot_data(
        items,
        feedbacks,
        start_date=start_date,
        end_date=end_date,
        template_name=template_name,
        template_version=template_version,
        username=username,
        issue_type=issue_type,
    )
    records = _all_records(items)
    total_fields = len(records)
    processed_docs = len(items)
    completed_docs = sum(1 for item in items if item.processing_status == BATCH_STATUS_COMPLETED)
    failed_docs = sum(1 for item in items if item.processing_status == BATCH_STATUS_FAILED)
    validation_counts = _count_by(records, "validation_status")
    review_counts = _count_by(records, "review_status", default=REVIEW_PENDING)
    evidence_total, evidence_hits = _evidence_counts(records)
    feedback_summary = build_feedback_summary(feedbacks)
    evidence_status_rows = evidence_status_distribution(records)
    overall = {
        "已处理文档数": processed_docs,
        "已完成抽取数": completed_docs,
        "失败文档数": failed_docs,
        "总反馈数": len(feedbacks),
        "平均节省时间": _round(_average_saved_minutes(feedbacks)),
        "有用占比": _rate(feedback_summary.get("有用", 0) + feedback_summary.get("Useful", 0), len(feedbacks)),
        "一般占比": _rate(feedback_summary.get("一般", 0) + feedback_summary.get("Average", 0), len(feedbacks)),
        "无用占比": _rate(feedback_summary.get("无用", 0) + feedback_summary.get("Not useful", 0), len(feedbacks)),
        "Top 问题类型": _format_top_counts(_top_counts([feedback.issue_type for feedback in feedbacks])),
        "人工修改最多的字段": _format_top_counts(_field_counts_by_review(records, REVIEW_NEEDS_CHANGE)),
        "evidence 定位失败最多的字段": _format_top_counts(_evidence_failure_field_counts(records)),
        "待复核结果数": review_counts.get(REVIEW_PENDING, 0),
        "已确认结果数": review_counts.get(REVIEW_CONFIRMED, 0),
        "需修改结果数": review_counts.get(REVIEW_NEEDS_CHANGE, 0),
        "不适用结果数": review_counts.get(REVIEW_NOT_APPLICABLE, 0),
        "平均每份文档字段数": _round(total_fields / processed_docs if processed_docs else 0),
        "平均处理耗时": _format_seconds(_average_processing_seconds(items)),
        "平均校验问题数": _round(
            sum(max(0, int(item.validation_issue_count)) for item in items) / processed_docs
            if processed_docs
            else 0
        ),
    }
    quality = {
        "字段通过率": _rate(validation_counts.get(VALIDATION_PASSED, 0), total_fields),
        "字段缺失率": _rate(validation_counts.get(VALIDATION_MISSING, 0), total_fields),
        "格式异常率": _rate(validation_counts.get(VALIDATION_FORMAT_ERROR, 0), total_fields),
        "evidence 可定位率": _rate(evidence_hits, evidence_total),
        "evidence 已定位数": _evidence_status_count(evidence_status_rows, EVIDENCE_STATUS_HIT),
        "evidence 未定位数": _evidence_status_count(evidence_status_rows, EVIDENCE_STATUS_UNLOCATED),
        "evidence 不一致数": _evidence_status_count(evidence_status_rows, EVIDENCE_STATUS_VALUE_MISMATCH),
        "人工确认率": _rate(review_counts.get(REVIEW_CONFIRMED, 0), total_fields),
        "人工修改率": _rate(review_counts.get(REVIEW_NEEDS_CHANGE, 0), total_fields),
    }
    return {
        "overall": overall,
        "quality": quality,
        "by_template": build_template_metrics(items, feedbacks),
        "template_version_comparison": build_template_version_comparison(items, feedbacks),
        "evidence_status_distribution": evidence_status_rows,
        "issue_type_rows": _count_rows(_top_counts([feedback.issue_type for feedback in feedbacks]), "问题类型"),
        "manual_change_fields": _count_rows(_field_counts_by_review(records, REVIEW_NEEDS_CHANGE), "字段名称"),
        "evidence_failure_fields": _count_rows(_evidence_failure_field_counts(records), "字段名称"),
        "feedback_rows": feedback_rows(feedbacks, items),
    }


def filter_pilot_data(
    items: list[BatchItem],
    feedbacks: list[PilotFeedback],
    *,
    start_date: str = "",
    end_date: str = "",
    template_name: str = "",
    template_version: str = "",
    username: str = "",
    issue_type: str = "",
) -> tuple[list[BatchItem], list[PilotFeedback]]:
    filtered_items = [
        item
        for item in items
        if _matches_date_range(item.created_at, start_date, end_date)
        and (not template_name or item.template_name == template_name)
        and (not template_version or (item.template_version or "v1") == template_version)
    ]
    filtered_feedbacks = [
        feedback
        for feedback in feedbacks
        if _matches_date_range(feedback.created_at, start_date, end_date)
        and (not template_name or feedback.template_name == template_name)
        and (not template_version or (feedback.template_version or "v1") == template_version)
        and (not username or feedback.username == username)
        and (not issue_type or feedback.issue_type == issue_type)
    ]
    return filtered_items, filtered_feedbacks


def build_template_metrics(
    items: list[BatchItem],
    feedbacks: list[PilotFeedback] | None = None,
) -> list[dict[str, Any]]:
    feedbacks = feedbacks or []
    groups: dict[tuple[str, str], list[BatchItem]] = {}
    for item in items:
        key = (item.template_name or "自定义", item.template_version or "v1")
        groups.setdefault(key, []).append(item)

    rows: list[dict[str, Any]] = []
    for (template_name, template_version), group_items in sorted(groups.items()):
        records = _all_records(group_items)
        total_fields = len(records)
        validation_counts = _count_by(records, "validation_status")
        evidence_total, evidence_hits = _evidence_counts(records)
        confidence_values = [_confidence_score(record.get("confidence", "")) for record in records]
        related_feedback = [
            feedback
            for feedback in feedbacks
            if feedback.template_name == template_name
            and (feedback.template_version or "v1") == template_version
        ]
        confirmed = sum(1 for record in records if str(record.get("review_status", REVIEW_PENDING)) == REVIEW_CONFIRMED)
        changed = sum(1 for record in records if str(record.get("review_status", REVIEW_PENDING)) == REVIEW_NEEDS_CHANGE)
        rows.append(
            {
                "模板名称": template_name,
                "模板版本": template_version,
                "文档数量": len(group_items),
                "字段总数": total_fields,
                "通过字段数": validation_counts.get(VALIDATION_PASSED, 0),
                "缺失字段数": validation_counts.get(VALIDATION_MISSING, 0),
                "需复核字段数": validation_counts.get(VALIDATION_REVIEW, 0),
                "平均置信度": _round(sum(confidence_values) / len(confidence_values) if confidence_values else 0),
                "evidence 命中率": _rate(evidence_hits, evidence_total),
                "通过率": _rate(validation_counts.get(VALIDATION_PASSED, 0), total_fields),
                "缺失率": _rate(validation_counts.get(VALIDATION_MISSING, 0), total_fields),
                "人工确认率": _rate(confirmed, total_fields),
                "人工修改率": _rate(changed, total_fields),
                "平均节省时间": _round(
                    sum(feedback.saved_minutes for feedback in related_feedback) / len(related_feedback)
                    if related_feedback
                    else 0
                ),
            }
        )
    return rows


def build_template_version_comparison(
    items: list[BatchItem],
    feedbacks: list[PilotFeedback] | None = None,
) -> list[dict[str, Any]]:
    return [
        {
            "模板名称": row.get("模板名称", ""),
            "模板版本": row.get("模板版本", "v1"),
            "文档数量": row.get("文档数量", 0),
            "字段通过率": row.get("通过率", "0.00%"),
            "缺失率": row.get("缺失率", "0.00%"),
            "evidence 命中率": row.get("evidence 命中率", "0.00%"),
            "人工修改率": row.get("人工修改率", "0.00%"),
            "平均节省时间": row.get("平均节省时间", 0),
        }
        for row in build_template_metrics(items, feedbacks)
    ]


def build_feedback_summary(feedbacks: list[PilotFeedback]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for feedback in feedbacks:
        key = feedback.usefulness or "未填写"
        counts[key] = counts.get(key, 0) + 1
    return counts


def evidence_status_distribution(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    counts = _evidence_status_counts(records)
    return _count_rows(counts, "evidence_status")


def feedback_rows(
    feedbacks: list[PilotFeedback],
    items: list[BatchItem] | None = None,
) -> list[dict[str, Any]]:
    filenames_by_id = {str(item.id): item.source_filename for item in items or []}
    return [
        {
            "时间": feedback.created_at,
            "用户": feedback.username,
            "文件名": filenames_by_id.get(str(feedback.document_id), feedback.document_id or feedback.extraction_id or ""),
            "模板名称": feedback.template_name,
            "模板版本": feedback.template_version or "v1",
            "是否有用": feedback.usefulness,
            "节省时间": feedback.saved_minutes,
            "问题类型": feedback.issue_type,
            "备注": feedback.comment,
        }
        for feedback in feedbacks
    ]


def build_pilot_report_xlsx(metrics: dict[str, Any]) -> bytes:
    overall_rows = [
        {"指标名称": key, "指标值": value}
        for key, value in {**metrics.get("overall", {}), **metrics.get("quality", {})}.items()
    ]
    template_rows = [
        {
            "模板名称": row.get("模板名称", ""),
            "模板版本": row.get("模板版本", "v1"),
            "文档数量": row.get("文档数量", 0),
            "字段总数": row.get("字段总数", 0),
            "通过率": row.get("通过率", "0.00%"),
            "缺失率": row.get("缺失率", "0.00%"),
            "evidence 命中率": row.get("evidence 命中率", "0.00%"),
            "人工确认率": row.get("人工确认率", "0.00%"),
            "人工修改率": row.get("人工修改率", "0.00%"),
            "平均节省时间": row.get("平均节省时间", 0),
        }
        for row in metrics.get("by_template", [])
    ]
    if not template_rows:
        template_rows = [
            {
                "模板名称": "",
                "模板版本": "",
                "文档数量": "",
                "字段总数": "",
                "通过率": "",
                "缺失率": "",
                "evidence 命中率": "",
                "人工确认率": "",
                "人工修改率": "",
                "平均节省时间": "",
            }
        ]
    feedback_detail_rows = metrics.get("feedback_rows", [])
    if not feedback_detail_rows:
        feedback_detail_rows = [
            {
                "时间": "",
                "用户": "",
                "文件名": "",
                "模板名称": "",
                "模板版本": "",
                "是否有用": "",
                "节省时间": "",
                "问题类型": "",
                "备注": "",
            }
        ]
    return build_workbook_xlsx(
        [
            ("总体指标", overall_rows),
            ("按模板统计", template_rows),
            ("用户反馈明细", feedback_detail_rows),
            ("模板版本比较", metrics.get("template_version_comparison", [])),
            ("Evidence状态分布", metrics.get("evidence_status_distribution", [])),
            ("Top问题类型", metrics.get("issue_type_rows", [])),
            ("人工修改字段", metrics.get("manual_change_fields", [])),
            ("Evidence失败字段", metrics.get("evidence_failure_fields", [])),
        ]
    )


def _all_records(items: list[BatchItem]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for item in items:
        if isinstance(item.result, dict):
            records.extend(record for record in item.result.get("nodes", []) if isinstance(record, dict))
    return records


def _count_by(records: list[dict[str, Any]], key: str, default: str = "") -> dict[str, int]:
    counts: dict[str, int] = {}
    for record in records:
        value = str(record.get(key) or default)
        counts[value] = counts.get(value, 0) + 1
    return counts


def _evidence_counts(records: list[dict[str, Any]]) -> tuple[int, int]:
    total = 0
    hits = 0
    for record in records:
        evidence = str(record.get("evidence") or "")
        if not evidence or evidence in {"未找到", "Not found", "not found"}:
            continue
        total += 1
        evidence_status = str(record.get("evidence_status") or "")
        if evidence_status:
            if evidence_status == EVIDENCE_STATUS_HIT:
                hits += 1
            continue
        message = str(record.get("validation_message") or "")
        if "未能在原文中定位证据" not in message:
            hits += 1
    return total, hits


def _average_processing_seconds(items: list[BatchItem]) -> float:
    values: list[float] = []
    for item in items:
        if getattr(item, "processing_seconds", 0):
            values.append(max(0.0, float(item.processing_seconds)))
            continue
        started = _parse_datetime(item.created_at)
        finished = _parse_datetime(item.updated_at)
        if started and finished and finished >= started:
            values.append((finished - started).total_seconds())
    return sum(values) / len(values) if values else 0.0


def _parse_datetime(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def _matches_date_range(value: str, start_date: str, end_date: str) -> bool:
    current = _parse_datetime(value)
    if current is None:
        return True
    start = _parse_filter_datetime(start_date, is_end=False)
    end = _parse_filter_datetime(end_date, is_end=True)
    if start and current < start:
        return False
    if end and current > end:
        return False
    return True


def _parse_filter_datetime(value: str, *, is_end: bool) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    if len(text) == 10:
        text = f"{text}T23:59:59" if is_end else f"{text}T00:00:00"
    return _parse_datetime(text)


def _confidence_score(value: object) -> float:
    text = str(value or "").strip().lower()
    if text in {"高", "high"}:
        return 1.0
    if text in {"中", "medium"}:
        return 0.6
    if text in {"低", "low"}:
        return 0.3
    try:
        number = float(text)
    except ValueError:
        return 0.0
    return max(0.0, min(1.0, number))


def _rate(numerator: int, denominator: int) -> str:
    if denominator <= 0:
        return "0.00%"
    return f"{numerator / denominator:.2%}"


def _round(value: float) -> float:
    return round(value, 2)


def _format_seconds(value: float) -> str:
    if value <= 0:
        return "0 秒"
    return f"{_round(value)} 秒"


def _average_saved_minutes(feedbacks: list[PilotFeedback]) -> float:
    return sum(feedback.saved_minutes for feedback in feedbacks) / len(feedbacks) if feedbacks else 0.0


def _top_counts(values: list[str], limit: int = 5) -> dict[str, int]:
    counts: dict[str, int] = {}
    for value in values:
        key = str(value or "").strip()
        if not key:
            continue
        counts[key] = counts.get(key, 0) + 1
    return dict(sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:limit])


def _format_top_counts(counts: dict[str, int]) -> str:
    if not counts:
        return ""
    return "；".join(f"{key}: {value}" for key, value in counts.items())


def _count_rows(counts: dict[str, int], label: str) -> list[dict[str, Any]]:
    return [{label: key, "数量": value} for key, value in counts.items()]


def _field_counts_by_review(records: list[dict[str, Any]], review_status: str) -> dict[str, int]:
    return _top_counts(
        [
            str(record.get("name") or "")
            for record in records
            if str(record.get("review_status", REVIEW_PENDING)) == review_status
        ]
    )


def _evidence_failure_field_counts(records: list[dict[str, Any]]) -> dict[str, int]:
    field_names: list[str] = []
    for record in records:
        status = _record_evidence_status(record)
        message = str(record.get("validation_message") or "")
        if status in {EVIDENCE_STATUS_UNLOCATED, EVIDENCE_STATUS_VALUE_MISMATCH} or "未能在原文中定位证据" in message:
            field_names.append(str(record.get("name") or ""))
    return _top_counts(field_names)


def _evidence_status_counts(records: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for record in records:
        status = _record_evidence_status(record)
        counts[status] = counts.get(status, 0) + 1
    return dict(sorted(counts.items(), key=lambda item: (-item[1], item[0])))


def _record_evidence_status(record: dict[str, Any]) -> str:
    status = str(record.get("evidence_status") or "").strip()
    if status:
        return status
    value = str(record.get("value") or "")
    evidence = str(record.get("evidence") or "")
    review_status = str(record.get("review_status") or "")
    if review_status == REVIEW_NOT_APPLICABLE or is_not_applicable_value(value) or is_not_applicable_value(evidence):
        return EVIDENCE_STATUS_NOT_APPLICABLE
    if is_missing_value(value):
        return EVIDENCE_STATUS_MISSING_FIELD
    if is_missing_value(evidence):
        return EVIDENCE_STATUS_UNLOCATED
    message = str(record.get("validation_message") or "")
    if "未能在原文中定位证据" in message:
        return EVIDENCE_STATUS_UNLOCATED
    return EVIDENCE_STATUS_HIT


def _evidence_status_count(rows: list[dict[str, Any]], status: str) -> int:
    for row in rows:
        if row.get("evidence_status") == status:
            return int(row.get("数量", 0))
    return 0
