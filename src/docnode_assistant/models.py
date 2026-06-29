from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


REVIEW_STATUS_OPTIONS = ("待复核", "已确认", "需修改", "不适用")
DEFAULT_REVIEW_STATUS = REVIEW_STATUS_OPTIONS[0]


@dataclass(frozen=True)
class TextSegment:
    text: str
    location: str


@dataclass(frozen=True)
class DocumentText:
    filename: str
    file_type: str
    segments: list[TextSegment]
    warnings: list[str] = field(default_factory=list)

    @property
    def full_text(self) -> str:
        return "\n\n".join(segment.text for segment in self.segments if segment.text.strip())


@dataclass(frozen=True)
class ExtractionNode:
    name: str
    value: str
    evidence: str
    location: str
    confidence: str
    review_status: str = DEFAULT_REVIEW_STATUS
    normalized_value: str = ""
    validation_status: str = ""
    validation_message: str = ""
    evidence_status: str = ""
    evidence_context: str = ""

    def to_dict(self) -> dict[str, str]:
        return {
            "name": self.name or "未命名节点",
            "value": self.value or "未找到",
            "evidence": self.evidence or "未找到",
            "location": self.location or "未定位",
            "confidence": normalize_confidence(self.confidence),
            "review_status": normalize_review_status(self.review_status),
            "normalized_value": self.normalized_value,
            "validation_status": self.validation_status,
            "validation_message": self.validation_message,
            "evidence_status": self.evidence_status,
            "evidence_context": self.evidence_context,
        }


@dataclass(frozen=True)
class ExtractionResult:
    nodes: list[ExtractionNode]
    mode: str
    warnings: list[str] = field(default_factory=list)
    raw_response: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "nodes": [node.to_dict() for node in self.nodes],
            "warnings": self.warnings,
        }


def normalize_confidence(value: str) -> str:
    normalized = (value or "").strip()
    if normalized in {"高", "中", "低"}:
        return normalized
    lowered = normalized.lower()
    if lowered in {"high", "h"}:
        return "高"
    if lowered in {"medium", "mid", "m"}:
        return "中"
    return "低"


def normalize_review_status(value: str) -> str:
    normalized = (value or "").strip()
    if normalized in REVIEW_STATUS_OPTIONS:
        return normalized
    return DEFAULT_REVIEW_STATUS
