import unittest
from unittest.mock import patch

import fitz

from src.docnode_assistant.extractors import (
    extract_document,
    extract_pdf,
    extract_txt,
    looks_like_garbled_text,
    normalize_ocr_text,
    resolve_tesseract_cmd,
    text_quality_score,
    windows_ocr_language_tags,
)


class ExtractorTests(unittest.TestCase):
    def test_extract_txt_utf8(self):
        segments, warning = extract_txt("第一段\n\n第二段".encode("utf-8"))

        self.assertEqual(warning, "")
        self.assertEqual(len(segments), 2)
        self.assertEqual(segments[0].text, "第一段")
        self.assertEqual(segments[0].location, "段落 1")

    def test_unsupported_file_type(self):
        result = extract_document("demo.xlsx", b"")

        self.assertEqual(result.segments, [])
        self.assertTrue(result.warnings)

    def test_extract_pdf_uses_ocr_when_page_has_no_text(self):
        document = fitz.open()
        document.new_page(width=100, height=100)
        content = document.tobytes()
        document.close()

        with (
            patch("src.docnode_assistant.extractors.has_available_ocr_engine", return_value=True),
            patch("src.docnode_assistant.extractors.render_pdf_page_to_png", return_value=b"png"),
            patch("src.docnode_assistant.extractors.extract_image") as mock_extract_image,
        ):
            mock_extract_image.return_value = (
                [type("Segment", (), {"text": "OCR 识别文本"})()],
                [],
            )
            segments, warnings = extract_pdf(content)

        self.assertEqual(len(segments), 1)
        self.assertEqual(segments[0].text, "OCR 识别文本")
        self.assertEqual(segments[0].location, "第 1 页 OCR")
        self.assertTrue(any("扫描件尝试 OCR" in warning for warning in warnings))

    def test_extract_pdf_uses_ocr_when_text_layer_looks_garbled(self):
        document = fitz.open()
        page = document.new_page(width=200, height=100)
        page.insert_text((20, 40), "合同金额 100 万元")
        content = document.tobytes()
        document.close()

        with (
            patch("src.docnode_assistant.extractors.looks_like_garbled_text", return_value=True),
            patch("src.docnode_assistant.extractors.has_available_ocr_engine", return_value=True),
            patch("src.docnode_assistant.extractors.render_pdf_page_to_png", return_value=b"png"),
            patch("src.docnode_assistant.extractors.extract_image") as mock_extract_image,
        ):
            mock_extract_image.return_value = (
                [type("Segment", (), {"text": "OCR clean text"})()],
                [],
            )
            segments, warnings = extract_pdf(content)

        self.assertEqual(len(segments), 1)
        self.assertEqual(segments[0].text, "OCR clean text")
        self.assertEqual(segments[0].location, "第 1 页 OCR")
        self.assertTrue(any("疑似乱码" in warning for warning in warnings))

    def test_resolve_tesseract_cmd_uses_configured_path(self):
        with patch("src.docnode_assistant.extractors.os.path.exists", return_value=True):
            self.assertEqual(resolve_tesseract_cmd(r"C:\OCR\tesseract.exe"), r"C:\OCR\tesseract.exe")

    def test_windows_ocr_language_tags_follow_ocr_lang(self):
        self.assertEqual(windows_ocr_language_tags("eng"), ["en-US", ""])
        self.assertEqual(windows_ocr_language_tags("chi_sim+eng"), ["en-US", "zh-Hans-CN", ""])
        self.assertEqual(windows_ocr_language_tags("chi_tra"), ["zh-Hant-TW", ""])

    def test_ocr_text_quality_helpers(self):
        clean_text = "Instruction Manual Hurricane Blow Gun Vacuum Cleaner"
        garbled_text = "正常文本\ufffd\ufffd\ufffd\u25a1\u25a1\u25a1\u25a1\u25a1\u25a1\u25a1\u25a1\u25a1\u25a1\u25a1\u25a1"

        self.assertEqual(normalize_ocr_text("I n s t r u c t i o n Manual"), "Instruction Manual")
        self.assertGreater(text_quality_score(clean_text), text_quality_score(garbled_text))
        self.assertTrue(looks_like_garbled_text(garbled_text * 3))


if __name__ == "__main__":
    unittest.main()
