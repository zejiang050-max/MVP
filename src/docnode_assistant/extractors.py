from __future__ import annotations

import importlib.util
import os
import re
import shutil
import subprocess
import tempfile
import unicodedata
from io import BytesIO
from pathlib import Path

from .models import DocumentText, TextSegment


SUPPORTED_EXTENSIONS = {
    "pdf",
    "docx",
    "txt",
    "png",
    "jpg",
    "jpeg",
    "bmp",
    "tif",
    "tiff",
    "webp",
}

IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "bmp", "tif", "tiff", "webp"}
PDF_OCR_ZOOM = 3.0
WINDOWS_OCR_GOOD_SCORE = 0.82


def extract_document(
    filename: str,
    content: bytes,
    ocr_engine: str = "auto",
    ocr_lang: str = "chi_sim+eng",
    tesseract_cmd: str = "",
) -> DocumentText:
    extension = Path(filename).suffix.lower().lstrip(".")
    warnings: list[str] = []

    if extension not in SUPPORTED_EXTENSIONS:
        return DocumentText(
            filename=filename,
            file_type=extension or "unknown",
            segments=[],
            warnings=[f"暂不支持的文件类型：{extension or '未知'}"],
        )

    try:
        if extension == "txt":
            segments, decode_warning = extract_txt(content)
            if decode_warning:
                warnings.append(decode_warning)
        elif extension == "pdf":
            segments, pdf_warnings = extract_pdf(
                content,
                ocr_engine=ocr_engine,
                ocr_lang=ocr_lang,
                tesseract_cmd=tesseract_cmd,
            )
            warnings.extend(pdf_warnings)
        elif extension == "docx":
            segments = extract_docx(content)
        elif extension in IMAGE_EXTENSIONS:
            segments, ocr_warnings = extract_image(
                content,
                ocr_engine=ocr_engine,
                ocr_lang=ocr_lang,
                tesseract_cmd=tesseract_cmd,
            )
            warnings.extend(ocr_warnings)
        else:
            segments = []
    except ImportError as exc:
        package_hint = str(exc) or extension
        segments = []
        warnings.append(f"解析 {extension.upper()} 需要额外依赖：{package_hint}。请安装 requirements.txt 后重试。")
    except Exception as exc:
        segments = []
        warnings.append(f"解析文件时发生错误：{exc}")

    if not segments:
        warnings.append("未提取到可用文本。")

    return DocumentText(filename=filename, file_type=extension, segments=segments, warnings=warnings)


def extract_txt(content: bytes) -> tuple[list[TextSegment], str]:
    warning = ""
    decoded = ""
    used_encoding = ""
    for encoding in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            decoded = content.decode(encoding)
            used_encoding = encoding
            break
        except UnicodeDecodeError:
            continue

    if not decoded and content:
        decoded = content.decode("utf-8", errors="replace")
        warning = "TXT 解码失败，已使用替换字符模式读取。"
    elif used_encoding and used_encoding not in {"utf-8-sig", "utf-8"}:
        warning = f"TXT 使用 {used_encoding} 编码读取。"

    segments: list[TextSegment] = []
    paragraphs = [part.strip() for part in decoded.replace("\r\n", "\n").split("\n\n")]
    if len(paragraphs) <= 1:
        paragraphs = [line.strip() for line in decoded.replace("\r\n", "\n").split("\n")]

    for index, paragraph in enumerate(paragraphs, start=1):
        if paragraph:
            segments.append(TextSegment(text=paragraph, location=f"段落 {index}"))
    return segments, warning


