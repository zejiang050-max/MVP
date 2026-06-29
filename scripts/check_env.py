from __future__ import annotations

import importlib.util
import sys

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from src.docnode_assistant.config import load_config
from src.docnode_assistant.extractors import get_available_ocr_engine, resolve_tesseract_cmd


DEPENDENCIES = {
    "streamlit": "Streamlit UI",
    "fitz": "PDF parser PyMuPDF",
    "docx": "Word parser python-docx",
    "openai": "OpenAI SDK",
    "PIL": "Image library pillow",
    "pytesseract": "Tesseract OCR wrapper",
    "easyocr": "Optional OCR EasyOCR",
    "paddleocr": "Optional OCR PaddleOCR",
}


def main() -> int:
    config = load_config()
    print(f"Python: {sys.version.split()[0]}")
    print("Dependency check:")
    for module_name, label in DEPENDENCIES.items():
        status = "OK" if importlib.util.find_spec(module_name) else "MISSING"
        print(f"- {label} ({module_name}): {status}")

    tesseract_path = resolve_tesseract_cmd(config.tesseract_cmd)
    tesseract_status = "OK" if tesseract_path else "MISSING"
    print(f"- Native Tesseract executable (tesseract): {tesseract_status}")
    if tesseract_path:
        print(f"  path: {tesseract_path}")
    windows_ocr_status = "OK" if get_available_ocr_engine("windows") else "MISSING"
    print(f"- Windows OCR engine (windows): {windows_ocr_status}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
