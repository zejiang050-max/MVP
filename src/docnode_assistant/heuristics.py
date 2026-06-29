from __future__ import annotations

import re

from .models import ExtractionNode, TextSegment


REQUEST_SPLIT_PATTERN = re.compile(r"[、,，;；\n]+")


SYNONYMS: dict[str, list[str]] = {
    "甲方": ["甲方", "委托方", "买方", "需方", "发包方"],
    "乙方": ["乙方", "受托方", "卖方", "供方", "承包方"],
    "金额": ["金额", "价款", "总价", "费用", "合同价", "人民币", "¥", "元"],
    "付款节点": ["付款", "支付", "付款节点", "付款方式", "支付节点", "付款进度"],
    "违约责任": ["违约", "违约责任", "赔偿", "违约金"],
    "法律": ["法律", "法规", "条例", "办法", "规定", "规则", "条款", "责任", "处罚", "罚款", "禁止", "应当", "不得"],
    "违法": ["违法", "违规", "违反", "禁止", "不得", "责任", "处罚", "罚款", "警告", "没收"],
    "违反": ["违反", "违法", "违规", "禁止", "不得", "责任", "处罚", "罚款", "警告", "没收"],
    "无人机": ["无人机", "民用无人驾驶航空器", "无人驾驶航空器", "飞行器", "驾驶员", "操控员", "飞行活动"],
    "重量": ["重量", "起飞重量", "最大起飞重量", "空机重量", "千克", "公斤", "克", "kg", "g"],
    "最大起飞重量": ["最大起飞重量", "起飞重量", "不超过", "超过", "千克", "公斤", "kg"],
    "小型无人机": ["小型无人机", "小型", "无人机", "民用无人驾驶航空器", "最大起飞重量", "空机重量"],
}


def extract_requested_nodes(query: str) -> list[str]:
    cleaned = query.strip()
    cleaned = re.sub(r"^(请|帮我|麻烦)?(从.*?中)?(提取|抽取|识别|找出)", "", cleaned)
    cleaned = re.sub(r"(信息|节点|字段|内容)$", "", cleaned)

    nodes: list[str] = []
    for part in REQUEST_SPLIT_PATTERN.split(cleaned):
        node = part.strip(" ：:。.!！?？")
        if not node:
            continue
        node = re.sub(r"^(合同|文档|文件)的?", "", node)
        if node and node not in nodes:
            nodes.append(node)
    return nodes or [cleaned or "用户需求"]


def heuristic_extract(query: str, segments: list[TextSegment]) -> list[ExtractionNode]:
    requested_nodes = extract_requested_nodes(query)
    nodes: list[ExtractionNode] = []

    for node_name in requested_nodes:
        match = find_best_match(node_name, segments)
        if match is None:
            nodes.append(
                ExtractionNode(
                    name=node_name,
                    value="未找到",
                    evidence="未找到",
                    location="未定位",
                    confidence="低",
                )
            )
            continue

        value, evidence, location = match
        nodes.append(
            ExtractionNode(
                name=node_name,
                value=value,
                evidence=evidence,
                location=location,
                confidence="低",
            )
        )
    return nodes


def find_best_match(node_name: str, segments: list[TextSegment]) -> tuple[str, str, str] | None:
    keywords = build_keywords(node_name)
    best: tuple[float, str, str] | None = None

    for segment in segments:
        candidates = split_sentences(segment.text)
        for sentence in candidates:
            score = sentence_relevance_score(sentence, keywords)
            if score <= 0:
                continue
            if best is None or score > best[0] or (score == best[0] and has_violation_marker(sentence)):
                best = (score, sentence.strip(), segment.location)

    if best is None:
        return None

    evidence = best[1]
    value = extract_value(node_name, evidence)
    return value, evidence, best[2]


def build_keywords(node_name: str) -> list[str]:
    keywords = [node_name]
    for key, values in SYNONYMS.items():
        if key in node_name or node_name in key:
            keywords.extend(values)
    if any(keyword in node_name for keyword in ("违反", "违法", "违规", "犯法")):
        keywords.extend(SYNONYMS["违法"])
    if "甲乙方" in node_name:
        keywords.extend(SYNONYMS["甲方"] + SYNONYMS["乙方"])
    keywords.extend(extract_query_terms(node_name))
    return list(dict.fromkeys(keyword.strip() for keyword in keywords if keyword.strip()))


