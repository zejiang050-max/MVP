import unittest
from io import BytesIO
from zipfile import ZipFile

from src.docnode_assistant.exporters import build_batch_ledger_xlsx


class ExporterTests(unittest.TestCase):
    def test_batch_ledger_xlsx_has_two_sheets(self):
        payload = build_batch_ledger_xlsx(
            ledger_rows=[
                {
                    "文件名": "contract.txt",
                    "模板名称": "合同关键信息",
                    "处理状态": "已完成",
                    "复核状态": "已确认",
                    "校验问题数": 0,
                    "合同金额": "人民币100万元",
                }
            ],
            detail_rows=[
                {
                    "文件名": "contract.txt",
                    "模板名称": "合同关键信息",
                    "字段名": "合同金额",
                    "抽取值": "人民币100万元",
                    "规范化值": "人民币100万元",
                    "校验状态": "通过",
                    "复核状态": "已确认",
                }
            ],
        )

        with ZipFile(BytesIO(payload)) as archive:
            names = set(archive.namelist())
            workbook = archive.read("xl/workbook.xml").decode("utf-8")
            ledger_xml = archive.read("xl/worksheets/sheet1.xml").decode("utf-8")
            detail_xml = archive.read("xl/worksheets/sheet2.xml").decode("utf-8")

        self.assertIn("xl/worksheets/sheet1.xml", names)
        self.assertIn("xl/worksheets/sheet2.xml", names)
        self.assertIn("台账汇总", workbook)
        self.assertIn("明细结果", workbook)
        self.assertIn("合同金额", ledger_xml)
        self.assertIn("规范化值", detail_xml)


if __name__ == "__main__":
    unittest.main()
