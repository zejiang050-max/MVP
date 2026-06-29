from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = PROJECT_ROOT / ".env"


def _load_dotenv() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(dotenv_path=ENV_FILE, override=True, encoding="utf-8-sig")


@dataclass(frozen=True)
class AppConfig:
    openai_api_key: str
    openai_model: str
    openai_base_url: str
    llm_timeout_seconds: float
    ocr_engine: str
    ocr_lang: str
    tesseract_cmd: str
    env_file: Path
    app_env: str = "local"
    api_token: str = ""
    admin_username: str = "admin"
    admin_password: str = ""
    max_file_size_mb: float = 25.0
    max_batch_files: int = 10
    allowed_extensions: tuple[str, ...] = ("pdf", "docx", "txt", "png", "jpg", "jpeg", "bmp", "tiff", "webp")
    data_retention_days: int = 180


def load_config() -> AppConfig:
    _load_dotenv()
    return AppConfig(
        app_env=os.getenv("APP_ENV", "local").strip() or "local",
        api_token=os.getenv("API_TOKEN", "").strip(),
        openai_api_key=os.getenv("OPENAI_API_KEY", "").strip(),
        openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini",
        openai_base_url=normalize_openai_base_url(os.getenv("OPENAI_BASE_URL", "")),
        llm_timeout_seconds=_float_env("LLM_TIMEOUT_SECONDS", 60.0),
        ocr_engine=os.getenv("OCR_ENGINE", "auto").strip().lower() or "auto",
        ocr_lang=os.getenv("OCR_LANG", "chi_sim+eng").strip() or "chi_sim+eng",
        tesseract_cmd=os.getenv("TESSERACT_CMD", "").strip(),
        env_file=ENV_FILE,
        admin_username=os.getenv("ADMIN_USERNAME", "admin").strip() or "admin",
        admin_password=os.getenv("ADMIN_PASSWORD", "").strip(),
        max_file_size_mb=_float_env("MAX_FILE_SIZE_MB", 25.0),
        max_batch_files=_int_env("MAX_BATCH_FILES", 10),
        allowed_extensions=_tuple_env(
            "ALLOWED_EXTENSIONS",
            ("pdf", "docx", "txt", "png", "jpg", "jpeg", "bmp", "tiff", "webp"),
        ),
        data_retention_days=_int_env("DATA_RETENTION_DAYS", 180),
    )


def _float_env(name: str, default: float) -> float:
    raw_value = os.getenv(name, "").strip()
    if not raw_value:
        return default
    try:
        return max(0.1, float(raw_value))
    except ValueError:
        return default


def _int_env(name: str, default: int) -> int:
    raw_value = os.getenv(name, "").strip()
    if not raw_value:
        return default
    try:
        return max(1, int(raw_value))
    except ValueError:
        return default


def _tuple_env(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    raw_value = os.getenv(name, "").strip()
    if not raw_value:
        return default
    values = [item.strip().lower().lstrip(".") for item in raw_value.split(",")]
    return tuple(item for item in values if item)


def normalize_openai_base_url(value: str) -> str:
    base_url = value.strip().strip('"').strip("'").rstrip("/")
    if not base_url:
        return ""
    if base_url.endswith("/v1"):
        return base_url
    if base_url.startswith(("http://", "https://")):
        return f"{base_url}/v1"
    return base_url