def extract_pdf(
    content: bytes,
    ocr_engine: str = "auto",
    ocr_lang: str = "chi_sim+eng",
    tesseract_cmd: str = "",
) -> tuple[list[TextSegment], list[str]]:
    try:
        import fitz
    except ImportError as exc:
        raise ImportError("PyMuPDF") from exc

    segments: list[TextSegment] = []
    warnings: list[str] = []
    pages_without_text = 0
    pages_with_suspicious_text = 0
    ocr_pages = 0
    can_ocr = has_available_ocr_engine(ocr_engine, tesseract_cmd=tesseract_cmd)

    with fitz.open(stream=content, filetype="pdf") as document:
        for page_index, page in enumerate(document, start=1):
            text = normalize_extracted_text(page.get_text("text", sort=True))
            has_suspicious_text = bool(text and looks_like_garbled_text(text))
            if text and not has_suspicious_text:
                segments.append(TextSegment(text=text, location=f"第 {page_index} 页"))
                continue

            if text:
                pages_with_suspicious_text += 1
            else:
                pages_without_text += 1

            if not can_ocr:
                if text:
                    segments.append(TextSegment(text=text, location=f"第 {page_index} 页"))
                continue

            page_image = render_pdf_page_to_png(page)
            ocr_segments, ocr_warnings = extract_image(
                page_image,
                ocr_engine=ocr_engine,
                ocr_lang=ocr_lang,
                tesseract_cmd=tesseract_cmd,
            )
            if ocr_segments:
                ocr_pages += 1
                for segment_index, segment in enumerate(ocr_segments, start=1):
                    ocr_text = normalize_ocr_text(segment.text)
                    if not ocr_text:
                        continue
                    location = f"第 {page_index} 页 OCR"
                    if len(ocr_segments) > 1:
                        location = f"{location} 区域 {segment_index}"
                    segments.append(TextSegment(text=ocr_text, location=location))
            elif text:
                segments.append(TextSegment(text=text, location=f"第 {page_index} 页"))
            for warning in ocr_warnings:
                append_unique(warnings, f"PDF OCR：{warning}")

    if pages_without_text:
        if can_ocr:
            append_unique(
                warnings,
                f"PDF 有 {pages_without_text} 页未检测到可复制文本，已按扫描件尝试 OCR，成功识别 {ocr_pages} 页。",
            )
        else:
            append_unique(
                warnings,
                "PDF 未检测到可复制文本，疑似扫描件；当前未检测到可用 OCR 引擎。"
                "Windows 可直接使用系统 OCR；其他系统请安装本机 Tesseract 并加入 PATH，"
                "或安装 EasyOCR/PaddleOCR 后重试。",
            )

    if pages_with_suspicious_text:
        if can_ocr:
            append_unique(
                warnings,
                f"PDF 有 {pages_with_suspicious_text} 页可复制文本疑似乱码，已尝试 OCR 重新识别。",
            )
        else:
            append_unique(
                warnings,
                f"PDF 有 {pages_with_suspicious_text} 页可复制文本疑似乱码；当前未检测到可用 OCR 引擎，已保留原始文本。",
            )

    return segments, warnings


def render_pdf_page_to_png(page: object) -> bytes:
    import fitz

    matrix = fitz.Matrix(PDF_OCR_ZOOM, PDF_OCR_ZOOM)
    pixmap = page.get_pixmap(matrix=matrix, alpha=False)
    return pixmap.tobytes("png")


def has_available_ocr_engine(ocr_engine: str = "auto", tesseract_cmd: str = "") -> bool:
    return bool(get_available_ocr_engine(ocr_engine, tesseract_cmd=tesseract_cmd))


def get_available_ocr_engine(ocr_engine: str = "auto", tesseract_cmd: str = "") -> str:
    engine = (ocr_engine or "auto").lower()
    candidates = [engine] if engine != "auto" else ["windows", "tesseract", "easyocr", "paddleocr"]

    for candidate in candidates:
        if candidate == "windows":
            if os.name == "nt":
                return candidate
        elif candidate == "tesseract":
            if importlib.util.find_spec("pytesseract") and resolve_tesseract_cmd(tesseract_cmd):
                return candidate
        elif candidate == "easyocr":
            if importlib.util.find_spec("easyocr"):
                return candidate
        elif candidate == "paddleocr":
            if importlib.util.find_spec("paddleocr"):
                return candidate
    return ""


