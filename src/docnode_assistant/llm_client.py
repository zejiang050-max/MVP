from __future__ import annotations

import json
import re
import time
from typing import Any

from .config import AppConfig
from .heuristics import build_keywords, heuristic_extract, sentence_relevance_score, split_sentences
from .models import ExtractionNode, ExtractionResult, TextSegment, normalize_confidence, normalize_review_status


MAX_CONTEXT_CHARS = 8000
COMPACT_CONTEXT_CHARS = 3500
MAX_CONTEXT_SNIPPETS = 24
COMPACT_CONTEXT_SNIPPETS = 10
LLM_RETRY_DELAYS_SECONDS = (2, 5)
LLM_TIMEOUT_RETRY_DELAYS_SECONDS: tuple[int, ...] = ()


class NodeExtractor:
    def __init__(self, config: AppConfig):
        self.config = config

    def extract(
        self,
        query: str,
        segments: list[TextSegment],
        output_language: str = "zh",
        translate_to_simplified_chinese: bool = False,
    ) -> ExtractionResult:
        if not self.config.openai_api_key:
            nodes = heuristic_extract(query, segments)
            return ExtractionResult(
                nodes=nodes,
                mode="heuristic",
                warnings=[fallback_warning("missing_key", output_language)],
            )

        try:
            raw_response = self._call_openai(
                query,
                segments,
                output_language=output_language,
                translate_to_simplified_chinese=translate_to_simplified_chinese,
            )
            nodes = parse_nodes_from_response(raw_response)
            if not nodes:
                nodes = heuristic_extract(query, segments)
                return ExtractionResult(
                    nodes=nodes,
                    mode="heuristic",
                    warnings=[fallback_warning("empty_response", output_language)],
                    raw_response=raw_response,
                )
            nodes = fill_missing_nodes_with_heuristics(query, segments, nodes)
            return ExtractionResult(nodes=nodes, mode="llm", raw_response=raw_response)
        except Exception as exc:
            nodes = heuristic_extract(query, segments)
            return ExtractionResult(
                nodes=nodes,
                mode="heuristic",
                warnings=[fallback_warning("llm_failed", output_language, error=str(exc))],
            )

    def _call_openai(
        self,
        query: str,
        segments: list[TextSegment],
        output_language: str = "zh",
        translate_to_simplified_chinese: bool = False,
    ) -> str:
        try:
            from openai import OpenAI
        except ImportError as exc:
            raise RuntimeError("未安装 openai，请运行 python -m pip install -r requirements.txt") from exc

        client_kwargs: dict[str, str] = {"api_key": self.config.openai_api_key}
        if self.config.openai_base_url:
            client_kwargs["base_url"] = self.config.openai_base_url
        client = OpenAI(**client_kwargs, timeout=self.config.llm_timeout_seconds, max_retries=0)

        messages = build_messages(
            query=query,
            segments=segments,
                output_language=output_language,
                translate_to_simplified_chinese=translate_to_simplified_chinese,
                max_context_chars=MAX_CONTEXT_CHARS,
                max_snippets=MAX_CONTEXT_SNIPPETS,
            )

        try:
            response = call_chat_completion_with_retry(
                client=client,
                config=self.config,
                model=self.config.openai_model,
                messages=messages,
                retry_delays=LLM_TIMEOUT_RETRY_DELAYS_SECONDS,
            )
        except RuntimeError as exc:
            if not should_retry_with_compact_context(exc, segments):
                raise
            compact_messages = build_messages(
                query=query,
                segments=rank_segments_for_query(query, segments),
                output_language=output_language,
                translate_to_simplified_chinese=translate_to_simplified_chinese,
                max_context_chars=COMPACT_CONTEXT_CHARS,
                max_snippets=COMPACT_CONTEXT_SNIPPETS,
            )
            response = call_chat_completion_with_retry(
                client=client,
                config=self.config,
                model=self.config.openai_model,
                messages=compact_messages,
                retry_delays=LLM_RETRY_DELAYS_SECONDS,
            )

        content = extract_chat_content(response)
        if looks_like_html(content):
            raise RuntimeError(html_response_error(output_language))
        if not content:
            raise RuntimeError("The model returned empty content" if output_language == "en" else "大模型返回空内容")
        return content


