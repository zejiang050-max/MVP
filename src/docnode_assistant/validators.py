from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

from .models import TextSegment


VALIDATION_PASSED = "通过"
VALIDATION_REVIEW = "需复核"
VALIDATION_MISSING = "缺失"
VALIDATION_FORMAT_ERROR = "格式异常"
VALIDATION_NOT_APPLICABLE = "不适用"
VALIDATION_STATUSES = (
    VALIDATION_PASSED,
    VALIDATION_REVIEW,
    VALIDATION_MISSING,
    VALIDATION_FORMAT_ERROR,
    VALIDATION_NOT_APPLICABLE,
)

EVIDENCE_STATUS_HIT = "已定位"
EVIDENCE_STATUS_MISSING_FIELD = "字段缺失"
EVIDENCE_STATUS_NOT_APPLICABLE = "字段不适用"
EVIDENCE_STATUS_UNLOCATED = "证据未定位"
EVIDENCE_STATUS_VALUE_MISMATCH = "证据与抽取值不一致"
EVIDENCE_STATUSES = (
    EVIDENCE_STATUS_HIT,
    EVIDENCE_STATUS_MISSING_FIELD,
    EVIDENCE_STATUS_NOT_APPLICABLE,
    EVIDENCE_STATUS_UNLOCATED,
    EVIDENCE_STATUS_VALUE_MISMATCH,
)

NOT_FOUND_VALUES = {"", "未找到", "not found", "none", "null", "n/a", "未提供", "无"}
NOT_APPLICABLE_VALUES = {"不适用", "not applicable", "n.a.", "na"}


@dataclass(frozen=True)
class EvidenceMatch:
    found: bool
    location: str = ""
    matched_text: str = ""
    method: str = ""
    context_text: str = ""


def validate_records(
    template_id: str,
    records: list[dict[str, str]],
    segments: list[TextSegment],
) -> list[dict[str, str]]:
    return [validate_record(template_id, record, segments) for record in records]


def apply_review_decisions(records: list[dict[str, str]]) -> list[dict[str, str]]:
    return [apply_review_decision(record) for record in records]


def apply_review_decision(record: dict[str, str]) -> dict[str, str]:
    enriched = dict(record)
    review_status = str(enriched.get("review_status", "")).strip()
    current_message = str(enriched.get("validation_message", ""))
    if review_status == "已确认":
        enriched["validation_status"] = VALIDATION_PASSED
        enriched["validation_message"] = _join_messages(current_message, "人工复核已确认")
    elif review_status == "不适用":
        enriched["validation_status"] = VALIDATION_NOT_APPLICABLE
        enriched["validation_message"] = _join_messages(current_message, "人工复核标记不适用")
    elif review_status == "需修改":
        enriched["validation_status"] = VALIDATION_REVIEW
        enriched["validation_message"] = _join_messages(current_message, "人工复核标记需修改")
    return enriched


def count_effective_validation_issues(records: list[dict[str, str]]) -> int:
    return sum(
        1
        for record in records
        if str(record.get("validation_status", "")) not in {VALIDATION_PASSED, VALIDATION_NOT_APPLICABLE}
    )


def validate_record(
    template_id: str,
    record: dict[str, str],
    segments: list[TextSegment],
) -> dict[str, str]:
    enriched = {
        **record,
        "normalized_value": str(record.get("normalized_value", "")),
        "validation_status": str(record.get("validation_status", "")),
        "validation_message": str(record.get("validation_message", "")),
        "evidence_status": str(record.get("evidence_status", "")),
        "evidence_context": str(record.get("evidence_context", "")),
    }

    field_name = str(enriched.get("name", ""))
    value = str(enriched.get("value", ""))
    evidence = str(enriched.get("evidence", ""))

    normalized_value, status, message = _validate_field(template_id, field_name, value, evidence)
    evidence_match = find_evidence(evidence, segments)
    evidence_status = classify_evidence_status(
        value=value,
        evidence=evidence,
        review_status=str(enriched.get("review_status", "")),
        evidence_match=evidence_match,
    )
    if not is_missing_value(evidence) and not evidence_match.found:
        status = _merge_status(status, VALIDATION_REVIEW)
        message = _join_messages(message, "未能在原文中定位证据")
    elif evidence_match.found and status == VALIDATION_PASSED:
        message = _join_messages(message, f"证据已定位：{evidence_match.location}")
    if evidence_status == EVIDENCE_STATUS_VALUE_MISMATCH:
        status = _merge_status(status, VALIDATION_REVIEW)
        message = _join_messages(message, "证据与抽取值不一致")

    enriched["normalized_value"] = normalized_value
    enriched["validation_status"] = status
    enriched["validation_message"] = message
    enriched["evidence_status"] = evidence_status
    enriched["evidence_context"] = evidence_match.context_text
    return enriched