def extract_query_terms(text: str) -> list[str]:
    terms = re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z][A-Za-z0-9_-]{2,}", text)
    stopwords = {
        "怎么",
        "怎样",
        "如何",
        "什么",
        "哪些",
        "是否",
        "可以",
        "进行",
        "提取",
        "抽取",
        "信息",
        "内容",
        "文档",
        "文件",
    }
    cleaned: list[str] = []
    for term in terms:
        if term in stopwords:
            continue
        if term.endswith("法律") and len(term) > 2:
            cleaned.append(term[:-2])
            cleaned.append("法律")
            continue
        cleaned.append(term)
    return cleaned


def split_sentences(text: str) -> list[str]:
    normalized = re.sub(r"\s+", " ", text)
    parts = re.split(r"(?<=[。！？!?；;])\s*|\n+|(?<=\.)\s+(?=[A-Z0-9])", normalized)
    return [part.strip() for part in parts if part.strip()]


def sentence_relevance_score(sentence: str, keywords: list[str]) -> float:
    normalized = sentence.lower()
    score = 0.0
    for keyword in keywords:
        keyword = keyword.strip()
        if not keyword:
            continue
        if keyword.lower() in normalized:
            score += 2.0 if len(keyword) >= 4 else 1.0

    legal_markers = ("法律", "法规", "条例", "规定", "办法", "条", "应当")
    violation_markers = ("禁止", "不得", "处罚", "罚款", "违法", "违规", "违反", "责任")
    if any(marker in sentence for marker in legal_markers):
        score += 1.0
    if any(marker in sentence for marker in violation_markers):
        score += 4.0

    if len(sentence) > 600:
        score -= 0.5
    return score


def has_violation_marker(sentence: str) -> bool:
    return any(marker in sentence for marker in ("禁止", "不得", "处罚", "罚款", "违法", "违规", "违反", "责任"))


def extract_value(node_name: str, evidence: str) -> str:
    if any(keyword in node_name for keyword in ("重量", "起飞重量", "空机重量")):
        weight = extract_weight_value(node_name, evidence)
        if weight:
            return weight

    if any(keyword in node_name for keyword in ("金额", "价款", "费用", "总价")):
        amount_match = re.search(
            r"(人民币\s*)?([0-9][0-9,]*(?:\.[0-9]+)?\s*(?:元|万元|亿元|¥|￥|CNY|RMB))",
            evidence,
            flags=re.IGNORECASE,
        )
        if amount_match:
            return amount_match.group(0).strip()

    if "甲乙方" in node_name:
        party_a = _field_value(evidence, "甲方")
        party_b = _field_value(evidence, "乙方")
        values = []
        if party_a:
            values.append(f"甲方：{party_a}")
        if party_b:
            values.append(f"乙方：{party_b}")
        if values:
            return "；".join(values)

    for label in build_keywords(node_name):
        value = _field_value(evidence, label)
        if value:
            return value

    return evidence[:300]


def extract_weight_value(node_name: str, evidence: str) -> str:
    target_labels = ["最大起飞重量", "起飞重量", "空机重量"]
    if "最大起飞重量" in node_name:
        target_labels = ["最大起飞重量"]
    elif "空机重量" in node_name:
        target_labels = ["空机重量"]

    for label in target_labels:
        match = re.search(
            rf"{re.escape(label)}\s*(?:为|是|不超过|不得超过|小于|低于|≤|<=|:|：)?\s*"
            r"([0-9][0-9,]*(?:\.[0-9]+)?\s*(?:千克|公斤|克|kg|g))",
            evidence,
            flags=re.IGNORECASE,
        )
        if match:
            prefix = ""
            prefix_match = re.search(
                rf"{re.escape(label)}\s*(不超过|不得超过|小于|低于|≤|<=)",
                evidence,
                flags=re.IGNORECASE,
            )
            if prefix_match:
                prefix = prefix_match.group(1)
            return f"{prefix}{match.group(1)}".strip()

    generic_match = re.search(
        r"(不超过|不得超过|小于|低于|≤|<=)?\s*([0-9][0-9,]*(?:\.[0-9]+)?\s*(?:千克|公斤|克|kg|g))",
        evidence,
        flags=re.IGNORECASE,
    )
    if generic_match:
        return f"{generic_match.group(1) or ''}{generic_match.group(2)}".strip()
    return ""


def _field_value(text: str, label: str) -> str:
    pattern = rf"{re.escape(label)}\s*[:：]\s*([^。；;\n]+)"
    match = re.search(pattern, text)
    if match:
        return match.group(1).strip()
    return ""
