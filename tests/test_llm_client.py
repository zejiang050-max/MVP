import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from src.docnode_assistant.config import AppConfig
from src.docnode_assistant.llm_client import (
    build_system_message,
    build_prompt,
    build_relevant_context,
    call_chat_completion_with_retry,
    compact_error_message,
    describe_openai_error,
    extract_chat_content,
    extract_json_from_text,
    extract_relevant_snippets,
    fallback_warning,
    fill_missing_nodes_with_heuristics,
    looks_like_html,
    parse_nodes_from_response,
    rank_segments_for_query,
    should_retry_openai_error,
    should_retry_with_compact_context,
)
from src.docnode_assistant.models import ExtractionNode, TextSegment


class LLMClientTests(unittest.TestCase):
    def test_extract_json_from_fenced_text(self):
        payload = extract_json_from_text(
            '```json\n{"nodes":[{"name":"金额","value":"未找到"}]}\n```'
        )

        self.assertEqual(payload["nodes"][0]["name"], "金额")

    def test_parse_nodes_normalizes_missing_fields(self):
        nodes = parse_nodes_from_response('{"nodes":[{"name":"金额"}]}')

        self.assertEqual(nodes[0].value, "未找到")
        self.assertEqual(nodes[0].location, "未定位")
        self.assertEqual(nodes[0].confidence, "低")
        self.assertEqual(nodes[0].review_status, "待复核")

    def test_parse_nodes_normalizes_review_status(self):
        nodes = parse_nodes_from_response(
            '{"nodes":[{"name":"金额","review_status":"invalid"}]}'
        )

        self.assertEqual(nodes[0].to_dict()["review_status"], "待复核")

    def test_extract_chat_content_from_string_response(self):
        self.assertEqual(extract_chat_content(" OK "), "OK")

    def test_extract_chat_content_from_dict_response(self):
        response = {"choices": [{"message": {"content": "OK"}}]}

        self.assertEqual(extract_chat_content(response), "OK")

    def test_looks_like_html(self):
        self.assertTrue(looks_like_html("<!doctype html><html></html>"))
        self.assertFalse(looks_like_html('{"nodes": []}'))

    def test_should_retry_connection_error(self):
        exc = type("APIConnectionError", (Exception,), {})("Connection error.")

        self.assertTrue(should_retry_openai_error(exc))

    def test_should_retry_gateway_error(self):
        exc = type("InternalServerError", (Exception,), {})("Error code: 502 - Bad gateway")

        self.assertTrue(should_retry_openai_error(exc))

    def test_describe_gateway_error_is_compact(self):
        config = AppConfig(
            openai_api_key="key",
            openai_model="model",
            openai_base_url="https://example.com/v1",
            llm_timeout_seconds=1,
            ocr_engine="auto",
            ocr_lang="chi_sim+eng",
            tesseract_cmd="",
            env_file=Path(".env"),
        )
        exc = type("InternalServerError", (Exception,), {})(
            "Error code: 502 - {'title': 'Error 502: Bad gateway', 'detail': 'The origin web server returned "
            "an invalid or incomplete response to Cloudflare.'}"
        )

        message = describe_openai_error(exc, config)

        self.assertIn("502/5xx 网关错误", message)
        self.assertNotIn("developers.cloudflare.com", message)

    def test_compact_error_message_shortens_long_details(self):
        message = compact_error_message("x" * 500, max_chars=80)

        self.assertLessEqual(len(message), 80)
        self.assertTrue(message.endswith("…"))

    def test_should_retry_with_compact_context_only_for_long_inputs(self):
        exc = type("RuntimeError", (Exception,), {})("Error code: 502 - Bad gateway")
        short_segments = [TextSegment(text="short", location="page 1")]
        long_segments = [TextSegment(text="x" * 13000, location="page 1")]

        self.assertFalse(should_retry_with_compact_context(exc, short_segments))
        self.assertTrue(should_retry_with_compact_context(exc, long_segments))

    def test_call_chat_completion_retries_transient_error(self):
        config = AppConfig(
            openai_api_key="key",
            openai_model="model",
            openai_base_url="https://example.com/v1",
            llm_timeout_seconds=1,
            ocr_engine="auto",
            ocr_lang="chi_sim+eng",
            tesseract_cmd="",
            env_file=Path(".env"),
        )
        client = Mock()
        response = object()
        transient_error = type("APIConnectionError", (Exception,), {})("Connection error.")
        client.chat.completions.create.side_effect = [transient_error, response]

        with patch("src.docnode_assistant.llm_client.time.sleep"):
            result = call_chat_completion_with_retry(
                client=client,
                config=config,
                model="model",
                messages=[{"role": "user", "content": "ping"}],
            )

        self.assertIs(result, response)
        self.assertEqual(client.chat.completions.create.call_count, 2)

    def test_build_prompt_can_use_english(self):
        prompt = build_prompt(
            query="Extract amount",
            segments=[TextSegment(text="Amount: 100", location="demo.txt / page 1")],
            output_language="en",
        )

        self.assertIn("User extraction request", prompt)
        self.assertIn("Not found", prompt)
        self.assertIn("review_status", prompt)

    def test_build_prompt_can_translate_foreign_results_to_chinese(self):
        prompt = build_prompt(
            query="提取产品名称和安全注意事项",
            segments=[TextSegment(text="Instruction Manual: Hurricane Blow Gun Vacuum Cleaner", location="page 1")],
            output_language="zh",
            translate_to_simplified_chinese=True,
        )
        system_message = build_system_message("zh", translate_to_simplified_chinese=True)

        self.assertIn("翻译要求", prompt)
        self.assertIn("name 和 value 翻译为简体中文", prompt)
        self.assertIn("evidence 保留原文", prompt)
        self.assertIn("将 name 和 value 翻译为简体中文", system_message)

    def test_rank_segments_prioritizes_query_relevant_content(self):
        segments = [
            TextSegment(text="这是一段普通背景介绍，没有实际规则。", location="第 1 页"),
            TextSegment(
                text="未经批准，不得在管制空域内实施无人驾驶航空器飞行活动。违反本规定的，由有关部门依法处罚。",
                location="第 2 页",
            ),
            TextSegment(text="附录：术语解释。", location="第 3 页"),
        ]

        ranked = rank_segments_for_query("怎样驾驶无人机会违反法律", segments)

        self.assertEqual(ranked[0].location, "第 2 页")

    def test_build_relevant_context_uses_matching_sentences(self):
        segments = [
            TextSegment(text="普通背景。" * 1000, location="第 1 页"),
            TextSegment(
                text="未经批准，不得在管制空域内实施无人驾驶航空器飞行活动。违反本规定的，由有关部门依法处罚。",
                location="第 2 页",
            ),
        ]

        context = build_relevant_context("怎样驾驶无人机会违反法律", segments, max_chars=1000, max_snippets=3)
        snippets = extract_relevant_snippets("怎样驾驶无人机会违反法律", segments, limit=3)

        self.assertIn("未经批准", context)
        self.assertIn("依法处罚", context)
        self.assertNotIn("普通背景", context)
        self.assertEqual(snippets[0].location, "第 2 页 / 相关句 1")

    def test_fill_missing_nodes_with_heuristics_uses_source_match(self):
        segments = [
            TextSegment(
                text="小型无人机：空机重量不超过15千克，且最大起飞重量不超过25千克。",
                location="段落 1",
            )
        ]
        model_nodes = [
            ExtractionNode(
                name="小型无人机最大起飞重量",
                value="未找到",
                evidence="未找到",
                location="未定位",
                confidence="高",
            )
        ]

        filled = fill_missing_nodes_with_heuristics("小型无人机最大起飞重量", segments, model_nodes)

        self.assertEqual(filled[0].value, "不超过25千克")
        self.assertIn("最大起飞重量不超过25千克", filled[0].evidence)
        self.assertEqual(filled[0].location, "段落 1")

    def test_fallback_warning_can_use_english(self):
        warning = fallback_warning("missing_key", "en")

        self.assertIn("OPENAI_API_KEY", warning)
        self.assertIn("rule-based fallback", warning)


if __name__ == "__main__":
    unittest.main()