def normalize_amount(value: str) -> str:
    text = _clean_text(value)
    match = re.search(
        r"(?P<prefix>人民币|RMB|CNY|¥|￥)?\s*"
        r"(?P<number>[0-9]+(?:,[0-9]{3})*(?:\.[0-9]+)?|[0-9]+(?:\.[0-9]+)?)\s*"
        r"(?P<unit>亿元|万元|元)?",
        text,
        flags=re.IGNORECASE,
    )
    if not match:
        return ""

    number = match.group("number").replace(",", "")
    unit = match.group("unit") or ""
    prefix = match.group("prefix") or ""
    currency = "人民币" if prefix or unit in {"元", "万元", "亿元"} else ""
    return f"{currency}{number}{unit}".strip()


def normalize_date(value: str) -> str:
    text = _clean_text(value)
    patterns = (
        r"(?P<year>20\d{2}|19\d{2})[年/\-.](?P<month>\d{1,2})[月/\-.](?P<day>\d{1,2})日?",
        r"(?P<year>20\d{2}|19\d{2})(?P<month>\d{2})(?P<day>\d{2})",
    )
    for pattern in patterns:
        match = re.search(pattern, text)
        if not match:
            continue
        year = int(match.group("year"))
        month = int(match.group("month"))
        day = int(match.group("day"))
        if _valid_date_parts(year, month, day):
            return f"{year:04d}-{month:02d}-{day:02d}"
    return ""


def looks_like_term(value: str) -> bool:
    text = _clean_text(value)
    return bool(
        re.search(r"\d+\s*(年|个月|月|日|天|工作日)", text)
        or re.search(r"自.+?(至|到).+?(止)?", text)
        or re.search(r"起.+?(至|到).+?(止)?", text)
        or re.search(r"\d{4}[年/\-.]\d{1,2}[月/\-.]\d{1,2}日?.{0,20}(至|到|-|—).{0,20}\d{4}", text)
    )


def normalize_clause_number(value: str) -> str:
    text = _clean_text(value)
    match = re.search(
        r"第\s*[一二三四五六七八九十百千万零〇两\d]+\s*章\s*第\s*[一二三四五六七八九十百千万零〇两\d]+\s*条"
        r"|第\s*[一二三四五六七八九十百千万零〇两\d]+\s*条",
        text,
    )
    if not match:
        return ""
    return re.sub(r"\s+", "", match.group(0))


def find_evidence(evidence: str, segments: list[TextSegment]) -> EvidenceMatch:
    query = _clean_text(evidence)
    if is_missing_value(query):
        return EvidenceMatch(found=False)

    normalized_query = _normalize_for_match(query)
    for segment in segments:
        normalized_text = _normalize_for_match(segment.text)
        if normalized_query and normalized_query in normalized_text:
            return EvidenceMatch(
                True,
                segment.location,
                query,
                "exact",
                _context_around(segment.text, query),
            )

    best_score = 0.0
    best_segment: TextSegment | None = None
    best_sentence = ""
    for segment in segments:
        for sentence in _sentences(segment.text):
            score = difflib.SequenceMatcher(None, normalized_query, _normalize_for_match(sentence)).ratio()
            keyword_score = _keyword_overlap(query, sentence)
            combined = max(score, keyword_score)
            if combined > best_score:
                best_score = combined
                best_segment = segment
                best_sentence = sentence

    if best_segment is not None and best_score >= 0.62:
        return EvidenceMatch(
            True,
            best_segment.location,
            best_sentence,
            "fuzzy",
            _context_around(best_segment.text, best_sentence),
        )
    return EvidenceMatch(False)