def call_chat_completion_with_retry(
    client: Any,
    config: AppConfig,
    model: str,
    messages: list[dict[str, str]],
    retry_delays: tuple[int, ...] = LLM_RETRY_DELAYS_SECONDS,
) -> Any:
    attempts = len(retry_delays) + 1
    last_exc: Exception | None = None

    for attempt in range(1, attempts + 1):
        try:
            return client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=0,
                max_tokens=1200,
                response_format={"type": "json_object"},
            )
        except Exception as exc:
            last_exc = exc
            if attempt >= attempts or not should_retry_openai_error(exc):
                break
            time.sleep(retry_delays[attempt - 1])

    assert last_exc is not None
    reason = describe_openai_error(last_exc, config)
    retry_text = f"已重试 {attempts - 1} 次后仍失败。" if should_retry_openai_error(last_exc) else ""
    detail = f"{retry_text}{reason}"
    chain = summarize_exception_chain(last_exc)
    if chain and chain not in reason:
        detail = f"{detail} 错误摘要：{chain}"
    raise RuntimeError(detail) from last_exc


def extract_chat_content(response: Any) -> str:
    if isinstance(response, str):
        return response.strip()

    if isinstance(response, dict):
        choices = response.get("choices") or []
        if choices:
            first = choices[0]
            if isinstance(first, dict):
                message = first.get("message") or {}
                if isinstance(message, dict):
                    return str(message.get("content") or "").strip()
                return str(first.get("text") or "").strip()
        for key in ("content", "text", "message", "response", "output"):
            value = response.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return json.dumps(response, ensure_ascii=False)

    choices = getattr(response, "choices", None)
    if choices:
        first = choices[0]
        message = getattr(first, "message", None)
        if message is not None:
            content = getattr(message, "content", None)
            if content:
                return str(content).strip()
        text = getattr(first, "text", None)
        if text:
            return str(text).strip()

    for attr in ("content", "text", "message", "response", "output"):
        value = getattr(response, attr, None)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return str(response).strip()


def looks_like_html(text: str) -> bool:
    stripped = (text or "").lstrip().lower()
    return stripped.startswith("<!doctype html") or stripped.startswith("<html")


def describe_openai_error(exc: Exception, config: AppConfig) -> str:
    endpoint = config.openai_base_url or "https://api.openai.com/v1"
    name = exc.__class__.__name__
    message = str(exc).strip() or name

    if is_gateway_5xx_error(exc):
        return (
            f"大模型服务端点 {endpoint} 暂时不可用（502/5xx 网关错误）。"
            "通常是上游服务过载、网关异常或服务端配置问题。系统已自动重试；"
            "如果仍失败，请稍后再试，或更换 OPENAI_BASE_URL / OPENAI_MODEL。"
        )
    if name == "APITimeoutError" or "timed out" in message.lower():
        return (
            f"连接大模型服务端点 {endpoint} 超时。"
            "批量文档内容较长时可在 .env 中适当增大 LLM_TIMEOUT_SECONDS，"
            "也请检查网络、代理或服务端负载。"
        )
    if name == "APIConnectionError" or "Connection error" in message:
        return (
            f"无法连接大模型服务端点 {endpoint}。"
            "请检查网络、代理、防火墙，或在 .env 中配置可访问的 OPENAI_BASE_URL。"
        )
    if name in {"AuthenticationError", "PermissionDeniedError"}:
        return "API Key 鉴权失败或没有权限。请确认 OPENAI_API_KEY 有效，且没有多余空格。"
    if name in {"NotFoundError", "BadRequestError"} and "model" in message.lower():
        return f"模型 `{config.openai_model}` 不可用。请检查 OPENAI_MODEL 是否被当前服务端点支持。"
    if name == "RateLimitError":
        return "模型服务限流或余额不足。请稍后重试，或检查账号额度。"
    return compact_error_message(message)


def should_retry_openai_error(exc: Exception) -> bool:
    name = exc.__class__.__name__
    message = str(exc).lower()
    return (
        name in {"APIConnectionError", "APITimeoutError", "RateLimitError", "InternalServerError"}
        or "connection error" in message
        or "502" in message
        or "503" in message
        or "504" in message
        or "bad gateway" in message
        or "gateway timeout" in message
        or "timed out" in message
        or "timeout" in message
        or "temporarily unavailable" in message
        or "service unavailable" in message
        or "server error" in message
    )