def resolve_tesseract_cmd(tesseract_cmd: str = "") -> str:
    configured = (tesseract_cmd or os.getenv("TESSERACT_CMD", "")).strip().strip('"')
    candidates = [
        configured,
        shutil.which("tesseract") or "",
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    ]
    for candidate in candidates:
        if candidate and os.path.exists(candidate):
            return candidate
    return ""


def append_unique(items: list[str], item: str) -> None:
    if item and item not in items:
        items.append(item)


def extract_docx(content: bytes) -> list[TextSegment]:
    try:
        from docx import Document
    except ImportError as exc:
        raise ImportError("python-docx") from exc

    document = Document(BytesIO(content))
    segments: list[TextSegment] = []

    for index, paragraph in enumerate(document.paragraphs, start=1):
        text = paragraph.text.strip()
        if text:
            segments.append(TextSegment(text=text, location=f"段落 {index}"))

    for table_index, table in enumerate(document.tables, start=1):
        for row_index, row in enumerate(table.rows, start=1):
            for cell_index, cell in enumerate(row.cells, start=1):
                text = cell.text.strip()
                if text:
                    location = f"表格 {table_index} 行 {row_index} 列 {cell_index}"
                    segments.append(TextSegment(text=text, location=location))
    return segments


def extract_image(
    content: bytes,
    ocr_engine: str = "auto",
    ocr_lang: str = "chi_sim+eng",
    tesseract_cmd: str = "",
) -> tuple[list[TextSegment], list[str]]:
    engine = (ocr_engine or "auto").lower()
    warnings: list[str] = []

    candidates = [engine] if engine != "auto" else ["windows", "tesseract", "easyocr", "paddleocr"]
    for candidate in candidates:
        if candidate == "windows":
            segments, warning = _extract_image_windows_ocr(content, ocr_lang=ocr_lang)
        elif candidate == "tesseract":
            segments, warning = _extract_image_tesseract(
                content,
                ocr_lang=ocr_lang,
                tesseract_cmd=tesseract_cmd,
            )
        elif candidate == "easyocr":
            segments, warning = _extract_image_easyocr(content)
        elif candidate == "paddleocr":
            segments, warning = _extract_image_paddleocr(content)
        else:
            segments, warning = [], f"未知 OCR 引擎：{candidate}"

        if segments:
            segments = [TextSegment(text=normalize_ocr_text(segment.text), location=segment.location) for segment in segments]
            if warning:
                warnings.append(warning)
            return segments, warnings
        if warning:
            warnings.append(warning)

    warnings.append("图片 OCR 未成功。请确认 Windows OCR 可用，或安装 Tesseract、EasyOCR/PaddleOCR，并检查 OCR_ENGINE 配置。")
    return [], warnings


def _extract_image_windows_ocr(content: bytes, ocr_lang: str = "") -> tuple[list[TextSegment], str]:
    if os.name != "nt":
        return [], "Windows OCR 仅支持 Windows 系统。"

    temp_path = ""
    script_path = ""
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".png") as temp_file:
            temp_file.write(content)
            temp_path = temp_file.name

        script_path = write_windows_ocr_script()
        best_text = ""
        best_warning = ""
        best_score = -1.0
        for language_tag in windows_ocr_language_tags(ocr_lang):
            text, warning = run_windows_ocr(script_path, temp_path, language_tag)
            score = text_quality_score(text)
            if score > best_score:
                best_text = text
                best_warning = warning
                best_score = score
            if text and score >= WINDOWS_OCR_GOOD_SCORE:
                break
    except subprocess.TimeoutExpired:
        return [], "Windows OCR 超时。"
    except Exception as exc:
        return [], f"Windows OCR 失败：{exc}"
    finally:
        for path in (temp_path, script_path):
            if path and os.path.exists(path):
                os.unlink(path)

    if best_warning and not best_text:
        return [], best_warning
    text = normalize_ocr_text(best_text)
    if not text:
        return [], "Windows OCR 未识别到文字。"
    return [TextSegment(text=text, location="图片 OCR")], best_warning if not best_text else ""