def is_missing_value(value: str) -> bool:
    return _clean_text(value).lower() in NOT_FOUND_VALUES


def is_not_applicable_value(value: str) -> bool:
    return _clean_text(value).lower() in NOT_APPLICABLE_VALUES


def classify_evidence_status(
    *,
    value: str,
    evidence: str,
    review_status: str = "",
    evidence_match: EvidenceMatch | None = None,
) -> str:
    if review_status == "不适用" or is_not_applicable_value(value) or is_not_applicable_value(evidence):
        return EVIDENCE_STATUS_NOT_APPLICABLE
    if is_missing_value(value):
        return EVIDENCE_STATUS_MISSING_FIELD
    match = evidence_match if evidence_match is not None else EvidenceMatch(found=False)
    if is_missing_value(evidence) or not match.found:
        return EVIDENCE_STATUS_UNLOCATED
    if not _value_evidence_consistent(value, evidence, match):
        return EVIDENCE_STATUS_VALUE_MISMATCH
    return EVIDENCE_STATUS_HIT


def _validate_field(template_id: str, field_name: str, value: str, evidence: str) -> tuple[str, str, str]:
    if is_missing_value(value):
        return _missing_result(template_id, field_name, evidence)

    if template_id == "contract_key_info":
        return _validate_contract_field(field_name, value)
    if template_id == "company_policy":
        return _validate_policy_field(field_name, value)
    if template_id == "regulatory_compliance":
        return _validate_regulatory_field(field_name, value, evidence)
    return "", VALIDATION_PASSED, "自定义字段未配置专用校验"


def _validate_contract_field(field_name: str, value: str) -> tuple[str, str, str]:
    if field_name == "合同金额":
        normalized = normalize_amount(value)
        if normalized:
            return normalized, VALIDATION_PASSED, "金额格式已识别"
        return "", VALIDATION_FORMAT_ERROR, "未识别到有效金额格式"
    if field_name in {"签署日期", "生效日期"}:
        normalized = normalize_date(value)
        if normalized:
            return normalized, VALIDATION_PASSED, "日期已规范化"
        return "", VALIDATION_FORMAT_ERROR, "未识别到常见日期格式"
    if field_name == "合同期限":
        if looks_like_term(value):
            return value.strip(), VALIDATION_PASSED, "合同期限表达已识别"
        return "", VALIDATION_REVIEW, "合同期限表达不明确"
    if field_name in {"甲方", "乙方"}:
        if len(_clean_text(value)) > 120:
            return "", VALIDATION_REVIEW, "主体名称疑似整段长文本"
        return value.strip(), VALIDATION_PASSED, "主体字段已填写"
    if field_name == "关键风险点":
        return value.strip(), VALIDATION_REVIEW, "风险点建议人工复核"
    return "", VALIDATION_PASSED, "基础校验通过"


def _validate_policy_field(field_name: str, value: str) -> tuple[str, str, str]:
    if field_name == "生效日期":
        normalized = normalize_date(value)
        if normalized:
            return normalized, VALIDATION_PASSED, "日期已规范化"
        return "", VALIDATION_FORMAT_ERROR, "未识别到常见日期格式"
    if field_name in {"适用对象", "责任部门"}:
        return value.strip(), VALIDATION_PASSED, "必填字段已填写"
    if field_name == "违规后果":
        return value.strip(), VALIDATION_REVIEW, "违规后果建议人工确认"
    return "", VALIDATION_PASSED, "基础校验通过"


def _validate_regulatory_field(field_name: str, value: str, evidence: str) -> tuple[str, str, str]:
    if field_name == "条款编号":
        normalized = normalize_clause_number(value) or normalize_clause_number(evidence)
        if normalized:
            return normalized, VALIDATION_PASSED, "条款编号格式已识别"
        return "", VALIDATION_FORMAT_ERROR, "未识别到“第X条”等条款编号格式"
    if field_name in {"强制性要求", "禁止行为", "处罚措施"}:
        return value.strip(), VALIDATION_REVIEW, "高关注合规字段，建议人工复核"
    if field_name == "需要公司采取的措施":
        if is_missing_value(evidence):
            return "", VALIDATION_REVIEW, "模型总结字段缺少原文依据"
        return value.strip(), VALIDATION_REVIEW, "模型总结字段需结合证据复核"
    return "", VALIDATION_PASSED, "基础校验通过"


