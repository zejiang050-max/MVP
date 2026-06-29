import unittest

from src.docnode_assistant.templates import (
    CUSTOM_TEMPLATE_ID,
    TEMPLATES,
    apply_template_fields,
    build_template_query,
    get_template_version,
    template_options,
)


class TemplateTests(unittest.TestCase):
    def test_template_options_include_custom_and_three_builtin_templates(self):
        options = template_options("zh")

        self.assertEqual(options[CUSTOM_TEMPLATE_ID], "自定义")
        self.assertEqual(len(TEMPLATES), 3)
        self.assertIn("contract_key_info", options)
        self.assertIn("company_policy", options)
        self.assertIn("regulatory_compliance", options)

    def test_contract_template_fields_are_fixed(self):
        fields = TEMPLATES["contract_key_info"].fields

        self.assertEqual(
            fields,
            (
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
        )

    def test_template_active_version_defaults_to_v2_for_pilot_iteration(self):
        self.assertEqual(TEMPLATES["contract_key_info"].version, "v2")
        self.assertEqual(get_template_version("contract_key_info"), "v2")
        self.assertTrue(any(version.version == "v1" for version in TEMPLATES["contract_key_info"].versions))
        self.assertTrue(any(version.version == "v2" and version.active for version in TEMPLATES["contract_key_info"].versions))
        self.assertEqual(get_template_version("missing"), "v1")

    def test_build_template_query_mentions_all_regulatory_fields(self):
        query = build_template_query("regulatory_compliance", "zh")

        for field in TEMPLATES["regulatory_compliance"].fields:
            self.assertIn(field, query)
        self.assertIn("每个字段输出一条节点", query)

    def test_apply_template_fields_orders_and_fills_missing_records(self):
        records = [
            {
                "name": "乙方",
                "value": "乙方公司",
                "evidence": "乙方：乙方公司",
                "location": "第 1 页",
                "confidence": "高",
            }
        ]

        normalized = apply_template_fields("contract_key_info", records)

        self.assertEqual(normalized[0]["name"], "合同名称")
        self.assertEqual(normalized[0]["value"], "未找到")
        self.assertEqual(normalized[0]["review_status"], "待复核")
        self.assertEqual(normalized[0]["normalized_value"], "")
        self.assertEqual(normalized[0]["validation_status"], "")
        self.assertEqual(normalized[2]["name"], "乙方")
        self.assertEqual(normalized[2]["value"], "乙方公司")


if __name__ == "__main__":
    unittest.main()
