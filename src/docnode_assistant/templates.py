from __future__ import annotations

from dataclasses import dataclass

from .models import REVIEW_STATUS_OPTIONS, normalize_confidence, normalize_review_status


CUSTOM_TEMPLATE_ID = "custom"


@dataclass(frozen=True)
class TemplateVersion:
    version: str
    changelog: str
    active: bool = False


@dataclass(frozen=True)
class ExtractionTemplate:
    id: str
    name_zh: str
    name_en: str
    fields: tuple[str, ...]
    instruction_zh: str
    instruction_en: str
    versions: tuple[TemplateVersion, ...] = (
        TemplateVersion(version="v1", changelog="初始模板", active=True),
    )

    @property
    def version(self) -> str:
        return self.active_version.version

    @property
    def active_version(self) -> TemplateVersion:
        for version in self.versions:
            if version.active:
                return version
        return self.versions[-1] if self.versions else TemplateVersion(version="v1", changelog="初始模板", active=True)

    def name(self, lang: str = "zh") -> str:
        return self.name_en if lang == "en" else self.name_zh

    def build_query(self, lang: str = "zh") -> str:
        fields_text = "、".join(self.fields)
        if lang == "en":
            return (
                f"Use the built-in template: {self.name_en}. "
                f"Extract the following fields and return one node per field: {fields_text}. "
                f"{self.instruction_en}"
            )
        return (
            f"使用内置模板：{self.name_zh}。\n"
            f"请按以下固定字段逐项抽取，每个字段输出一条节点：{fields_text}。\n"
            f"{self.instruction_zh}"
        )


TEMPLATES: dict[str, ExtractionTemplate] = {
    "contract_key_info": ExtractionTemplate(
        id="contract_key_info",
        name_zh="合同关键信息",
        name_en="Contract Key Information",
        fields=(
            "合同名称",
            "甲方",
            "乙方",
            "合同金额",
            "签署日期",
            "生效日期",
            "合同期限",
            "付款方式",
            "交付内容",
            "违约责任",
            "争议解决方式",
            "关键风险点",
        ),
        instruction_zh=(
            "重点识别合同主体、金额和履约义务；关键风险点应概括可能导致付款、交付、违约、"
            "争议或合规风险的原文依据。找不到的字段也必须输出，value 和 evidence 写“未找到”。"
        ),
        instruction_en=(
            "Focus on parties, amount, obligations, payment, delivery, liability, dispute resolution, "
            "and risk points. Output missing fields with value and evidence as Not found."
        ),
        versions=(
            TemplateVersion(version="v1", changelog="初始合同关键信息模板", active=False),
            TemplateVersion(version="v2", changelog="为真实试点优化合同主体、金额、履约义务和风险点的 evidence 复核口径", active=True),
        ),
    ),
    "company_policy": ExtractionTemplate(
        id="company_policy",
        name_zh="公司制度/规定",
        name_en="Company Policy / Rules",
        fields=(
            "制度名称",
            "适用对象",
            "生效日期",
            "主要要求",
            "禁止行为",
            "审批流程",
            "责任部门",
            "违规后果",
            "关键风险点",
        ),
        instruction_zh=(
            "重点识别制度适用范围、员工或部门必须遵守的要求、禁止事项、流程节点和违规后果。"
            "关键风险点应说明可能影响执行、审批、责任追溯或合规管理的内容。"
        ),
        instruction_en=(
            "Focus on scope, required actions, prohibited conduct, approval workflow, responsible departments, "
            "consequences, and operational or compliance risk points."
        ),
        versions=(
            TemplateVersion(version="v1", changelog="初始公司制度/规定模板", active=False),
            TemplateVersion(version="v2", changelog="为真实试点强化适用对象、责任部门、流程节点和违规后果字段的复核口径", active=True),
        ),
    ),
    "regulatory_compliance": ExtractionTemplate(
        id="regulatory_compliance",
        name_zh="法规/合规条款",
        name_en="Regulatory / Compliance Clauses",
        fields=(
            "法规名称",
            "条款编号",
            "适用主体",
            "强制性要求",
            "禁止行为",
            "处罚措施",
            "合规风险",
            "需要公司采取的措施",
        ),
        instruction_zh=(
            "重点识别带有“应当、必须、不得、禁止、罚款、处罚、责任”等约束含义的条款。"
            "需要公司采取的措施应结合原文转化为可执行的合规动作。"
        ),
        instruction_en=(
            "Focus on mandatory requirements, prohibitions, penalties, liabilities, compliance risks, "
            "and practical actions the company should take."
        ),
        versions=(
            TemplateVersion(version="v1", changelog="初始法规/合规条款模板", active=False),
            TemplateVersion(version="v2", changelog="为真实试点强化强制要求、禁止行为、处罚措施和公司行动字段的 evidence 口径", active=True),
        ),
    ),
}


def template_options(lang: str = "zh") -> dict[str, str]:
    custom_label = "Custom" if lang == "en" else "自定义"
    return {
        CUSTOM_TEMPLATE_ID: custom_label,
        **{template_id: template.name(lang) for template_id, template in TEMPLATES.items()},
    }


def get_template(template_id: str) -> ExtractionTemplate | None:
    return TEMPLATES.get(template_id)


def get_template_version(template_id: str) -> str:
    template = get_template(template_id)
    return template.version if template is not None else "v1"


def build_template_query(template_id: str, lang: str = "zh") -> str:
    template = get_template(template_id)
    if template is None:
        return ""
    return template.build_query(lang)


def apply_template_fields(template_id: str, records: list[dict[str, str]]) -> list[dict[str, str]]:
    template = get_template(template_id)
    normalized_records = [_normalize_record(record) for record in records]
    if template is None:
        return normalized_records

    records_by_name: dict[str, dict[str, str]] = {}
    extras: list[dict[str, str]] = []
    field_names = set(template.fields)
    for record in normalized_records:
        name = record["name"]
        if name in field_names and name not in records_by_name:
            records_by_name[name] = record
        elif name not in field_names:
            extras.append(record)

    ordered_records: list[dict[str, str]] = []
    for field in template.fields:
        ordered_records.append(
            records_by_name.get(
                field,
                {
                    "name": field,
                    "value": "未找到",
                    "evidence": "未找到",
                    "location": "未定位",
                    "confidence": "低",
                    "review_status": REVIEW_STATUS_OPTIONS[0],
                    "normalized_value": "",
                    "validation_status": "",
                    "validation_message": "",
                    "evidence_status": "",
                    "evidence_context": "",
                },
            )
        )
    ordered_records.extend(extras)
    return ordered_records


def _normalize_record(record: dict[str, str]) -> dict[str, str]:
    return {
        "name": str(record.get("name") or "未命名节点"),
        "value": str(record.get("value") or "未找到"),
        "evidence": str(record.get("evidence") or "未找到"),
        "location": str(record.get("location") or "未定位"),
        "confidence": normalize_confidence(str(record.get("confidence") or "低")),
        "review_status": normalize_review_status(str(record.get("review_status") or REVIEW_STATUS_OPTIONS[0])),
        "normalized_value": str(record.get("normalized_value") or ""),
        "validation_status": str(record.get("validation_status") or ""),
        "validation_message": str(record.get("validation_message") or ""),
        "evidence_status": str(record.get("evidence_status") or ""),
        "evidence_context": str(record.get("evidence_context") or ""),
    }