def run_windows_ocr(script_path: str, image_path: str, language_tag: str) -> tuple[str, str]:
    command = [
        "powershell",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        script_path,
        "-Path",
        image_path,
    ]
    if language_tag:
        command.extend(["-LanguageTag", language_tag])

    completed = subprocess.run(
        command,
        capture_output=True,
        check=False,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    if completed.returncode != 0:
        error = (completed.stderr or completed.stdout).strip()
        label = language_tag or "系统默认语言"
        return "", f"Windows OCR（{label}）失败：{error or '未知错误'}"
    return completed.stdout.strip(), ""


def windows_ocr_language_tags(ocr_lang: str = "") -> list[str]:
    normalized = (ocr_lang or "").lower().replace("-", "_")
    tags: list[str] = []
    if any(token in normalized for token in ("eng", "en_us", "en")):
        tags.append("en-US")
    if any(token in normalized for token in ("chi_sim", "ch_sim", "chs", "zh_hans", "zh_cn", "zh")):
        tags.append("zh-Hans-CN")
    if any(token in normalized for token in ("chi_tra", "ch_tra", "cht", "zh_hant", "zh_tw")):
        tags.append("zh-Hant-TW")
    tags.append("")
    return list(dict.fromkeys(tags))


def write_windows_ocr_script() -> str:
    script = r'''
param([string]$Path, [string]$LanguageTag)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType = WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null
[Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime] | Out-Null

function Await($AsyncOperation, $ResultType) {
    $asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
    })[0]
    $task = $asTask.MakeGenericMethod($ResultType).Invoke($null, @($AsyncOperation))
    $task.Wait()
    return $task.Result
}

$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($Path)) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenReadAsync()) ([Windows.Storage.Streams.IRandomAccessStreamWithContentType])
$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = $null
if ($LanguageTag) {
    $language = [Windows.Globalization.Language]::new($LanguageTag)
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($language)
}
if ($null -eq $engine) {
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
}
if ($null -eq $engine) {
    throw 'No Windows OCR engine is available.'
}
$result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
$result.Text
'''
    with tempfile.NamedTemporaryFile(delete=False, suffix=".ps1", mode="w", encoding="utf-8") as temp_file:
        temp_file.write(script)
        return temp_file.name


def _extract_image_tesseract(
    content: bytes,
    ocr_lang: str,
    tesseract_cmd: str = "",
) -> tuple[list[TextSegment], str]:
    try:
        from PIL import Image
        import pytesseract
    except ImportError:
        return [], "Tesseract OCR 需要 pillow 和 pytesseract。"

    try:
        resolved_cmd = resolve_tesseract_cmd(tesseract_cmd)
        if resolved_cmd:
            pytesseract.pytesseract.tesseract_cmd = resolved_cmd
        image = Image.open(BytesIO(content))
        text = pytesseract.image_to_string(image, lang=ocr_lang).strip()
    except pytesseract.TesseractNotFoundError:
        return [], "未找到本机 Tesseract 程序。请安装 Tesseract 并加入 PATH，或在 .env 配置 TESSERACT_CMD。"
    except Exception as exc:
        return [], f"Tesseract OCR 失败：{exc}"

    if not text:
        return [], "Tesseract OCR 未识别到文字。"
    return [TextSegment(text=text, location="图片 OCR")], ""


def _extract_image_easyocr(content: bytes) -> tuple[list[TextSegment], str]:
    try:
        import easyocr
        import numpy as np
        from PIL import Image
    except ImportError:
        return [], "EasyOCR 需要安装 easyocr、numpy 和 pillow。"

    try:
        image = Image.open(BytesIO(content)).convert("RGB")
        reader = easyocr.Reader(["ch_sim", "en"], gpu=False)
        results = reader.readtext(np.array(image))
    except Exception as exc:
        return [], f"EasyOCR 失败：{exc}"

    segments: list[TextSegment] = []
    for index, result in enumerate(results, start=1):
        box, text, confidence = result
        if not text.strip():
            continue
        location = f"图片区域 {index}，bbox={_compact_bbox(box)}，ocr_conf={confidence:.2f}"
        segments.append(TextSegment(text=text.strip(), location=location))
    return segments, ""


def _extract_image_paddleocr(content: bytes) -> tuple[list[TextSegment], str]:
    try:
        from paddleocr import PaddleOCR
    except ImportError:
        return [], "PaddleOCR 需要安装 paddleocr。"

    temp_path = ""
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".png") as temp_file:
            temp_file.write(content)
            temp_path = temp_file.name

        ocr = PaddleOCR(use_angle_cls=True, lang="ch", show_log=False)
        results = ocr.ocr(temp_path, cls=True)
    except Exception as exc:
        return [], f"PaddleOCR 失败：{exc}"
    finally:
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)

    segments: list[TextSegment] = []
    flat_results = results[0] if results and isinstance(results[0], list) else []
    for index, item in enumerate(flat_results, start=1):
        try:
            box = item[0]
            text = item[1][0]
            confidence = float(item[1][1])
        except (IndexError, TypeError, ValueError):
            continue
        if text.strip():
            location = f"图片区域 {index}，bbox={_compact_bbox(box)}，ocr_conf={confidence:.2f}"
            segments.append(TextSegment(text=text.strip(), location=location))
    return segments, ""


