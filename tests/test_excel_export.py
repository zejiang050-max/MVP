import unittest
from io import BytesIO
from zipfile import ZipFile

from src.docnode_assistant.excel_export import EXCEL_COLUMNS, build_extraction_xlsx


class ExcelExportTests(unittest.TestCase):
    def test_build_extraction_xlsx_contains_headers_and_rows(self):
        payload = build_extraction_xlsx(
            [
                {
                    "文件名": "contract.txt",
                    "模板名称": "合同关键信息",
                    "字段名": "甲方",
                    "抽取值": "示例公司",
                    "原文依据": "甲方：示例公司",
                    "位置": "contract.txt / 第 1 页",
                    "置信度": "高",
                    "复核状态": "待复核",
                    "normalized_value": "示例公司",
                    "validation_status": "通过",
                    "validation_message": "基础校验通过",
                    "evidence_status": "已定位",
                    "evidence_context": "合同正文。甲方：示例公司。乙方：示例二。",
                }
            ]
        )

        with ZipFile(BytesIO(payload)) as archive:
            names = set(archive.namelist())
            sheet_xml = archive.read("xl/worksheets/sheet1.xml").decode("utf-8")

        self.assertIn("[Content_Types].xml", names)
        self.assertIn("xl/workbook.xml", names)
        for column in EXCEL_COLUMNS:
            self.assertIn(column, sheet_xml)
        self.assertIn("示例公司", sheet_xml)
        self.assertIn("待复核", sheet_xml)
        self.assertIn("normalized_value", sheet_xml)
        self.assertIn("validation_status", sheet_xml)
        self.assertIn("validation_message", sheet_xml)
        self.assertIn("evidence_status", sheet_xml)
        self.assertIn("evidence_context", sheet_xml)
        self.assertIn("已定位", sheet_xml)


if __name__ == "__main__":
    unittest.main()