def fallback_warning(kind: str, output_language: str, error: str = "") -> str:
    if output_language == "en":
        if kind == "missing_key":
            return "OPENAI_API_KEY is not configured. The app used rule-based fallback extraction for initial screening."
        if kind == "empty_response":
            return "The model returned no nodes. The app used rule-based fallback extraction."
        return f"Model call failed. The app used rule-based fallback extraction: {compact_error_message(error)}"
    if kind == "missing_key":
        return "未配置 OPENAI_API_KEY，已使用规则降级抽取，结果仅供初筛。"
    if kind == "empty_response":
        return "大模型返回结果为空，已使用规则降级抽取。"
    return f"大模型调用失败，已使用规则降级抽取：{compact_error_message(error)}"


def build_system_message(output_language: str, translate_to_simplified_chinese: bool = False) -> str:
    if output_language == "en" and not translate_to_simplified_chinese:
        return (
            "You are an enterprise document information extraction assistant. "
            "Extract only from the provided source text and never fabricate. "
            "When information is not found, write value and evidence as 'Not found', "
            "location as 'Not located', and confidence as one of high, medium, low. "
            "Each node must include review_status with the default Chinese value '待复核'. "
            "Output JSON only."
        )
    message = (
        "你是企业文档信息抽取助手。你必须只依据用户提供的原文抽取信息，"
        "不得编造。找不到时 value、evidence 写“未找到”，location 写“未定位”，"
        "confidence 只能是“高”“中”“低”。每个节点必须包含 review_status，默认值为“待复核”。只输出 JSON。"
    )
    if translate_to_simplified_chinese:
        message += (
            " 当原文或提取结果为英文等外语时，将 name 和 value 翻译为简体中文；"
            "型号、金额、日期、计量单位、品牌名和专有名词应保留原文或采用常见中文表达。"
            " evidence 必须保留原文依据，不要为了翻译而改写证据。"
        )
    return message


def html_response_error(output_language: str) -> str:
    if output_language == "en":
        return (
            "The model endpoint returned an HTML page instead of model JSON. "
            "OPENAI_BASE_URL may point to a web portal, not an OpenAI-compatible API endpoint. "
            "Use an API URL such as https://your-domain/v1."
        )
    return (
        "大模型接口返回了 HTML 页面，而不是模型 JSON。"
        "OPENAI_BASE_URL 可能指向了平台网页入口，请改为 OpenAI 兼容 API 地址，"
        "通常形如 https://域名/v1。"
    )


def summarize_exception_chain(exc: Exception) -> str:
    if is_gateway_5xx_error(exc):
        return ""

    parts: list[str] = []
    current: BaseException | None = exc
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        text = str(current).strip()
        if text:
            parts.append(f"{current.__class__.__name__}: {compact_error_message(text)}")
        else:
            parts.append(current.__class__.__name__)
        current = current.__cause__ or current.__context__
    return " | ".join(parts)


def build_messages(
    query: str,
    segments: list[TextSegment],
    output_language: str,
    translate_to_simplified_chinese: bool,
    max_context_chars: int,
    max_snippets: int = MAX_CONTEXT_SNIPPETS,
) -> list[dict[str, str]]:
    return [
        {
            "role": "system",
            "content": build_system_message(
                output_language,
                translate_to_simplified_chinese=translate_to_simplified_chinese,
            ),
        },
        {
            "role": "user",
            "content": build_prompt(
                query=query,
                segments=rank_segments_for_query(query, segments),
                output_language=output_language,
                translate_to_simplified_chinese=translate_to_simplified_chinese,
                max_context_chars=max_context_chars,
                max_snippets=max_snippets,
            ),
        },
    ]


