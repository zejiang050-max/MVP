from __future__ import annotations

from typing import Any

from .config import load_config
from .llm_client import NodeExtractor
from .models import TextSegment
from .pilot import build_pilot_metrics
from .storage import get_saved_extraction, list_batch_items, list_pilot_feedback
from .templates import (
    CUSTOM_TEMPLATE_ID,
    TEMPLATES,
    apply_template_fields,
    build_template_query,
    get_template,
)
from .validators import validate_records

try:
    from fastapi import Depends, FastAPI, Header, HTTPException, Request
    from pydantic import BaseModel, Field
except ImportError:  # pragma: no cover - exercised only when optional deps are absent.
    FastAPI = None  # type: ignore[assignment]

    def Header(default: str = "") -> str:  # type: ignore[no-redef]
        return default

    class HTTPException(RuntimeError):  # type: ignore[no-redef]
        def __init__(self, status_code: int, detail: str) -> None:
            super().__init__(detail)
            self.status_code = status_code
            self.detail = detail


if FastAPI is None:  # pragma: no cover
    app = None
else:
    app = FastAPI(title="DocNode Assistant API", version="0.1.0")


    class ExtractRequest(BaseModel):
        text: str = Field(..., min_length=1)
        template_id: str = "custom"
        query: str = ""
        filename: str = "api_input.txt"
        location: str = "API"
        output_language: str = "zh"
        translate_to_simplified_chinese: bool = True


    @app.on_event("startup")
    def _warn_when_token_missing() -> None:
        if not _api_token():
            print("API_TOKEN is not configured; API access is limited to local development clients.")


    @app.get("/health")
    def health(_: None = Depends(_require_api_token)) -> dict[str, str]:
        return {"status": "ok"}


    @app.get("/templates")
    def templates(_: None = Depends(_require_api_token)) -> dict[str, Any]:
        return {
            "templates": [
                {
                    "id": CUSTOM_TEMPLATE_ID,
                    "name": "自定义",
                    "version": "v1",
                    "active_version": "v1",
                    "versions": [{"version": "v1", "changelog": "自定义模板", "active": True}],
                    "fields": [],
                },
                *[
                    {
                        "id": template.id,
                        "name": template.name_zh,
                        "name_en": template.name_en,
                        "version": template.version,
                        "active_version": template.version,
                        "versions": [
                            {
                                "version": version.version,
                                "changelog": version.changelog,
                                "active": version.active,
                            }
                            for version in template.versions
                        ],
                        "fields": list(template.fields),
                    }
                    for template in TEMPLATES.values()
                ],
            ]
        }


    @app.post("/extract")
    def extract(payload: ExtractRequest, _: None = Depends(_require_api_token)) -> dict[str, Any]:
        config = load_config()
        template = get_template(payload.template_id)
        template_id = payload.template_id if template is not None else CUSTOM_TEMPLATE_ID
        query = payload.query.strip() or build_template_query(template_id, payload.output_language)
        if not query:
            query = "抽取文档中的关键信息"
        segments = [TextSegment(text=payload.text, location=payload.location or payload.filename)]
        result = NodeExtractor(config).extract(
            query=query,
            segments=segments,
            output_language=payload.output_language,
            translate_to_simplified_chinese=payload.translate_to_simplified_chinese,
        )
        records = apply_template_fields(template_id, [node.to_dict() for node in result.nodes])
        records = validate_records(template_id, records, segments)
        return {
            "mode": result.mode,
            "template_id": template_id,
            "template_name": template.name_zh if template is not None else "自定义",
            "template_version": template.version if template is not None else "v1",
            "nodes": records,
            "warnings": result.warnings,
        }


    @app.get("/extractions/{extraction_id}")
    def extraction_detail(extraction_id: int, _: None = Depends(_require_api_token)) -> dict[str, Any]:
        saved = get_saved_extraction(extraction_id)
        if saved is None:
            raise HTTPException(status_code=404, detail="Extraction not found")
        result = saved.result if isinstance(saved.result, dict) else {}
        result.setdefault("template_version", result.get("template_version") or "v1")
        return {
            "id": saved.id,
            "created_at": saved.created_at,
            "title": saved.title,
            "query": saved.query,
            "mode": saved.mode,
            "documents": saved.documents,
            "result": result,
        }


    @app.get("/metrics/pilot")
    def pilot_metrics(
        start_date: str = "",
        end_date: str = "",
        template_name: str = "",
        template_version: str = "",
        username: str = "",
        issue_type: str = "",
        _: None = Depends(_require_api_token),
    ) -> dict[str, Any]:
        return build_pilot_metrics(
            list_batch_items(limit=1000),
            list_pilot_feedback(limit=1000),
            start_date=start_date,
            end_date=end_date,
            template_name=template_name,
            template_version=template_version,
            username=username,
            issue_type=issue_type,
        )


def _api_token() -> str:
    return load_config().api_token


def _require_api_token(
    request: Request,
    authorization: str = Header(default=""),
    x_api_token: str = Header(default=""),
) -> None:
    expected = _api_token()
    if expected:
        supplied = _extract_bearer_token(authorization) or x_api_token.strip()
        if supplied != expected:
            raise HTTPException(status_code=401, detail="Invalid API token")
        return

    host = request.client.host if request.client else ""
    if host not in {"127.0.0.1", "::1", "localhost", "testclient"}:
        raise HTTPException(status_code=403, detail="API_TOKEN is required for non-local access")


def _extract_bearer_token(value: str) -> str:
    text = value.strip()
    if text.lower().startswith("bearer "):
        return text[7:].strip()
    return ""
