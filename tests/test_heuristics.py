import unittest

from src.docnode_assistant.heuristics import extract_requested_nodes, heuristic_extract
from src.docnode_assistant.models import TextSegment


class HeuristicTests(unittest.TestCase):
    def test_extract_requested_nodes(self):
        nodes = extract_requested_nodes("提取合同甲乙方、金额、付款节点、违约责任")

        self.assertEqual(nodes, ["甲乙方", "金额", "付款节点", "违约责任"])

    def test_heuristic_extract_finds_amount(self):
        segments = [
            TextSegment(
                text="甲方：北京示例科技有限公司；乙方：上海样例服务有限公司。合同金额：人民币100万元。",
                location="第 1 页",
            )
        ]

        result = heuristic_extract("提取金额", segments)

        self.assertEqual(result[0].name, "金额")
        self.assertIn("100万元", result[0].value)
        self.assertEqual(result[0].location, "第 1 页")

    def test_heuristic_extract_returns_not_found(self):
        segments = [TextSegment(text="本文档没有相关信息。", location="段落 1")]

        result = heuristic_extract("提取违约责任", segments)

        self.assertEqual(result[0].value, "未找到")
        self.assertEqual(result[0].location, "未定位")

    def test_heuristic_extract_finds_legal_violation_context(self):
        segments = [
            TextSegment(text="第一章 总则。本条例适用于民用无人驾驶航空器飞行活动。", location="第 1 页"),
            TextSegment(
                text="未经批准，不得在管制空域内实施无人驾驶航空器飞行活动。违反本规定的，由有关部门依法处罚。",
                location="第 2 页",
            ),
        ]

        result = heuristic_extract("怎样驾驶无人机会违反法律", segments)

        self.assertIn("未经批准", result[0].value)
        self.assertEqual(result[0].location, "第 2 页")

    def test_heuristic_extract_finds_small_drone_max_takeoff_weight(self):
        segments = [
            TextSegment(
                text=(
                    "微型无人机：空机重量小于0.25千克。轻型无人机：空机重量不超过4千克，"
                    "且最大起飞重量不超过7千克。小型无人机：空机重量不超过15千克，"
                    "且最大起飞重量不超过25千克。"
                ),
                location="段落 1",
            )
        ]

        result = heuristic_extract("小型无人机最大起飞重量", segments)

        self.assertEqual(result[0].value, "不超过25千克")
        self.assertIn("小型无人机", result[0].evidence)
        self.assertEqual(result[0].location, "段落 1")


if __name__ == "__main__":
    unittest.main()