def build_prompt(
    query: str,
    segments: list[TextSegment],
    output_language: str = "zh",
    translate_to_simplified_chinese: bool = False,
    max_context_chars: int = MAX_CONTEXT_CHARS,
    max_snippets: int = MAX_CONTEXT_SNIPPETS,
) -> str:
    context = build_relevant_context(query, segments, max_chars=max_context_chars, max_snippets=max_snippets)
    if output_language == "en" and not translate_to_simplified_chinese:
        return f"""
User extraction request:
{query}

Extract key information nodes from the source text below. Each node must include:
- name: node name
- value: extracted value; use "Not found" when absent
- evidence: source evidence; use "Not found" when absent
- location: page, paragraph, image area, or document location; use "Not located" when absent
- confidence: high / medium / low
- review_status: default to "待复核"

Output JSON:
{{
  "nodes": [
    {{
      "name": "...",
      "value": "...",
      "evidence": "...",
      "location": "...",
      "confidence": "high",
      "review_status": "待复核"
    }}
  ]
}}

Source text:
{context}
""".strip()
    translation_instruction = ""
    if translate_to_simplified_chinese:
        translation_instruction = """

翻译要求：
- 如果原文是英文或其他外语，请将 name 和 value 翻译为简体中文。
- evidence 保留原文片段，便于追溯；不要把 evidence 整段翻译成中文。
- 型号、产品名、金额、日期、计量单位和安全标准编号应保留原样，必要时在 value 中附简短中文说明。
""".rstrip()
    return f"""
用户抽取需求：
{query}

请从下面原文中抽取关键信息节点。每个节点必须包含：
- name：节点名称
- value：提取结果；找不到写“未找到”
- evidence：原文依据；找不到写“未找到”
- location：页码、段落或图片位置；找不到写“未定位”
- confidence：高/中/低
- review_status：复核状态，默认写“待复核”
{translation_instruction}

输出 JSON 格式：
{{
  "nodes": [
    {{
      "name": "...",
      "value": "...",
      "evidence": "...",
      "location": "...",
      "confidence": "高",
      "review_status": "待复核"
    }}
  ]
}}

原文：
{context}
""".strip()


def build_context(segments: list[TextSegment], max_chars: int = MAX_CONTEXT_CHARS) -> str:
    chunks: list[str] = []
    used_chars = 0
    for segment in segments:
        text = segment.text.strip()
        if not text:
            continue
        chunk = f"[{segment.location}]\n{text}"
        if used_chars + len(chunk) > max_chars:
            remaining = max_chars - used_chars
            if remaining > 200:
                chunks.append(chunk[:remaining])
            chunks.append("\n[系统提示] 原文较长，后续内容已截断。")
            break
        chunks.append(chunk)
        used_chars += len(chunk)
    return "\n\n".join(chunks)


def build_relevant_context(
    query: str,
    segments: list[TextSegment],
    max_chars: int = MAX_CONTEXT_CHARS,
    max_snippets: int = MAX_CONTEXT_SNIPPETS,
) -> str:
    snippets = extract_relevant_snippets(query, segments, limit=max_snippets)
    if not snippets:
        return build_context(rank_segments_for_query(query, segments), max_chars=max_chars)

    chunks: list[str] = []
    used_chars = 0
    for snippet in snippets:
        chunk = f"[{snippet.location}]\n{snippet.text}"
        if used_chars + len(chunk) > max_chars:
            remaining = max_chars - used_chars
            if remaining > 200:
                chunks.append(chunk[:remaining])
            chunks.append("\n[系统提示] 已只保留与问题最相关的片段，后续片段已截断。")
            break
        chunks.append(chunk)
        used_chars += len(chunk)
    return "\n\n".join(chunks)


def extract_relevant_snippets(query: str, segments: list[TextSegment], limit: int = MAX_CONTEXT_SNIPPETS) -> list[TextSegment]:
    keywords = build_keywords(query)
    ranked: list[tuple[float, int, int, TextSegment]] = []

    for segment_index, segment in enumerate(segments):
        for sentence_index, sentence in enumerate(split_sentences(segment.text)):
            sentence = sentence.strip()
            if not sentence:
                continue
            score = sentence_relevance_score(sentence, keywords)
            if score <= 0:
                continue
            location = f"{segment.location} / 相关句 {sentence_index + 1}"
            ranked.append((score, segment_index, sentence_index, TextSegment(text=sentence[:600], location=location)))

    ranked.sort(key=lambda item: (-item[0], item[1], item[2]))
    return [snippet for _, _, _, snippet in ranked[:limit]]