def _missing_result(template_id: str, field_name: str, evidence: str) -> tuple[str, str, str]:
    if template_id == "company_policy" and field_name == "违规后果":
        return "", VALIDATION_REVIEW, "违规后果未找到，需要人工关注"
    if template_id == "regulatory_compliance" and field_name in {"强制性要求", "禁止行为", "处罚措施"}:
        return "", VALIDATION_MISSING, "高关注合规字段缺失"
    if template_id == "regulatory_compliance" and field_name == "需要公司采取的措施":
        return "", VALIDATION_REVIEW, "措施字段未找到或缺少可追溯依据"
    if template_id == "company_policy" and field_name in {"适用对象", "责任部门"}:
        return "", VALIDATION_MISSING, "必填字段缺失"
    if template_id == "contract_key_info" and field_name in {"甲方", "乙方"}:
        return "", VALIDATION_MISSING, "合同主体字段缺失"
    return "", VALIDATION_MISSING, "字段未找到"


def _merge_status(current: str, incoming: str) -> str:
    priority = {
        VALIDATION_PASSED: 0,
        VALIDATION_REVIEW: 1,
        VALIDATION_MISSING: 2,
        VALIDATION_FORMAT_ERROR: 3,
    }
    return incoming if priority[incoming] > priority[current] else current


def _join_messages(*messages: str) -> str:
    clean = [message.strip() for message in messages if message and message.strip()]
    return "；".join(dict.fromkeys(clean))


def _clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _normalize_for_match(value: str) -> str:
    return re.sub(r"\s+", "", str(value or "")).lower()


def _context_around(text: str, needle: str, window: int = 80) -> str:
    clean_text = str(text or "")
    clean_needle = str(needle or "").strip()
    if not clean_text:
        return ""
    if not clean_needle:
        return clean_text[: window * 2].strip()

    index = clean_text.find(clean_needle)
    if index < 0:
        index = clean_text.lower().find(clean_needle.lower())
    if index < 0:
        normalized_text = _normalize_for_match(clean_text)
        normalized_needle = _normalize_for_match(clean_needle)
        normalized_index = normalized_text.find(normalized_needle)
        if normalized_index >= 0:
            index = min(len(clean_text), normalized_index)
    if index < 0:
        index = 0

    start = max(0, index - window)
    end = min(len(clean_text), index + len(clean_needle) + window)
    prefix = "..." if start > 0 else ""
    suffix = "..." if end < len(clean_text) else ""
    return f"{prefix}{clean_text[start:end].strip()}{suffix}"


def _value_evidence_consistent(value: str, evidence: str, match: EvidenceMatch) -> bool:
    value_text = _clean_text(value)
    if not value_text:
        return True
    haystack = " ".join(
        part
        for part in [evidence, match.matched_text, match.context_text]
        if str(part or "").strip()
    )
    normalized_value = _normalize_for_match(value_text)
    normalized_haystack = _normalize_for_match(haystack)
    if normalized_value and normalized_value in normalized_haystack:
        return True

    value_terms = set(re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z0-9]{2,}", value_text.lower()))
    haystack_terms = set(re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z0-9]{2,}", haystack.lower()))
    if not value_terms:
        return True
    return bool(value_terms & haystack_terms)


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[。！？!?；;])\s*|\n+", text)
    return [part.strip() for part in parts if part.strip()]


def _keyword_overlap(query: str, sentence: str) -> float:
    query_terms = set(re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z0-9]{3,}", query.lower()))
    sentence_terms = set(re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z0-9]{3,}", sentence.lower()))
    if not query_terms:
        return 0.0
    return len(query_terms & sentence_terms) / len(query_terms)


def _valid_date_parts(year: int, month: int, day: int) -> bool:
    if month < 1 or month > 12 or day < 1 or day > 31:
        return False
    if month in {4, 6, 9, 11} and day > 30:
        return False
    if month == 2:
        leap = year % 400 == 0 or (year % 4 == 0 and year % 100 != 0)
        return day <= 29 if leap else day <= 28
    return True