def _compact_bbox(box: object) -> str:
    try:
        points = []
        for point in box:
            x, y = point[:2]
            points.append(f"({int(x)},{int(y)})")
        return "[" + ",".join(points) + "]"
    except Exception:
        return "未定位"


def normalize_extracted_text(text: str) -> str:
    return clean_text(text).strip()


def normalize_ocr_text(text: str) -> str:
    cleaned = clean_text(text)
    cleaned = re.sub(
        r"(?<![A-Za-z])(?:[A-Za-z]\s+){3,}[A-Za-z](?![A-Za-z])",
        lambda match: re.sub(r"\s+", "", match.group(0)),
        cleaned,
    )
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    return cleaned.strip()


def clean_text(text: str) -> str:
    cleaned = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    cleaned = cleaned.replace("\x00", "").replace("\ufeff", "")
    cleaned = re.sub(r"[\u200b-\u200f\u202a-\u202e]", "", cleaned)
    return cleaned


def looks_like_garbled_text(text: str) -> bool:
    compact = "".join(char for char in text if not char.isspace())
    if len(compact) < 30:
        return False

    replacement_ratio = compact.count("\ufffd") / len(compact)
    if replacement_ratio >= 0.01:
        return True

    bad_chars = sum(1 for char in compact if is_bad_text_char(char))
    if bad_chars / len(compact) >= 0.08:
        return True

    useful_chars = sum(1 for char in compact if char.isalpha() or char.isdigit())
    return useful_chars / len(compact) < 0.35


def text_quality_score(text: str) -> float:
    compact = "".join(char for char in normalize_ocr_text(text) if not char.isspace())
    if not compact:
        return 0.0

    useful_chars = sum(1 for char in compact if char.isalpha() or char.isdigit())
    bad_chars = sum(1 for char in compact if is_bad_text_char(char))
    replacement_chars = compact.count("\ufffd")
    useful_ratio = useful_chars / len(compact)
    bad_ratio = (bad_chars + replacement_chars) / len(compact)
    return max(0.0, min(1.0, useful_ratio - bad_ratio * 2))


def is_bad_text_char(char: str) -> bool:
    if char in {"\ufffd", "\u25a1", "\u25a0", "\u25ab", "\u25ad", "\u25cc"}:
        return True
    category = unicodedata.category(char)
    if category in {"Cc", "Cs", "Co", "Cn"}:
        return True
    return False