def rank_segments_for_query(query: str, segments: list[TextSegment], limit: int = 80) -> list[TextSegment]:
    keywords = build_keywords(query)
    ranked: list[tuple[float, int, TextSegment]] = []

    for index, segment in enumerate(segments):
        text = segment.text.strip()
        if not text:
            continue
        sentence_scores = [sentence_relevance_score(sentence, keywords) for sentence in split_sentences(text)]
        best_sentence_score = max(sentence_scores) if sentence_scores else 0.0
        segment_score = best_sentence_score + sentence_relevance_score(text[:1000], keywords) * 0.25
        if segment_score <= 0:
            segment_score = 0.01
        ranked.append((segment_score, index, segment))

    ranked.sort(key=lambda item: (-item[0], item[1]))
    return [segment for _, _, segment in ranked[:limit]]


def should_retry_with_compact_context(exc: Exception, segments: list[TextSegment]) -> bool:
    total_chars = sum(len(segment.text) for segment in segments)
    return total_chars > COMPACT_CONTEXT_CHARS and should_retry_openai_error(exc)


def is_gateway_5xx_error(exc: Exception) -> bool:
    name = exc.__class__.__name__
    status_code = getattr(exc, "status_code", None)
    message = str(exc).lower()
    return (
        status_code in {502, 503, 504}
        or name in {"InternalServerError", "APIStatusError"}
        and any(token in message for token in ("502", "503", "504", "bad gateway", "gateway timeout"))
        or any(token in message for token in ("error code: 502", "bad gateway", "cloudflare_error"))
    )


def compact_error_message(message: str, max_chars: int = 360) -> str:
    compacted = re.sub(r"\s+", " ", message or "").strip()
    if not compacted:
        return "未知错误"
    if len(compacted) <= max_chars:
        return compacted
    return compacted[: max_chars - 1].rstrip() + "…"


def parse_nodes_from_response(raw_response: str) -> list[ExtractionNode]:
    payload = extract_json_from_text(raw_response)
    if isinstance(payload, list):
        raw_nodes = payload
    else:
        raw_nodes = payload.get("nodes", [])

    nodes: list[ExtractionNode] = []
    if not isinstance(raw_nodes, list):
        return nodes

    for item in raw_nodes:
        if not isinstance(item, dict):
            continue
        nodes.append(
            ExtractionNode(
                name=str(item.get("name") or "未命名节点"),
                value=str(item.get("value") or "未找到"),
                evidence=str(item.get("evidence") or "未找到"),
                location=str(item.get("location") or "未定位"),
                confidence=normalize_confidence(str(item.get("confidence") or "低")),
                review_status=normalize_review_status(str(item.get("review_status") or "待复核")),
            )
        )
    return nodes


def fill_missing_nodes_with_heuristics(
    query: str,
    segments: list[TextSegment],
    nodes: list[ExtractionNode],
) -> list[ExtractionNode]:
    heuristic_nodes = heuristic_extract(query, segments)
    if not heuristic_nodes:
        return nodes

    fallback_by_name = {node.name: node for node in heuristic_nodes if not is_not_found_value(node.value)}
    if not fallback_by_name:
        return nodes

    filled: list[ExtractionNode] = []
    for node in nodes:
        fallback = fallback_by_name.get(node.name)
        if fallback is None and len(nodes) == 1 and len(heuristic_nodes) == 1:
            fallback = heuristic_nodes[0]
        if fallback is not None and is_not_found_value(node.value):
            filled.append(
                ExtractionNode(
                    name=node.name or fallback.name,
                    value=fallback.value,
                    evidence=fallback.evidence,
                    location=fallback.location,
                    confidence=fallback.confidence,
                    review_status=node.review_status,
                )
            )
        else:
            filled.append(node)
    return filled


def is_not_found_value(value: str) -> bool:
    normalized = (value or "").strip().lower()
    return normalized in {"", "未找到", "not found", "none", "null", "n/a"}


def extract_json_from_text(text: str) -> dict[str, Any] | list[Any]:
    cleaned = text.strip()
    fence_match = re.search(r"```(?:json)?\s*(.*?)```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    first_object = cleaned.find("{")
    last_object = cleaned.rfind("}")
    first_array = cleaned.find("[")
    last_array = cleaned.rfind("]")

    candidates: list[str] = []
    if first_object != -1 and last_object != -1 and last_object > first_object:
        candidates.append(cleaned[first_object : last_object + 1])
    if first_array != -1 and last_array != -1 and last_array > first_array:
        candidates.append(cleaned[first_array : last_array + 1])

    for candidate in candidates:
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            continue
    raise ValueError("无法从大模型响应中解析 JSON")
