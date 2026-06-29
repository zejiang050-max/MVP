from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any

import streamlit as st

from src.docnode_assistant.audit import (
    export_audit_csv,
    export_audit_xlsx,
    list_audit_logs,
    log_audit,
)
from src.docnode_assistant.auth import (
    authenticate,
    create_auth_session,
    create_user,
    ensure_admin_user,
    get_user_by_session_token,
    list_users,
    reset_user_password,
    revoke_auth_session,
    set_user_active,
    update_user_role,
)
from src.docnode_assistant.config import load_config
from src.docnode_assistant.batch import (
    BATCH_STATUS_OPTIONS,
    BatchDocumentResult,
    build_batch_summary,
    build_detail_rows,
    build_ledger_rows,
    classify_failure,
    count_validation_issues,
    derive_processing_status,
    summarize_review_status,
)
from src.docnode_assistant.excel_export import build_extraction_xlsx
from src.docnode_assistant.exporters import build_batch_ledger_xlsx
from src.docnode_assistant.extractors import SUPPORTED_EXTENSIONS, extract_document
from src.docnode_assistant.llm_client import NodeExtractor
from src.docnode_assistant.models import REVIEW_STATUS_OPTIONS, TextSegment
from src.docnode_assistant.pilot import build_pilot_metrics, build_pilot_report_xlsx
from src.docnode_assistant.security import (
    ROLES,
    has_permission,
    safe_export_filename,
    sanitize_error_message,
    validate_batch_file_count,
    validate_upload_file,
)
from src.docnode_assistant.storage import (
    SavedDocument,
    create_batch_job,
    delete_batch_item,
    delete_saved_extraction,
    delete_saved_document,
    get_batch_item,
    get_saved_extraction,
    get_saved_document,
    list_batch_items,
    list_batch_jobs,
    list_pilot_feedback,
    list_saved_extractions,
    list_saved_documents,
    rename_saved_extraction,
    rename_saved_document,
    save_batch_item,
    save_extraction,
    save_pilot_feedback,
    save_recognized_document,
    update_batch_item,
    update_batch_job_counts,
)
from src.docnode_assistant.templates import (
    CUSTOM_TEMPLATE_ID,
    apply_template_fields,
    build_template_query,
    get_template,
    get_template_version,
    template_options,
)
from src.docnode_assistant.validators import apply_review_decisions, find_evidence, validate_records


MAX_UPLOAD_FILES = 10
LANGUAGE_OPTIONS = {
    "简体中文": "zh",
    "English": "en",
}

TEXT = {
    "zh": {
        "page_title": "智能文档节点抽取助手",
        "language": "语言 / Language",
        "runtime_config": "运行配置",
        "env_caption": "环境变量可在 `.env` 中配置",
        "reload_config": "重新加载配置",
        "config_file": "配置文件",
        "llm_model": "LLM 模型",
        "llm_timeout": "LLM 超时",
        "ocr_engine": "OCR 引擎",
        "ocr_lang": "OCR 语言",
        "tesseract_configured": "Tesseract 路径：已配置",
        "api_key_configured": "已配置 OPENAI_API_KEY",
        "key_length": "Key 长度",
        "api_key_missing": "未配置 OPENAI_API_KEY，将使用规则降级抽取",
        "saved_records": "保存记录",
        "no_saved_records": "暂无保存记录",
        "saved_documents": "文档库",
        "saved_documents_caption": "上传文档入库，或选择之前保存的识别文本直接参与本次关键信息抽取。",
        "saved_documents_upload": "上传文档到文档库",
        "saved_documents_upload_help": "上传后会识别文本并保存到文档库，后续可直接选择使用。",
        "save_uploaded_documents_to_library": "保存上传文档到文档库",
        "saved_documents_upload_empty": "请先选择要入库的文档。",
        "saved_documents_search": "搜索已保存文档",
        "saved_documents_search_placeholder": "搜索标题、文件名或文本内容",
        "no_saved_documents": "暂无已保存文档",
        "no_saved_document_results": "没有匹配的已保存文档",
        "select_saved_documents": "选择用于抽取的已保存文档",
        "selected_saved_documents": "已选择 {count} 个保存文档",
        "saved_document_manager": "管理已保存文档",
        "manage_saved_document": "选择要管理的文档",
        "saved_document_summary": "{segments} 个文本片段 · {file_type} · {file_size}",
        "saved_document_preview": "查看文档文本",
        "saved_document_missing": "文档不存在或已被删除",
        "rename_saved_document": "重命名文档",
        "delete_saved_document": "删除文档",
        "confirm_delete_saved_document": "确认删除这个保存文档",
        "saved_document_rename_success": "已重命名文档",
        "saved_document_rename_failed": "重命名失败，请确认文档仍存在且标题不为空",
        "saved_document_delete_success": "已删除文档",
        "saved_document_delete_failed": "删除失败，文档可能已不存在",
        "save_documents_section": "保存已识别文档",
        "save_documents_caption": "将本次识别出的文本保存到文档库，后续可直接勾选使用。",
        "saved_document_title": "文档标题",
        "save_document": "保存文档",
        "save_all_documents": "保存全部可用文档",
        "saved_document_success": "已保存文档 #{id}",
        "saved_documents_success": "已保存 {count} 个文档",
        "save_document_no_text": "{filename} 暂无可保存文本。",
        "history": "历史记录",
        "history_search": "搜索历史",
        "history_search_placeholder": "搜索标题、需求、文档名或结果",
        "no_search_results": "没有匹配的保存记录",
        "record_missing": "记录不存在或已被删除",
        "record_summary": "{docs} 个文档 · {nodes} 个节点 · {mode}",
        "saved_json": "查看已保存 JSON",
        "rename_record": "重命名",
        "rename_title": "新标题",
        "rename_success": "已重命名",
        "rename_failed": "重命名失败，请确认记录仍存在且标题不为空",
        "delete_record": "删除记录",
        "confirm_delete": "确认删除这条记录",
        "delete_success": "已删除记录",
        "delete_failed": "删除失败，记录可能已不存在",
        "main_caption": "上传文档，输入抽取需求，输出可追溯的结构化节点。",
        "upload_title": "拖拽识别",
        "upload_caption": "把多个文件从桌面或资源管理器拖到下方区域，系统会批量读取并识别格式；单次最多 {max_files} 个文件。",
        "uploader_label": "拖拽一个或多个文件到这里，或点击选择文件",
        "uploader_help": "支持 PDF、DOCX、TXT、PNG、JPG、JPEG、BMP、TIFF、WEBP。",
        "query_label": "想提取的信息",
        "default_query": "提取合同甲乙方、金额、付款节点、违约责任",
        "query_placeholder": "例如：提取合同甲乙方、金额、付款节点、违约责任",
        "template_label": "抽取模板",
        "template_help": "选择内置模板会自动生成固定字段和抽取提示词；选择自定义可手动输入需求。",
        "template_prompt_caption": "已根据模板生成抽取字段和提示词。",
        "template_fields": "模板字段：{fields}",
        "translate_to_zh": "英文关键信息翻译为简体中文",
        "translate_to_zh_help": "开启后，英文文档抽取出的节点名称和结果值会用简体中文表达，原文依据仍保留英文。",
        "start_extract": "开始抽取",
        "not_found_hint": "提示：如果找不到信息，结果会明确返回“未找到”。",
        "initial_info": "请先拖入或选择一个文件开始。",
        "skip_warning": "本次最多处理 {max_files} 个文件，已忽略后续 {skipped} 个文件。",
        "progress_ready": "准备批量识别...",
        "progress_processing": "正在识别 {index}/{total}：{filename}",
        "progress_done": "批量识别完成",
        "batch_success": "已接收 {count} 个文件，合计提取到 {segments} 个文本片段。",
        "documents_ready": "当前已准备 {count} 个文档，合计 {segments} 个文本片段。",
        "col_filename": "文件名",
        "col_source": "来源",
        "col_type": "类型",
        "col_size": "大小",
        "col_segments": "文本片段",
        "col_status": "状态",
        "status_extracted": "已提取",
        "status_no_text": "未提取到文本",
        "source_upload": "新上传",
        "source_saved": "已保存",
        "raw_preview": "原始文本预览",
        "doc_preview_caption": "{index}. {filename}（{file_type}，{file_size}，{segments} 个文本片段）",
        "text_content": "文本内容",
        "doc_no_text": "{filename} 暂未提取到文本。",
        "no_text_info": "暂未提取到文本。PDF 可能是扫描件，请确认 Windows OCR 可用；或安装本机 Tesseract，并在 `.env` 配置 `TESSERACT_CMD` 后重试。",
        "query_required": "请先输入要提取的信息。",
        "no_segments_error": "没有可用于抽取的文本内容。",
        "extracting": "正在抽取信息节点...",
        "result_table": "提取结果表格",
        "review_status_column": "复核状态",
        "normalized_value_column": "规范化值",
        "validation_status_column": "校验状态",
        "validation_message_column": "校验说明",
        "highlighted_evidence": "证据高亮预览",
        "no_highlighted_evidence": "暂无可高亮的证据。",
        "no_nodes": "没有生成节点。请调整抽取需求或检查原文内容。",
        "json_result": "JSON 结果",
        "export_json": "导出 JSON",
        "export_excel": "导出 Excel",
        "save_section": "保存记录",
        "save_title": "记录标题",
        "save_button": "保存本次结果",
        "saved_success": "已保存记录 #{id}",
        "login_title": "登录",
        "username": "用户名",
        "password": "密码",
        "login_button": "登录",
        "logout_button": "退出登录",
        "login_failed": "登录失败",
        "admin_password_missing": "未配置 ADMIN_PASSWORD，无法初始化管理员账号。请在 `.env` 中配置后重启应用。",
        "current_user": "当前用户",
        "permission_denied": "当前角色无权执行此操作。",
        "user_management": "用户管理",
        "new_user": "新增用户",
        "display_name": "显示名称",
        "role": "角色",
        "create_user": "创建用户",
        "reset_password": "重置密码",
        "disable_user": "停用用户",
        "enable_user": "启用用户",
        "update_role": "修改角色",
        "user_action_success": "用户操作已完成",
        "audit_logs": "审计日志",
        "audit_scope_current_user": "仅显示当前用户：{username}",
        "audit_action_filter": "操作类型",
        "audit_status_filter": "状态",
        "export_audit_csv": "导出审计 CSV",
        "export_audit_excel": "导出审计 Excel",
        "upload_rejected": "{filename}：{reason}",
        "batch_section": "批量处理",
        "batch_caption": "批量上传多个文档，按当前抽取模板生成公司内部文档信息台账。",
        "batch_start": "开始批量抽取",
        "batch_result": "批量结果汇总",
        "batch_ledger": "台账汇总",
        "batch_detail": "明细结果",
        "batch_export": "导出批量台账 Excel",
        "batch_no_template": "请先选择一个内置模板再开始批量抽取。",
        "batch_no_files": "请先上传需要批量处理的文档。",
        "batch_saved": "批量任务已保存 #{id}",
        "retry_failed": "重试失败文档",
        "retry_success": "重试完成",
        "library_section": "批量处理记录",
        "library_caption": "查看批量处理保存的结果，可搜索、筛选、查看详情、重试失败项或删除记录。",
        "library_search": "搜索文件名",
        "library_template_filter": "模板筛选",
        "library_review_filter": "复核状态筛选",
        "library_validation_filter": "校验状态筛选",
        "all_options": "全部",
        "library_empty": "暂无匹配的批量文档记录。",
        "library_detail": "查看抽取详情",
        "library_delete": "删除记录",
        "library_retry": "重新运行抽取",
        "library_deleted": "已删除记录",
        "library_retry_missing_source": "该记录没有保存可重试的原文文本。",
        "library_retry_done": "已重新运行抽取",
        "pilot_dashboard": "试点评测",
        "pilot_caption": "用真实试点数据观察处理量、质量、复核状态和用户反馈，辅助判断是否进入产品化。",
        "pilot_overall": "总体指标",
        "pilot_quality": "质量指标",
        "pilot_by_template": "按模板统计",
        "pilot_feedback_detail": "用户反馈明细",
        "pilot_report_export": "导出试点报告 Excel",
        "pilot_feedback": "试点反馈",
        "pilot_usefulness": "是否有用",
        "pilot_saved_minutes": "节省时间估计（分钟）",
        "pilot_issue_type": "主要问题类型",
        "pilot_comment": "备注说明",
        "pilot_submit": "提交反馈",
        "pilot_saved": "反馈已保存",
        "default_save_empty": "未命名抽取记录",
        "default_save_multi": "{filename} 等 {count} 个文档",
        "warning_prefix": "{filename}：{warning}",
    },
    "en": {
        "page_title": "Document Node Extraction Assistant",
        "language": "Language / 语言",
        "runtime_config": "Runtime Config",
        "env_caption": "Environment variables can be configured in `.env`.",
        "reload_config": "Reload Config",
        "config_file": "Config file",
        "llm_model": "LLM model",
        "llm_timeout": "LLM timeout",
        "ocr_engine": "OCR engine",
        "ocr_lang": "OCR language",
        "tesseract_configured": "Tesseract path: configured",
        "api_key_configured": "OPENAI_API_KEY configured",
        "key_length": "Key length",
        "api_key_missing": "OPENAI_API_KEY is missing. Rule-based fallback extraction will be used.",
        "saved_records": "Saved Records",
        "no_saved_records": "No saved records yet",
        "saved_documents": "Document Library",
        "saved_documents_caption": "Upload documents into the library, or choose previously recognized text for extraction.",
        "saved_documents_upload": "Upload documents to library",
        "saved_documents_upload_help": "Uploaded documents are recognized and saved for direct reuse later.",
        "save_uploaded_documents_to_library": "Save uploaded documents to library",
        "saved_documents_upload_empty": "Choose documents to save into the library first.",
        "saved_documents_search": "Search saved documents",
        "saved_documents_search_placeholder": "Search titles, file names, or text",
        "no_saved_documents": "No saved documents yet",
        "no_saved_document_results": "No saved documents match this search.",
        "select_saved_documents": "Choose saved documents for extraction",
        "selected_saved_documents": "{count} saved documents selected",
        "saved_document_manager": "Manage Saved Documents",
        "manage_saved_document": "Document to manage",
        "saved_document_summary": "{segments} text segments · {file_type} · {file_size}",
        "saved_document_preview": "View document text",
        "saved_document_missing": "This document no longer exists",
        "rename_saved_document": "Rename Document",
        "delete_saved_document": "Delete Document",
        "confirm_delete_saved_document": "Confirm deletion for this saved document",
        "saved_document_rename_success": "Document renamed",
        "saved_document_rename_failed": "Rename failed. Check that the document exists and the title is not empty.",
        "saved_document_delete_success": "Document deleted",
        "saved_document_delete_failed": "Delete failed. The document may no longer exist.",
        "save_documents_section": "Save Recognized Documents",
        "save_documents_caption": "Save recognized text into the document library so it can be selected directly later.",
        "saved_document_title": "Document title",
        "save_document": "Save Document",
        "save_all_documents": "Save All Available Documents",
        "saved_document_success": "Saved document #{id}",
        "saved_documents_success": "Saved {count} documents",
        "save_document_no_text": "No text is available to save for {filename}.",
        "history": "History",
        "history_search": "Search history",
        "history_search_placeholder": "Search titles, requests, documents, or results",
        "no_search_results": "No saved records match this search.",
        "record_missing": "This record no longer exists",
        "record_summary": "{docs} documents · {nodes} nodes · {mode}",
        "saved_json": "View saved JSON",
        "rename_record": "Rename",
        "rename_title": "New title",
        "rename_success": "Record renamed",
        "rename_failed": "Rename failed. Check that the record exists and the title is not empty.",
        "delete_record": "Delete Record",
        "confirm_delete": "Confirm deletion for this record",
        "delete_success": "Record deleted",
        "delete_failed": "Delete failed. The record may no longer exist.",
        "main_caption": "Upload documents, enter an extraction request, and get traceable structured nodes.",
        "upload_title": "Drag-And-Drop Recognition",
        "upload_caption": "Drag multiple files from your desktop or file explorer into the area below. Up to {max_files} files per batch.",
        "uploader_label": "Drag one or more files here, or click to choose files",
        "uploader_help": "Supports PDF, DOCX, TXT, PNG, JPG, JPEG, BMP, TIFF, and WEBP.",
        "query_label": "Information to extract",
        "default_query": "Extract parties, amount, payment milestones, and breach liability",
        "query_placeholder": "Example: Extract parties, amount, payment milestones, and breach liability",
        "template_label": "Extraction Template",
        "template_help": "Built-in templates generate fixed fields and prompts. Choose Custom to write your own request.",
        "template_prompt_caption": "Fields and prompt were generated from the selected template.",
        "template_fields": "Template fields: {fields}",
        "translate_to_zh": "Translate extracted key information to Simplified Chinese",
        "translate_to_zh_help": "When enabled, node names and values are written in Simplified Chinese while evidence keeps the source wording.",
        "start_extract": "Start Extraction",
        "not_found_hint": "Tip: If information cannot be found, the result will explicitly say “Not found.”",
        "initial_info": "Drag or choose files to begin.",
        "skip_warning": "This batch can process up to {max_files} files. The remaining {skipped} files were skipped.",
        "progress_ready": "Preparing batch recognition...",
        "progress_processing": "Recognizing {index}/{total}: {filename}",
        "progress_done": "Batch recognition complete",
        "batch_success": "Received {count} files and extracted {segments} text segments in total.",
        "documents_ready": "{count} documents are ready with {segments} text segments in total.",
        "col_filename": "File name",
        "col_source": "Source",
        "col_type": "Type",
        "col_size": "Size",
        "col_segments": "Text segments",
        "col_status": "Status",
        "status_extracted": "Extracted",
        "status_no_text": "No text extracted",
        "source_upload": "Uploaded",
        "source_saved": "Saved",
        "raw_preview": "Source Text Preview",
        "doc_preview_caption": "{index}. {filename} ({file_type}, {file_size}, {segments} text segments)",
        "text_content": "Text content",
        "doc_no_text": "No text was extracted from {filename}.",
        "no_text_info": "No text was extracted. The PDF may be scanned. Check Windows OCR, or install Tesseract and configure `TESSERACT_CMD` in `.env`.",
        "query_required": "Enter the information you want to extract first.",
        "no_segments_error": "No text is available for extraction.",
        "extracting": "Extracting information nodes...",
        "result_table": "Extraction Result Table",
        "review_status_column": "Review status",
        "normalized_value_column": "Normalized value",
        "validation_status_column": "Validation status",
        "validation_message_column": "Validation message",
        "highlighted_evidence": "Evidence Highlight Preview",
        "no_highlighted_evidence": "No evidence is available to highlight.",
        "no_nodes": "No nodes were generated. Adjust the extraction request or check the source text.",
        "json_result": "JSON Result",
        "export_json": "Export JSON",
        "export_excel": "Export Excel",
        "save_section": "Save Record",
        "save_title": "Record title",
        "save_button": "Save This Result",
        "saved_success": "Saved record #{id}",
        "login_title": "Login",
        "username": "Username",
        "password": "Password",
        "login_button": "Login",
        "logout_button": "Log out",
        "login_failed": "Login failed",
        "admin_password_missing": "ADMIN_PASSWORD is not configured. Set it in `.env` and restart the app.",
        "current_user": "Current user",
        "permission_denied": "Your role cannot perform this action.",
        "user_management": "User Management",
        "new_user": "New user",
        "display_name": "Display name",
        "role": "Role",
        "create_user": "Create user",
        "reset_password": "Reset password",
        "disable_user": "Disable user",
        "enable_user": "Enable user",
        "update_role": "Update role",
        "user_action_success": "User action complete",
        "audit_logs": "Audit Logs",
        "audit_scope_current_user": "Showing current user only: {username}",
        "audit_action_filter": "Action",
        "audit_status_filter": "Status",
        "export_audit_csv": "Export audit CSV",
        "export_audit_excel": "Export audit Excel",
        "upload_rejected": "{filename}: {reason}",
        "batch_section": "Batch Processing",
        "batch_caption": "Upload multiple documents and generate a reviewable internal document ledger with the selected template.",
        "batch_start": "Start Batch Extraction",
        "batch_result": "Batch Result Summary",
        "batch_ledger": "Ledger Summary",
        "batch_detail": "Detail Results",
        "batch_export": "Export Batch Ledger Excel",
        "batch_no_template": "Choose a built-in template before batch extraction.",
        "batch_no_files": "Upload documents before batch extraction.",
        "batch_saved": "Saved batch job #{id}",
        "retry_failed": "Retry Failed Documents",
        "retry_success": "Retry complete",
        "library_section": "Batch Processing Records",
        "library_caption": "Review saved batch results. Search, filter, inspect details, retry failures, or delete records.",
        "library_search": "Search file name",
        "library_template_filter": "Template filter",
        "library_review_filter": "Review status filter",
        "library_validation_filter": "Validation status filter",
        "all_options": "All",
        "library_empty": "No matching batch document records.",
        "library_detail": "View extraction detail",
        "library_delete": "Delete record",
        "library_retry": "Rerun extraction",
        "library_deleted": "Record deleted",
        "library_retry_missing_source": "This record has no saved source text for rerun.",
        "library_retry_done": "Extraction rerun complete",
        "pilot_dashboard": "Pilot Metrics",
        "pilot_caption": "Review pilot usage, quality, review status, and feedback before productization.",
        "pilot_overall": "Overall Metrics",
        "pilot_quality": "Quality Metrics",
        "pilot_by_template": "By Template",
        "pilot_feedback_detail": "Feedback Detail",
        "pilot_report_export": "Export Pilot Report Excel",
        "pilot_feedback": "Pilot Feedback",
        "pilot_usefulness": "Usefulness",
        "pilot_saved_minutes": "Estimated time saved (minutes)",
        "pilot_issue_type": "Main issue type",
        "pilot_comment": "Comment",
        "pilot_submit": "Submit Feedback",
        "pilot_saved": "Feedback saved",
        "default_save_empty": "Untitled extraction record",
        "default_save_multi": "{filename} and {extra} more",
        "warning_prefix": "{filename}: {warning}",
    },
}


@dataclass(frozen=True)
class DocumentPreview:
    filename: str
    file_type: str
    file_size: str
    segments: list[TextSegment]
    source: str = "upload"
    saved_document_id: int | None = None
    warnings: list[str] = field(default_factory=list)


st.set_page_config(
    page_title="智能文档节点抽取助手 / Document Node Assistant",
    layout="wide",
)


def tr(lang: str, key: str, **kwargs: object) -> str:
    return TEXT[lang][key].format(**kwargs)


def select_language() -> str:
    label = st.sidebar.selectbox(
        "语言 / Language",
        options=list(LANGUAGE_OPTIONS.keys()),
        key="ui_language",
    )
    return LANGUAGE_OPTIONS[label]


def current_user() -> dict[str, Any] | None:
    return st.session_state.get("user")


def user_to_session_dict(user: Any) -> dict[str, Any]:
    return {
        "id": user.id,
        "username": user.username,
        "role": user.role,
        "display_name": user.display_name,
    }


def get_session_token_from_url() -> str:
    value = st.query_params.get("session", "")
    if isinstance(value, list):
        return str(value[0]) if value else ""
    return str(value or "")


def remember_session_token(token: str) -> None:
    st.session_state["auth_session_token"] = token
    st.query_params["session"] = token


def clear_session_token() -> str:
    token = str(st.session_state.pop("auth_session_token", "") or get_session_token_from_url())
    if "session" in st.query_params:
        del st.query_params["session"]
    return token


def restore_user_from_session_token() -> bool:
    if current_user():
        return True
    token = str(st.session_state.get("auth_session_token", "") or get_session_token_from_url())
    if not token:
        return False
    user = get_user_by_session_token(token)
    if user is None:
        clear_session_token()
        return False
    st.session_state["user"] = user_to_session_dict(user)
    st.session_state["auth_session_token"] = token
    return True


def current_role() -> str:
    user = current_user()
    return str(user.get("role", "")) if user else ""


def can(permission: str) -> bool:
    return has_permission(current_role(), permission)


def audit(action: str, **kwargs: Any) -> None:
    user = current_user() or {"username": "anonymous", "role": ""}
    log_audit(
        username=str(user.get("username", "anonymous")),
        role=str(user.get("role", "")),
        action=action,
        **kwargs,
    )


def render_login_gate(lang: str, config: Any) -> bool:
    admin_status = ensure_admin_user(config.admin_username, config.admin_password)
    if admin_status == "missing_admin_password":
        st.error(tr(lang, "admin_password_missing"))
        return False
    restore_user_from_session_token()
    if current_user():
        user = current_user()
        assert user is not None
        st.sidebar.success(f"{tr(lang, 'current_user')}：{user['display_name']} ({user['role']})")
        if st.sidebar.button(tr(lang, "logout_button"), width="stretch"):
            audit("logout", status="success")
            token = clear_session_token()
            revoke_auth_session(token)
            st.session_state.pop("user", None)
            st.rerun()
        return True

    st.title(tr(lang, "login_title"))
    username = st.text_input(tr(lang, "username"))
    password = st.text_input(tr(lang, "password"), type="password")
    if st.button(tr(lang, "login_button"), type="primary"):
        result = authenticate(username, password)
        if result.ok and result.user is not None:
            st.session_state["user"] = user_to_session_dict(result.user)
            remember_session_token(create_auth_session(result.user.id))
            log_audit(
                username=result.user.username,
                role=result.user.role,
                action="login_success",
                target_type="user",
                target_name=result.user.username,
                status="success",
            )
            st.rerun()
        else:
            log_audit(
                username=username,
                role="",
                action="login_failed",
                target_type="user",
                target_name=username,
                status="failed",
                message=result.message,
            )
            st.error(f"{tr(lang, 'login_failed')}：{result.message}")
    return False


def render_status(lang: str) -> None:
    config = load_config()
    st.sidebar.header(tr(lang, "runtime_config"))
    st.sidebar.caption(tr(lang, "env_caption"))
    if st.sidebar.button(tr(lang, "reload_config"), width="stretch"):
        st.rerun()
    st.sidebar.write(f"{tr(lang, 'config_file')}：`{config.env_file}`")
    st.sidebar.write(f"{tr(lang, 'llm_model')}：`{config.openai_model}`")
    st.sidebar.write(f"{tr(lang, 'llm_timeout')}：`{config.llm_timeout_seconds:g}s`")
    st.sidebar.write(f"{tr(lang, 'ocr_engine')}：`{config.ocr_engine}`")
    st.sidebar.write(f"{tr(lang, 'ocr_lang')}：`{config.ocr_lang}`")
    if config.tesseract_cmd:
        st.sidebar.write(tr(lang, "tesseract_configured"))

    if config.openai_api_key:
        st.sidebar.success(tr(lang, "api_key_configured"))
        st.sidebar.caption(f"{tr(lang, 'key_length')}：{len(config.openai_api_key)}")
    else:
        st.sidebar.warning(tr(lang, "api_key_missing"))


def render_saved_history(lang: str) -> None:
    st.sidebar.divider()
    st.sidebar.header(tr(lang, "saved_records"))
    history_search = st.sidebar.text_input(
        tr(lang, "history_search"),
        placeholder=tr(lang, "history_search_placeholder"),
        key="history_search",
    )
    saved_items = list_saved_extractions(limit=20, search=history_search)
    if not saved_items:
        empty_key = "no_search_results" if history_search.strip() else "no_saved_records"
        st.sidebar.caption(tr(lang, empty_key))
        return

    labels: list[str] = []
    options: dict[str, int] = {}
    for item in saved_items:
        label = f"#{item.id} · {item.created_at} · {item.title}"
        labels.append(label)
        options[label] = item.id

    selected_label = st.sidebar.selectbox(tr(lang, "history"), options=labels)
    selected_id = options[selected_label]
    selected = get_saved_extraction(selected_id)
    if selected is None:
        st.sidebar.warning(tr(lang, "record_missing"))
        return

    st.sidebar.caption(
        tr(
            lang,
            "record_summary",
            docs=selected.document_count,
            nodes=selected.node_count,
            mode=selected.mode,
        )
    )
    with st.sidebar.expander(tr(lang, "rename_record")):
        new_title = st.text_input(
            tr(lang, "rename_title"),
            value=selected.title,
            key=f"rename_title_{selected.id}",
        )
        if st.button(tr(lang, "rename_record"), width="stretch", key=f"rename_record_{selected.id}"):
            if rename_saved_extraction(selected.id, new_title):
                st.success(tr(lang, "rename_success"))
                st.rerun()
            else:
                st.error(tr(lang, "rename_failed"))

    with st.sidebar.expander(tr(lang, "saved_json")):
        st.json(selected.result)

    with st.sidebar.expander(tr(lang, "delete_record")):
        delete_confirmed = st.checkbox(
            tr(lang, "confirm_delete"),
            key=f"delete_confirm_{selected.id}",
        )
        if st.button(
            tr(lang, "delete_record"),
            width="stretch",
            disabled=not delete_confirmed or not can("delete"),
            key=f"delete_record_{selected.id}",
        ):
            if delete_saved_extraction(selected.id):
                audit("delete_record", target_type="saved_extraction", target_id=selected.id, target_name=selected.title, status="success")
                st.success(tr(lang, "delete_success"))
                st.rerun()
            else:
                st.error(tr(lang, "delete_failed"))


def preview_text_with_locations(segments: list[TextSegment]) -> str:
    lines: list[str] = []
    for segment in segments:
        text = segment.text.strip()
        if not text:
            continue
        lines.append(f"[{segment.location}]\n{text}")
    return "\n\n".join(lines)


def highlighted_evidence_html(records: list[dict[str, str]], segments: list[TextSegment]) -> str:
    blocks: list[str] = []
    for record in records:
        evidence = str(record.get("evidence", "")).strip()
        if not evidence or evidence in {"未找到", "Not found"}:
            continue
        match = find_evidence(evidence, segments)
        if not match.found:
            continue
        snippet = str(record.get("evidence_context") or match.context_text or match.matched_text or evidence)
        escaped_snippet = html_escape(snippet)
        escaped_evidence = html_escape(evidence)
        if evidence and evidence in snippet:
            highlighted = html_escape(snippet).replace(
                escaped_evidence,
                f"<mark>{escaped_evidence}</mark>",
                1,
            )
        else:
            highlighted = f"<mark>{escaped_snippet}</mark>"
        blocks.append(
            "<div class='evidence-hit'>"
            f"<strong>{html_escape(str(record.get('name', '')))}</strong>"
            f"<span>{html_escape(match.location)}</span>"
            f"<p>{highlighted}</p>"
            "</div>"
        )
    if not blocks:
        return ""
    return (
        "<style>"
        ".evidence-hit{border-left:4px solid #0f766e;padding:8px 12px;margin:8px 0;background:#f0fdfa;border-radius:6px;}"
        ".evidence-hit span{display:block;color:#475569;font-size:12px;margin-top:2px;}"
        ".evidence-hit p{margin:6px 0 0 0;line-height:1.6;}"
        ".evidence-hit mark{background:#fde68a;padding:1px 3px;border-radius:3px;}"
        "</style>"
        + "".join(blocks)
    )


def html_escape(value: str) -> str:
    return (
        str(value)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def segments_for_storage(segments: list[TextSegment]) -> list[dict[str, str]]:
    return [
        {"text": segment.text, "location": segment.location}
        for segment in segments
        if segment.text.strip()
    ]


def saved_document_to_preview(saved_document: SavedDocument) -> DocumentPreview:
    return DocumentPreview(
        filename=saved_document.filename,
        file_type=saved_document.file_type,
        file_size=saved_document.file_size,
        segments=[
            TextSegment(
                text=str(segment.get("text", "")),
                location=str(segment.get("location", "")),
            )
            for segment in saved_document.segments
            if str(segment.get("text", "")).strip()
        ],
        source="saved",
        saved_document_id=saved_document.id,
        warnings=saved_document.warnings,
    )


def saved_document_label(saved_document: SavedDocument) -> str:
    title = saved_document.title.strip()
    filename = saved_document.filename.strip()
    if title and filename and title != filename:
        name = f"{title} · {filename}"
    else:
        name = title or filename
    return f"#{saved_document.id} · {saved_document.created_at} · {name}"


def documents_for_storage(document_previews: list[DocumentPreview]) -> list[dict[str, object]]:
    return [
        {
            "filename": document.filename,
            "file_type": document.file_type,
            "file_size": document.file_size,
            "segment_count": len(document.segments),
            "source": document.source,
            "saved_document_id": document.saved_document_id,
            "text_preview": preview_text_with_locations(document.segments),
        }
        for document in document_previews
    ]


def display_filename_from_location(location: str, fallback: str = "") -> str:
    if " / " in location:
        return location.split(" / ", 1)[0]
    return fallback


def excel_rows_from_records(
    records: list[dict[str, str]],
    documents: list[dict[str, object]],
    template_name: str,
) -> list[dict[str, object]]:
    fallback_filename = str(documents[0].get("filename", "")) if len(documents) == 1 else ""
    rows: list[dict[str, object]] = []
    for record in records:
        location = str(record.get("location", ""))
        rows.append(
            {
                "文件名": display_filename_from_location(location, fallback=fallback_filename),
                "模板名称": template_name,
                "字段名": record.get("name", ""),
                "抽取值": record.get("value", ""),
                "原文依据": record.get("evidence", ""),
                "位置": location,
                "置信度": record.get("confidence", ""),
                "复核状态": record.get("review_status", REVIEW_STATUS_OPTIONS[0]),
                "normalized_value": record.get("normalized_value", ""),
                "validation_status": record.get("validation_status", ""),
                "validation_message": record.get("validation_message", ""),
                "evidence_status": record.get("evidence_status", ""),
                "evidence_context": record.get("evidence_context", ""),
            }
        )
    return rows


def default_save_title(document_previews: list[DocumentPreview], lang: str) -> str:
    if not document_previews:
        return tr(lang, "default_save_empty")
    first_name = document_previews[0].filename
    if len(document_previews) == 1:
        return first_name
    if lang == "en":
        return tr(lang, "default_save_multi", filename=first_name, extra=len(document_previews) - 1)
    return tr(lang, "default_save_multi", filename=first_name, count=len(document_previews))


def with_filename_locations(filename: str, segments: list[TextSegment]) -> list[TextSegment]:
    return [
        TextSegment(text=segment.text, location=f"{filename} / {segment.location}")
        for segment in segments
    ]


def format_file_size(size_bytes: int | None) -> str:
    if not size_bytes:
        return "0 B"

    size = float(size_bytes)
    for unit in ("B", "KB", "MB"):
        if size < 1024:
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


def format_elapsed(started_at: str, updated_at: str) -> str:
    try:
        started = datetime.fromisoformat(str(started_at))
        updated = datetime.fromisoformat(str(updated_at))
    except ValueError:
        return ""
    seconds = max(0.0, (updated - started).total_seconds())
    return f"{round(seconds, 2)} 秒"


def batch_validation_issue_summary(records: list[dict[str, Any]], limit: int = 3) -> str:
    counts: dict[str, int] = {}
    for record in records:
        status = str(record.get("validation_status", ""))
        if status == "通过":
            continue
        name = str(record.get("name") or "未命名字段")
        message = str(record.get("validation_message") or status or "需复核").strip()
        key = f"{name}：{message}" if message else name
        counts[key] = counts.get(key, 0) + 1
    top_items = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:limit]
    return "；".join(f"{key} ×{count}" if count > 1 else key for key, count in top_items)


def current_signature(
    query: str,
    document_previews: list[DocumentPreview],
    lang: str,
    translate_to_simplified_chinese: bool,
) -> tuple[object, ...]:
    documents = tuple(
        (
            document.source,
            document.saved_document_id,
            document.filename,
            document.file_type,
            document.file_size,
            len(document.segments),
            hashlib.sha1(preview_text_with_locations(document.segments).encode("utf-8")).hexdigest()[:12],
        )
        for document in document_previews
    )
    return (lang, translate_to_simplified_chinese, query, documents)


def signature_id(signature: tuple[object, ...]) -> str:
    return hashlib.sha1(repr(signature).encode("utf-8")).hexdigest()[:12]


def render_upload_styles() -> None:
    st.markdown(
        """
        <style>
        [data-testid="stFileUploader"] {
            max-width: 760px;
        }
        [data-testid="stFileUploaderDropzone"] {
            min-height: 172px;
            border: 2px dashed #2563eb;
            border-radius: 8px;
            background: #f8fafc;
            transition: border-color 160ms ease, background 160ms ease;
        }
        [data-testid="stFileUploaderDropzone"]:hover {
            border-color: #0f766e;
            background: #f0fdfa;
        }
        [data-testid="stFileUploaderDropzone"] button {
            border-radius: 6px;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


@st.cache_data(show_spinner=False, max_entries=128)
def cached_extract_document(
    filename: str,
    content: bytes,
    ocr_engine: str,
    ocr_lang: str,
    tesseract_cmd: str,
):
    return extract_document(
        filename=filename,
        content=content,
        ocr_engine=ocr_engine,
        ocr_lang=ocr_lang,
        tesseract_cmd=tesseract_cmd,
    )


def render_saved_documents_picker(lang: str) -> list[DocumentPreview]:
    user = current_user() or {}
    owner_username = str(user.get("username", ""))
    st.subheader(tr(lang, "saved_documents"))
    st.caption(tr(lang, "saved_documents_caption"))
    config = load_config()
    library_uploads = st.file_uploader(
        tr(lang, "saved_documents_upload"),
        type=sorted(SUPPORTED_EXTENSIONS),
        help=tr(lang, "saved_documents_upload_help"),
        accept_multiple_files=True,
        key=f"saved_documents_upload_{lang}",
        disabled=not can("upload"),
    )
    if st.button(
        tr(lang, "save_uploaded_documents_to_library"),
        width="stretch",
        key=f"save_uploaded_documents_to_library_{lang}",
        disabled=not can("upload"),
    ):
        if not library_uploads:
            st.warning(tr(lang, "saved_documents_upload_empty"))
        else:
            saved_count = 0
            progress = st.progress(0, text=tr(lang, "progress_ready"))
            max_library_uploads = min(MAX_UPLOAD_FILES, config.max_batch_files)
            skipped_count = max(0, len(library_uploads) - max_library_uploads)
            if skipped_count:
                st.warning(tr(lang, "skip_warning", max_files=max_library_uploads, skipped=skipped_count))
            for index, uploaded_file in enumerate(library_uploads[:max_library_uploads], start=1):
                payload = uploaded_file.getvalue()
                upload_validation = validate_upload_file(
                    uploaded_file.name,
                    len(payload),
                    max_file_size_mb=config.max_file_size_mb,
                    allowed_extensions=config.allowed_extensions,
                )
                if not upload_validation.allowed:
                    st.error(tr(lang, "upload_rejected", filename=uploaded_file.name, reason=upload_validation.message))
                    audit(
                        "save_document_library",
                        target_type="saved_document",
                        target_name=uploaded_file.name,
                        status="failed",
                        message=upload_validation.message,
                    )
                    continue
                progress.progress(
                    (index - 1) / min(len(library_uploads), max_library_uploads),
                    text=tr(
                        lang,
                        "progress_processing",
                        index=index,
                        total=min(len(library_uploads), max_library_uploads),
                        filename=uploaded_file.name,
                    ),
                )
                try:
                    extracted = cached_extract_document(
                        filename=uploaded_file.name,
                        content=payload,
                        ocr_engine=config.ocr_engine,
                        ocr_lang=config.ocr_lang,
                        tesseract_cmd=config.tesseract_cmd,
                    )
                    if not extracted.segments:
                        st.warning(tr(lang, "save_document_no_text", filename=uploaded_file.name))
                        continue
                    saved_id = save_recognized_document(
                        title=uploaded_file.name,
                        filename=uploaded_file.name,
                        file_type=extracted.file_type.upper(),
                        file_size=format_file_size(getattr(uploaded_file, "size", len(payload))),
                        segments=segments_for_storage(extracted.segments),
                        warnings=extracted.warnings,
                        owner_username=owner_username,
                    )
                    saved_count += 1
                    audit(
                        "save_document_library",
                        target_type="saved_document",
                        target_id=saved_id,
                        target_name=uploaded_file.name,
                        status="success",
                        metadata={"size": len(payload)},
                    )
                except Exception as exc:
                    clean_error = sanitize_error_message(str(exc), [config.openai_api_key])
                    st.error(tr(lang, "upload_rejected", filename=uploaded_file.name, reason=clean_error))
                    audit(
                        "save_document_library",
                        target_type="saved_document",
                        target_name=uploaded_file.name,
                        status="failed",
                        message=clean_error,
                    )
            progress.progress(1.0, text=tr(lang, "progress_done"))
            if saved_count:
                st.success(tr(lang, "saved_documents_success", count=saved_count))
                st.rerun()

    document_search = st.text_input(
        tr(lang, "saved_documents_search"),
        placeholder=tr(lang, "saved_documents_search_placeholder"),
        key=f"saved_documents_search_{lang}",
    )
    saved_documents = list_saved_documents(limit=50, search=document_search, owner_username=owner_username)
    if not saved_documents:
        empty_key = "no_saved_document_results" if document_search.strip() else "no_saved_documents"
        st.caption(tr(lang, empty_key))
        return []

    labels: list[str] = []
    options: dict[str, int] = {}
    for document in saved_documents:
        label = saved_document_label(document)
        labels.append(label)
        options[label] = document.id

    selected_key = f"selected_saved_documents_{lang}"
    selected_state = st.session_state.get(selected_key, [])
    if isinstance(selected_state, list):
        st.session_state[selected_key] = [label for label in selected_state if label in options]

    selected_labels = st.multiselect(
        tr(lang, "select_saved_documents"),
        options=labels,
        key=selected_key,
    )
    selected_documents: list[DocumentPreview] = []
    for selected_label in selected_labels:
        saved_document = get_saved_document(options[selected_label], owner_username=owner_username)
        if saved_document is None:
            st.warning(tr(lang, "saved_document_missing"))
            continue
        selected_documents.append(saved_document_to_preview(saved_document))

    if selected_documents:
        st.caption(tr(lang, "selected_saved_documents", count=len(selected_documents)))

    with st.expander(tr(lang, "saved_document_manager")):
        manager_key = f"saved_document_manager_{lang}"
        if st.session_state.get(manager_key) not in options:
            st.session_state[manager_key] = labels[0]
        manager_label = st.selectbox(
            tr(lang, "manage_saved_document"),
            options=labels,
            key=manager_key,
        )
        managed_document = get_saved_document(options[manager_label], owner_username=owner_username)
        if managed_document is None:
            st.warning(tr(lang, "saved_document_missing"))
        else:
            st.caption(
                tr(
                    lang,
                    "saved_document_summary",
                    segments=managed_document.segment_count,
                    file_type=managed_document.file_type,
                    file_size=managed_document.file_size,
                )
            )
            preview = preview_text_with_locations(saved_document_to_preview(managed_document).segments)
            if preview:
                st.text_area(
                    tr(lang, "saved_document_preview"),
                    value=preview,
                    height=220,
                    key=f"saved_document_preview_{managed_document.id}_{lang}",
                )
            else:
                st.info(tr(lang, "doc_no_text", filename=managed_document.filename))

            rename_title = st.text_input(
                tr(lang, "rename_title"),
                value=managed_document.title,
                key=f"rename_saved_document_title_{managed_document.id}_{lang}",
            )
            col_rename, col_delete = st.columns(2)
            with col_rename:
                if st.button(
                    tr(lang, "rename_saved_document"),
                    width="stretch",
                    key=f"rename_saved_document_{managed_document.id}_{lang}",
                ):
                    if rename_saved_document(managed_document.id, rename_title, owner_username=owner_username):
                        st.success(tr(lang, "saved_document_rename_success"))
                        st.rerun()
                    else:
                        st.error(tr(lang, "saved_document_rename_failed"))
            with col_delete:
                delete_confirmed = st.checkbox(
                    tr(lang, "confirm_delete_saved_document"),
                    key=f"delete_saved_document_confirm_{managed_document.id}_{lang}",
                )
                if st.button(
                    tr(lang, "delete_saved_document"),
                    width="stretch",
                    disabled=not delete_confirmed or not can("delete"),
                    key=f"delete_saved_document_{managed_document.id}_{lang}",
                ):
                    if delete_saved_document(managed_document.id, owner_username=owner_username):
                        audit("delete_record", target_type="saved_document", target_id=managed_document.id, target_name=managed_document.filename, status="success")
                        st.success(tr(lang, "saved_document_delete_success"))
                        st.rerun()
                    else:
                        st.error(tr(lang, "saved_document_delete_failed"))

    return selected_documents


def render_document_library_saver(lang: str, document_previews: list[DocumentPreview]) -> None:
    user = current_user() or {}
    owner_username = str(user.get("username", ""))
    upload_documents = [document for document in document_previews if document.source == "upload"]
    if not upload_documents or not can("upload"):
        return

    st.subheader(tr(lang, "save_documents_section"))
    st.caption(tr(lang, "save_documents_caption"))
    saved_count = 0
    for index, document in enumerate(upload_documents, start=1):
        document_signature = signature_id(
            (
                document.filename,
                document.file_type,
                document.file_size,
                len(document.segments),
                index,
            )
        )
        col_title, col_button = st.columns([3, 1])
        with col_title:
            title = st.text_input(
                tr(lang, "saved_document_title"),
                value=document.filename,
                key=f"saved_document_title_{document_signature}_{lang}",
            )
        with col_button:
            if st.button(
                tr(lang, "save_document"),
                width="stretch",
                key=f"save_document_{document_signature}_{lang}",
            ):
                if not document.segments:
                    st.warning(tr(lang, "save_document_no_text", filename=document.filename))
                else:
                    saved_id = save_recognized_document(
                        title=title.strip() or document.filename,
                        filename=document.filename,
                        file_type=document.file_type,
                        file_size=document.file_size,
                        segments=segments_for_storage(document.segments),
                        warnings=document.warnings,
                        owner_username=owner_username,
                    )
                    audit("save_result", target_type="saved_document", target_id=saved_id, target_name=document.filename, status="success")
                    st.success(tr(lang, "saved_document_success", id=saved_id))

    if len(upload_documents) > 1:
        if st.button(tr(lang, "save_all_documents"), width="stretch", key=f"save_all_documents_{lang}"):
            for document in upload_documents:
                if not document.segments:
                    continue
                save_recognized_document(
                    title=document.filename,
                    filename=document.filename,
                    file_type=document.file_type,
                    file_size=document.file_size,
                    segments=segments_for_storage(document.segments),
                    warnings=document.warnings,
                    owner_username=owner_username,
                )
                saved_count += 1
            audit("save_result", target_type="saved_document", status="success", metadata={"count": saved_count})
            st.success(tr(lang, "saved_documents_success", count=saved_count))


def run_extraction_for_document(
    *,
    config: Any,
    template_id: str,
    template_name: str,
    template_version: str,
    query: str,
    filename: str,
    file_type: str,
    file_size: str,
    segments: list[TextSegment],
    output_language: str,
    translate_to_simplified_chinese: bool,
) -> BatchDocumentResult:
    all_segments = with_filename_locations(filename, segments)
    extractor = NodeExtractor(config)
    result = extractor.extract(
        query=query,
        segments=all_segments,
        output_language=output_language,
        translate_to_simplified_chinese=translate_to_simplified_chinese,
    )
    records = apply_template_fields(template_id, [node.to_dict() for node in result.nodes])
    records = validate_records(template_id, records, all_segments)
    processing_status = derive_processing_status("已完成", records)
    return BatchDocumentResult(
        filename=filename,
        template_id=template_id,
        template_name=template_name,
        template_version=template_version or "v1",
        processing_status=processing_status,
        records=records,
        file_type=file_type,
        mode=result.mode,
    )


def batch_result_to_storage_payload(result: BatchDocumentResult, segments: list[TextSegment]) -> dict[str, Any]:
    validation_issue_count = count_validation_issues(result.records)
    result_dict = {
        "mode": result.mode,
        "template_id": result.template_id,
        "template_name": result.template_name,
        "template_version": result.template_version or "v1",
        "nodes": result.records,
        "warnings": [],
    }
    documents = [
        {
            "filename": result.filename,
            "file_type": result.file_type,
            "segment_count": len(segments),
            "text_preview": preview_text_with_locations(segments),
        }
    ]
    return {
        "processing_status": result.processing_status,
        "review_status": summarize_review_status(result.records),
        "validation_status": "需复核" if validation_issue_count else "通过",
        "validation_issue_count": validation_issue_count,
        "mode": result.mode,
        "error_message": result.error_message,
        "processing_seconds": result.processing_seconds,
        "error_category": (
            result.error_category or classify_failure(result.error_message, validation_issue_count)
            if result.processing_status == "失败"
            else ""
        ),
        "documents": documents,
        "result": result_dict,
        "segments": segments_for_storage(segments),
    }


def stored_item_to_batch_result(item: Any) -> BatchDocumentResult:
    return BatchDocumentResult(
        filename=item.source_filename,
        template_id=item.template_id,
        template_name=item.template_name,
        template_version=item.template_version,
        processing_status=item.processing_status,
        records=item.result.get("nodes", []) if isinstance(item.result, dict) else [],
        error_message=item.error_message,
        file_type=item.file_type,
        created_at=item.created_at,
        updated_at=item.updated_at,
        mode=item.mode,
        processing_seconds=item.processing_seconds,
        error_category=item.error_category,
    )


def retry_batch_item(
    item: Any,
    *,
    config: Any,
    lang: str,
    translate_to_simplified_chinese: bool,
) -> tuple[bool, str]:
    if not item.segments:
        return False, "missing source"
    segments = [
        TextSegment(text=str(segment.get("text", "")), location=str(segment.get("location", "")))
        for segment in item.segments
    ]
    started = time.perf_counter()
    try:
        query_text = build_template_query(item.template_id, lang)
        result = run_extraction_for_document(
            config=config,
            template_id=item.template_id,
            template_name=item.template_name,
            template_version=item.template_version,
            query=query_text,
            filename=item.source_filename,
            file_type=item.file_type,
            file_size="",
            segments=segments,
            output_language=lang,
            translate_to_simplified_chinese=translate_to_simplified_chinese,
        )
        result = replace(result, processing_seconds=time.perf_counter() - started, error_category="")
        storage_payload = batch_result_to_storage_payload(result, segments)
        update_batch_item(item.id, template_version=item.template_version, **storage_payload)
        update_batch_job_counts(item.job_id)
        return True, ""
    except Exception as exc:
        clean_error = sanitize_error_message(str(exc), [config.openai_api_key])
        processing_seconds = time.perf_counter() - started
        update_batch_item(
            item.id,
            template_version=item.template_version,
            processing_status="失败",
            review_status="待复核",
            validation_status="需复核",
            validation_issue_count=1,
            mode="",
            error_message=clean_error,
            processing_seconds=processing_seconds,
            error_category=classify_failure(clean_error, 1),
            documents=item.documents,
            result=item.result,
            segments=item.segments,
        )
        update_batch_job_counts(item.job_id)
        return False, clean_error


def render_batch_result_tables(lang: str, results: list[BatchDocumentResult], key_prefix: str) -> None:
    if not results:
        return
    summary = build_batch_summary(results)
    st.subheader(tr(lang, "batch_result"))
    st.dataframe(
        [{"状态": status, "数量": count} for status, count in summary.items()],
        hide_index=True,
        width="stretch",
    )
    ledger_rows = build_ledger_rows(results)
    detail_rows = build_detail_rows(results)
    st.subheader(tr(lang, "batch_ledger"))
    st.dataframe(ledger_rows, hide_index=True, width="stretch")
    if st.download_button(
        tr(lang, "batch_export"),
        data=build_batch_ledger_xlsx(ledger_rows, detail_rows),
        file_name=safe_export_filename("batch_document_ledger.xlsx"),
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        key=f"{key_prefix}_batch_export",
        disabled=not can("export"),
    ):
        audit("export_excel", target_type="batch_ledger", status="success", metadata={"rows": len(ledger_rows)})
    with st.expander(tr(lang, "batch_detail")):
        st.dataframe(detail_rows, hide_index=True, width="stretch")


def render_batch_processing(
    lang: str,
    *,
    config: Any,
    selected_template_id: str,
    template_name: str,
    template_version: str,
    effective_query: str,
    translate_to_simplified_chinese: bool,
) -> None:
    st.subheader(tr(lang, "batch_section"))
    st.caption(tr(lang, "batch_caption"))
    if not can("upload") or not can("extract"):
        st.info(tr(lang, "permission_denied"))
        return
    batch_files = st.file_uploader(
        tr(lang, "uploader_label"),
        type=sorted(SUPPORTED_EXTENSIONS),
        accept_multiple_files=True,
        key=f"batch_uploader_{lang}",
    )
    if st.button(tr(lang, "batch_start"), width="stretch", key=f"batch_start_{lang}"):
        if selected_template_id == CUSTOM_TEMPLATE_ID:
            st.error(tr(lang, "batch_no_template"))
            return
        if not batch_files:
            st.error(tr(lang, "batch_no_files"))
            return
        count_validation = validate_batch_file_count(len(batch_files), config.max_batch_files)
        if not count_validation.allowed:
            st.error(count_validation.message)
            audit("run_batch_extraction", target_type="batch_job", status="failed", message=count_validation.message)
            return

        job_id = create_batch_job(
            title=f"{template_name} - {len(batch_files)} 个文档",
            template_id=selected_template_id,
            template_name=template_name,
            template_version=template_version,
            total_count=len(batch_files),
            status="处理中",
        )
        results: list[BatchDocumentResult] = []
        status_rows = [
            {"文件名": uploaded_file.name, "处理状态": "待处理", "失败原因": ""}
            for uploaded_file in batch_files
        ]
        status_placeholder = st.empty()
        status_placeholder.dataframe(status_rows, hide_index=True, width="stretch")
        progress = st.progress(0, text=tr(lang, "progress_ready"))
        for index, uploaded_file in enumerate(batch_files, start=1):
            item_started = time.perf_counter()
            status_rows[index - 1]["处理状态"] = "处理中"
            status_placeholder.dataframe(status_rows, hide_index=True, width="stretch")
            progress.progress(
                (index - 1) / len(batch_files),
                text=tr(lang, "progress_processing", index=index, total=len(batch_files), filename=uploaded_file.name),
            )
            payload = uploaded_file.getvalue()
            file_size = format_file_size(getattr(uploaded_file, "size", len(payload)))
            try:
                upload_validation = validate_upload_file(
                    uploaded_file.name,
                    len(payload),
                    max_file_size_mb=config.max_file_size_mb,
                    allowed_extensions=config.allowed_extensions,
                )
                if not upload_validation.allowed:
                    raise ValueError(upload_validation.message)
                extracted = cached_extract_document(
                    filename=uploaded_file.name,
                    content=payload,
                    ocr_engine=config.ocr_engine,
                    ocr_lang=config.ocr_lang,
                    tesseract_cmd=config.tesseract_cmd,
                )
                result = run_extraction_for_document(
                    config=config,
                    template_id=selected_template_id,
                    template_name=template_name,
                    template_version=template_version,
                    query=effective_query,
                    filename=uploaded_file.name,
                    file_type=extracted.file_type.upper(),
                    file_size=file_size,
                    segments=extracted.segments,
                    output_language=lang,
                    translate_to_simplified_chinese=translate_to_simplified_chinese,
                )
                result = replace(result, processing_seconds=time.perf_counter() - item_started, error_category="")
                storage_payload = batch_result_to_storage_payload(result, extracted.segments)
            except Exception as exc:
                clean_error = sanitize_error_message(str(exc), [config.openai_api_key])
                processing_seconds = time.perf_counter() - item_started
                result = BatchDocumentResult(
                    filename=uploaded_file.name,
                    template_id=selected_template_id,
                    template_name=template_name,
                    template_version=template_version,
                    processing_status="失败",
                    error_message=clean_error,
                    processing_seconds=processing_seconds,
                    error_category=classify_failure(clean_error, 1),
                    file_type="",
                    mode="",
                )
                storage_payload = {
                    "processing_status": "失败",
                    "review_status": "待复核",
                    "validation_status": "需复核",
                    "validation_issue_count": 1,
                    "mode": "",
                    "error_message": clean_error,
                    "processing_seconds": processing_seconds,
                    "error_category": result.error_category,
                    "documents": [{"filename": uploaded_file.name, "file_type": "", "segment_count": 0}],
                    "result": {
                        "nodes": [],
                        "template_id": selected_template_id,
                        "template_name": template_name,
                        "template_version": template_version,
                    },
                    "segments": [],
                }
            status_rows[index - 1]["处理状态"] = result.processing_status
            status_rows[index - 1]["失败原因"] = result.error_message
            status_placeholder.dataframe(status_rows, hide_index=True, width="stretch")
            results.append(result)
            save_batch_item(
                job_id=job_id,
                source_filename=uploaded_file.name,
                template_id=selected_template_id,
                template_name=template_name,
                template_version=template_version,
                file_type=result.file_type,
                **storage_payload,
            )
        update_batch_job_counts(job_id)
        audit(
            "run_batch_extraction",
            target_type="batch_job",
            target_id=job_id,
            target_name=template_name,
            status="success",
            metadata={"file_count": len(batch_files), "template_id": selected_template_id},
        )
        progress.progress(1.0, text=tr(lang, "progress_done"))
        st.success(tr(lang, "batch_saved", id=job_id))
        st.session_state["last_batch_results"] = results

    render_batch_result_tables(lang, st.session_state.get("last_batch_results", []), "latest")


def render_document_library(
    lang: str,
    *,
    config: Any,
    translate_to_simplified_chinese: bool,
) -> None:
    st.subheader(tr(lang, "library_section"))
    st.caption(tr(lang, "library_caption"))
    jobs = list_batch_jobs(limit=50)
    if jobs:
        st.dataframe(
            [
                {
                    "ID": job.id,
                    "开始时间": job.created_at,
                    "更新时间": job.updated_at,
                    "总耗时": format_elapsed(job.created_at, job.updated_at),
                    "任务标题": job.title,
                    "模板名称": job.template_name,
                    "模板版本": job.template_version,
                    "状态": job.status,
                    "总数": job.total_count,
                    "成功数": job.completed_count,
                    "失败数": job.failed_count,
                    "需复核数": job.review_count,
                }
                for job in jobs
            ],
            hide_index=True,
            width="stretch",
        )
    template_filter_options = {tr(lang, "all_options"): ""}
    for job in jobs:
        template_filter_options.setdefault(job.template_name, job.template_id)
    job_filter_options = {tr(lang, "all_options"): None}
    for job in jobs:
        job_filter_options[f"#{job.id} · {job.title}"] = job.id
    col_job, col_search, col_template, col_review, col_validation = st.columns(5)
    with col_job:
        job_label = st.selectbox("批量任务", options=list(job_filter_options.keys()), key=f"library_job_{lang}")
    with col_search:
        search = st.text_input(tr(lang, "library_search"), key=f"library_search_{lang}")
    with col_template:
        template_label = st.selectbox(
            tr(lang, "library_template_filter"),
            options=list(template_filter_options.keys()),
            key=f"library_template_{lang}",
        )
    with col_review:
        review_label = st.selectbox(
            tr(lang, "library_review_filter"),
            options=[tr(lang, "all_options"), *list(REVIEW_STATUS_OPTIONS)],
            key=f"library_review_{lang}",
        )
    with col_validation:
        validation_label = st.selectbox(
            tr(lang, "library_validation_filter"),
            options=[tr(lang, "all_options"), "通过", "需复核", "缺失", "格式异常"],
            key=f"library_validation_{lang}",
        )

    items = list_batch_items(
        job_id=job_filter_options[job_label],
        limit=100,
        search=search,
        template_id=template_filter_options[template_label],
        review_status="" if review_label == tr(lang, "all_options") else review_label,
        validation_status="" if validation_label == tr(lang, "all_options") else validation_label,
    )
    if not items:
        st.info(tr(lang, "library_empty"))
        return

    completed_count = sum(1 for item in items if item.processing_status == "已完成")
    review_count = sum(1 for item in items if item.processing_status == "需复核")
    failed_count = sum(1 for item in items if item.processing_status == "失败")
    average_seconds = (
        sum(float(item.processing_seconds or 0.0) for item in items) / len(items)
        if items
        else 0.0
    )
    st.dataframe(
        [
            {"指标": "当前列表文档数", "值": len(items)},
            {"指标": "已完成", "值": completed_count},
            {"指标": "需复核", "值": review_count},
            {"指标": "失败", "值": failed_count},
            {"指标": "平均处理耗时", "值": f"{round(average_seconds, 2)} 秒"},
        ],
        hide_index=True,
        width="stretch",
    )

    rows = [
        {
            "ID": item.id,
            "任务ID": item.job_id,
            "文件名": item.source_filename,
            "模板名称": item.template_name,
            "模板版本": item.template_version,
            "上传/处理时间": item.updated_at,
            "处理耗时(秒)": round(float(item.processing_seconds or 0.0), 2),
            "文档类型": item.file_type,
            "字段数量": len(item.result.get("nodes", [])) if isinstance(item.result, dict) else 0,
            "校验问题数": item.validation_issue_count,
            "校验问题摘要": batch_validation_issue_summary(item.result.get("nodes", []) if isinstance(item.result, dict) else []),
            "校验状态": item.validation_status,
            "复核状态": item.review_status,
            "处理模式": item.mode,
            "处理状态": item.processing_status,
            "失败分类": item.error_category if item.processing_status == "失败" else "",
            "失败原因": item.error_message if item.processing_status == "失败" else "",
        }
        for item in items
    ]
    st.dataframe(rows, hide_index=True, width="stretch")
    if st.download_button(
        "导出当前批量记录 Excel",
        data=build_batch_ledger_xlsx(
            build_ledger_rows([stored_item_to_batch_result(item) for item in items]),
            build_detail_rows([stored_item_to_batch_result(item) for item in items]),
        ),
        file_name=safe_export_filename("filtered_batch_records.xlsx"),
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        disabled=not can("export"),
        key=f"library_export_filtered_{lang}",
    ):
        audit("export_excel", target_type="batch_filtered_records", status="success", metadata={"rows": len(items)})
    failed_items = [item for item in items if item.processing_status == "失败"]
    if failed_items and st.button(
        tr(lang, "retry_failed"),
        width="stretch",
        key=f"library_retry_all_failed_{lang}",
        disabled=not can("retry") or not can("extract"),
    ):
        success_count = 0
        fail_count = 0
        for item in failed_items:
            success, message = retry_batch_item(
                item,
                config=config,
                lang=lang,
                translate_to_simplified_chinese=translate_to_simplified_chinese,
            )
            if success:
                success_count += 1
            else:
                fail_count += 1
                if message == "missing source":
                    audit("batch_retry", target_type="batch_item", target_id=item.id, status="failed", message=message)
        audit(
            "batch_retry",
            target_type="batch_item",
            status="success" if fail_count == 0 else "partial",
            metadata={"success_count": success_count, "fail_count": fail_count},
        )
        st.success(f"{tr(lang, 'retry_success')}：成功 {success_count}，失败 {fail_count}")
        st.rerun()

    labels = [f"#{item.id} · {item.source_filename} · {item.template_name}" for item in items]
    item_by_label = dict(zip(labels, items, strict=False))
    selected_label = st.selectbox(tr(lang, "library_detail"), options=labels, key=f"library_detail_{lang}")
    selected_item = item_by_label[selected_label]
    selected_records = selected_item.result.get("nodes", []) if isinstance(selected_item.result, dict) else []
    if selected_records:
        selected_editor_rows = [
            {
                "字段名": record.get("name", ""),
                "抽取值": record.get("value", ""),
                "规范化值": record.get("normalized_value", ""),
                "校验状态": record.get("validation_status", ""),
                "校验说明": record.get("validation_message", ""),
                "evidence_status": record.get("evidence_status", ""),
                "复核状态": record.get("review_status", ""),
            }
            for record in selected_records
        ]
        edited_detail_rows = st.data_editor(
            selected_editor_rows,
            hide_index=True,
            width="stretch",
            disabled=[
                "字段名",
                "抽取值",
                "规范化值",
                "校验状态",
                "校验说明",
                "evidence_status",
                *(["复核状态"] if not can("modify_review") else []),
            ],
            column_config={
                "复核状态": st.column_config.SelectboxColumn(
                    tr(lang, "review_status_column"),
                    options=list(REVIEW_STATUS_OPTIONS),
                    required=True,
                )
            },
            key=f"library_review_editor_{selected_item.id}_{lang}",
        )
        if can("modify_review") and st.button("保存复核状态", key=f"library_save_review_{selected_item.id}_{lang}"):
            updated_records: list[dict[str, Any]] = []
            for original, edited in zip(selected_records, edited_detail_rows, strict=False):
                updated = dict(original)
                updated["review_status"] = str(edited.get("复核状态", updated.get("review_status", "待复核")))
                updated_records.append(updated)
            updated_records = apply_review_decisions(updated_records)
            updated_result = dict(selected_item.result)
            updated_result["nodes"] = updated_records
            validation_issue_count = count_validation_issues(updated_records)
            update_batch_item(
                selected_item.id,
                template_version=selected_item.template_version,
                processing_status=derive_processing_status("已完成", updated_records, selected_item.error_message),
                review_status=summarize_review_status(updated_records),
                validation_status="需复核" if validation_issue_count else "通过",
                validation_issue_count=validation_issue_count,
                mode=selected_item.mode,
                error_message=selected_item.error_message,
                processing_seconds=selected_item.processing_seconds,
                error_category=selected_item.error_category if selected_item.processing_status == "失败" else "",
                documents=selected_item.documents,
                result=updated_result,
                segments=selected_item.segments,
            )
            update_batch_job_counts(selected_item.job_id)
            audit("modify_review_status", target_type="batch_item", target_id=selected_item.id, target_name=selected_item.source_filename, status="success")
            st.success("复核状态已保存")
            st.rerun()
    with st.expander("查看原始 JSON"):
        st.json(selected_item.result)
    render_pilot_feedback_form(
        lang,
        key_prefix=f"library_feedback_{selected_item.id}",
        document_id=selected_item.id,
        batch_job_id=selected_item.job_id,
        template_name=selected_item.template_name,
        template_version=selected_item.template_version,
    )
    col_retry, col_delete = st.columns(2)
    with col_retry:
        if st.button(
            tr(lang, "library_retry"),
            width="stretch",
            key=f"library_retry_{selected_item.id}_{lang}",
            disabled=not can("retry") or not can("extract"),
        ):
            if not selected_item.segments:
                audit("batch_retry", target_type="batch_item", target_id=selected_item.id, status="failed", message="missing source")
                st.error(tr(lang, "library_retry_missing_source"))
            else:
                success, message = retry_batch_item(
                    selected_item,
                    config=config,
                    lang=lang,
                    translate_to_simplified_chinese=translate_to_simplified_chinese,
                )
                audit(
                    "batch_retry",
                    target_type="batch_item",
                    target_id=selected_item.id,
                    target_name=selected_item.source_filename,
                    status="success" if success else "failed",
                    message=message,
                )
                if success:
                    st.success(tr(lang, "library_retry_done"))
                    st.rerun()
                else:
                    st.error(message or tr(lang, "library_retry_missing_source"))
    with col_delete:
        delete_confirmed = st.checkbox(
            tr(lang, "confirm_delete"),
            key=f"library_delete_confirm_{selected_item.id}_{lang}",
        )
        if st.button(
            tr(lang, "library_delete"),
            width="stretch",
            key=f"library_delete_{selected_item.id}_{lang}",
            disabled=not can("delete") or not delete_confirmed,
        ):
            delete_batch_item(selected_item.id)
            audit("delete_record", target_type="batch_item", target_id=selected_item.id, target_name=selected_item.source_filename, status="success")
            st.success(tr(lang, "library_deleted"))
            st.rerun()


def render_user_management(lang: str) -> None:
    if not can("manage_users"):
        return
    st.subheader(tr(lang, "user_management"))
    with st.expander(tr(lang, "new_user")):
        username = st.text_input(tr(lang, "username"), key=f"new_user_username_{lang}")
        display_name = st.text_input(tr(lang, "display_name"), key=f"new_user_display_{lang}")
        role = st.selectbox(tr(lang, "role"), options=list(ROLES), key=f"new_user_role_{lang}")
        password = st.text_input(tr(lang, "password"), type="password", key=f"new_user_password_{lang}")
        if st.button(tr(lang, "create_user"), key=f"create_user_{lang}"):
            try:
                user_id = create_user(username=username, password=password, role=role, display_name=display_name)
                audit("user_management", target_type="user", target_id=user_id, target_name=username, status="success", message="create_user")
                st.success(tr(lang, "user_action_success"))
                st.rerun()
            except Exception as exc:
                audit("user_management", target_type="user", target_name=username, status="failed", message=str(exc))
                st.error(str(exc))

    users = list_users()
    st.dataframe(
        [
            {
                "ID": user.id,
                "用户名": user.username,
                "显示名称": user.display_name,
                "角色": user.role,
                "创建时间": user.created_at,
                "最后登录": user.last_login_at,
                "启用": user.is_active,
            }
            for user in users
        ],
        hide_index=True,
        width="stretch",
    )
    labels = [f"#{user.id} · {user.username}" for user in users]
    if not labels:
        return
    selected_label = st.selectbox(tr(lang, "user_management"), options=labels, key=f"manage_user_select_{lang}")
    selected_user = users[labels.index(selected_label)]
    col_role, col_password, col_active = st.columns(3)
    with col_role:
        new_role = st.selectbox(tr(lang, "role"), options=list(ROLES), index=list(ROLES).index(selected_user.role), key=f"user_role_{selected_user.id}_{lang}")
        if st.button(tr(lang, "update_role"), key=f"update_role_{selected_user.id}_{lang}"):
            update_user_role(selected_user.id, new_role)
            audit("user_management", target_type="user", target_id=selected_user.id, target_name=selected_user.username, status="success", message="update_role")
            st.success(tr(lang, "user_action_success"))
            st.rerun()
    with col_password:
        new_password = st.text_input(tr(lang, "password"), type="password", key=f"reset_password_{selected_user.id}_{lang}")
        if st.button(tr(lang, "reset_password"), key=f"reset_password_btn_{selected_user.id}_{lang}"):
            if reset_user_password(selected_user.id, new_password):
                audit("user_management", target_type="user", target_id=selected_user.id, target_name=selected_user.username, status="success", message="reset_password")
                st.success(tr(lang, "user_action_success"))
    with col_active:
        action_label = tr(lang, "disable_user") if selected_user.is_active else tr(lang, "enable_user")
        if st.button(action_label, key=f"toggle_active_{selected_user.id}_{lang}"):
            set_user_active(selected_user.id, not selected_user.is_active)
            audit("user_management", target_type="user", target_id=selected_user.id, target_name=selected_user.username, status="success", message="toggle_active")
            st.success(tr(lang, "user_action_success"))
            st.rerun()


def render_audit_logs(lang: str) -> None:
    if not can("view_audit"):
        return
    user = current_user()
    if user is None:
        return
    username = str(user.get("username", ""))
    st.subheader(tr(lang, "audit_logs"))
    st.caption(tr(lang, "audit_scope_current_user", username=username))
    col_action, col_status = st.columns(2)
    logs_all = list_audit_logs(username_exact=username, limit=500)
    actions = sorted({log.action for log in logs_all})
    statuses = sorted({log.status for log in logs_all})
    with col_action:
        action_filter = st.selectbox(tr(lang, "audit_action_filter"), options=[tr(lang, "all_options"), *actions], key=f"audit_action_{lang}")
    with col_status:
        status_filter = st.selectbox(tr(lang, "audit_status_filter"), options=[tr(lang, "all_options"), *statuses], key=f"audit_status_{lang}")
    logs = list_audit_logs(
        username_exact=username,
        action="" if action_filter == tr(lang, "all_options") else action_filter,
        status="" if status_filter == tr(lang, "all_options") else status_filter,
        limit=300,
    )
    rows = [
        {
            "ID": log.id,
            "时间": log.created_at,
            "用户": log.username,
            "角色": log.role,
            "操作": log.action,
            "对象类型": log.target_type,
            "对象ID": log.target_id,
            "对象名称": log.target_name,
            "状态": log.status,
            "说明": log.message,
        }
        for log in logs
    ]
    st.dataframe(rows, hide_index=True, width="stretch")
    st.download_button(
        tr(lang, "export_audit_csv"),
        data=export_audit_csv(logs).encode("utf-8-sig"),
        file_name=safe_export_filename("audit_logs.csv"),
        mime="text/csv",
    )
    st.download_button(
        tr(lang, "export_audit_excel"),
        data=export_audit_xlsx(logs),
        file_name=safe_export_filename("audit_logs.xlsx"),
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


def render_pilot_feedback_form(
    lang: str,
    *,
    key_prefix: str,
    document_id: str | int = "",
    extraction_id: str | int = "",
    batch_job_id: str | int = "",
    template_name: str,
    template_version: str = "v1",
) -> None:
    if current_role() not in {"admin", "reviewer"}:
        return
    with st.expander(tr(lang, "pilot_feedback")):
        usefulness_options = ["有用", "一般", "无用"] if lang == "zh" else ["Useful", "Average", "Not useful"]
        issue_options = (
            ["抽取错误", "字段缺失", "evidence 不准", "OCR 错误", "模板字段不合适", "其他"]
            if lang == "zh"
            else ["Extraction error", "Missing fields", "Evidence mismatch", "OCR error", "Template mismatch", "Other"]
        )
        col_useful, col_minutes, col_issue = st.columns(3)
        with col_useful:
            usefulness = st.selectbox(tr(lang, "pilot_usefulness"), options=usefulness_options, key=f"{key_prefix}_usefulness_{lang}")
        with col_minutes:
            saved_minutes = st.number_input(
                tr(lang, "pilot_saved_minutes"),
                min_value=0,
                max_value=10000,
                value=0,
                step=1,
                key=f"{key_prefix}_minutes_{lang}",
            )
        with col_issue:
            issue_type = st.selectbox(tr(lang, "pilot_issue_type"), options=issue_options, key=f"{key_prefix}_issue_{lang}")
        comment = st.text_area(tr(lang, "pilot_comment"), key=f"{key_prefix}_comment_{lang}", height=90)
        if st.button(tr(lang, "pilot_submit"), key=f"{key_prefix}_submit_{lang}"):
            feedback_id = save_pilot_feedback(
                username=str(current_user().get("username", "")) if current_user() else "",
                document_id=document_id,
                extraction_id=extraction_id,
                batch_job_id=batch_job_id,
                template_name=template_name,
                template_version=template_version or "v1",
                usefulness=usefulness,
                saved_minutes=int(saved_minutes),
                issue_type=issue_type,
                comment=comment,
            )
            audit("submit_pilot_feedback", target_type="pilot_feedback", target_id=feedback_id, target_name=template_name, status="success")
            st.success(tr(lang, "pilot_saved"))


def render_pilot_dashboard(lang: str) -> None:
    if current_role() not in {"admin", "reviewer"}:
        return
    st.subheader(tr(lang, "pilot_dashboard"))
    st.caption(tr(lang, "pilot_caption"))
    all_items = list_batch_items(limit=1000)
    all_feedbacks = list_pilot_feedback(limit=1000)
    template_names = sorted({item.template_name for item in all_items if item.template_name} | {feedback.template_name for feedback in all_feedbacks if feedback.template_name})
    template_versions = sorted({item.template_version or "v1" for item in all_items} | {feedback.template_version or "v1" for feedback in all_feedbacks})
    feedback_users = sorted({feedback.username for feedback in all_feedbacks if feedback.username})
    issue_types = sorted({feedback.issue_type for feedback in all_feedbacks if feedback.issue_type})

    col_start, col_end, col_template, col_version = st.columns(4)
    with col_start:
        start_filter = st.text_input("开始日期", placeholder="YYYY-MM-DD", key=f"pilot_start_{lang}")
    with col_end:
        end_filter = st.text_input("结束日期", placeholder="YYYY-MM-DD", key=f"pilot_end_{lang}")
    with col_template:
        template_filter = st.selectbox("模板名称", options=[tr(lang, "all_options"), *template_names], key=f"pilot_template_{lang}")
    with col_version:
        version_filter = st.selectbox("模板版本", options=[tr(lang, "all_options"), *template_versions], key=f"pilot_version_{lang}")
    col_user, col_issue = st.columns(2)
    with col_user:
        user_filter = st.selectbox("反馈用户", options=[tr(lang, "all_options"), *feedback_users], key=f"pilot_user_{lang}")
    with col_issue:
        issue_filter = st.selectbox("问题类型", options=[tr(lang, "all_options"), *issue_types], key=f"pilot_issue_filter_{lang}")

    metrics = build_pilot_metrics(
        all_items,
        all_feedbacks,
        start_date=start_filter,
        end_date=end_filter,
        template_name="" if template_filter == tr(lang, "all_options") else template_filter,
        template_version="" if version_filter == tr(lang, "all_options") else version_filter,
        username="" if user_filter == tr(lang, "all_options") else user_filter,
        issue_type="" if issue_filter == tr(lang, "all_options") else issue_filter,
    )
    overall_rows = [{"指标名称": key, "指标值": value} for key, value in metrics["overall"].items()]
    quality_rows = [{"指标名称": key, "指标值": value} for key, value in metrics["quality"].items()]
    col_overall, col_quality = st.columns(2)
    with col_overall:
        st.markdown(f"**{tr(lang, 'pilot_overall')}**")
        st.dataframe(overall_rows, hide_index=True, width="stretch")
    with col_quality:
        st.markdown(f"**{tr(lang, 'pilot_quality')}**")
        st.dataframe(quality_rows, hide_index=True, width="stretch")
    st.markdown(f"**{tr(lang, 'pilot_by_template')}**")
    st.dataframe(metrics["by_template"], hide_index=True, width="stretch")
    st.markdown("**模板版本比较**")
    st.dataframe(metrics["template_version_comparison"], hide_index=True, width="stretch")
    col_issue_rows, col_change_rows, col_evidence_rows = st.columns(3)
    with col_issue_rows:
        st.markdown("**Top 问题类型**")
        st.dataframe(metrics["issue_type_rows"], hide_index=True, width="stretch")
    with col_change_rows:
        st.markdown("**人工修改字段**")
        st.dataframe(metrics["manual_change_fields"], hide_index=True, width="stretch")
    with col_evidence_rows:
        st.markdown("**Evidence 问题字段**")
        st.dataframe(metrics["evidence_failure_fields"], hide_index=True, width="stretch")
    st.markdown("**Evidence 状态分布**")
    st.dataframe(metrics["evidence_status_distribution"], hide_index=True, width="stretch")
    with st.expander(tr(lang, "pilot_feedback_detail")):
        st.dataframe(metrics["feedback_rows"], hide_index=True, width="stretch")
    if st.download_button(
        tr(lang, "pilot_report_export"),
        data=build_pilot_report_xlsx(metrics),
        file_name=safe_export_filename("pilot_report.xlsx"),
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        disabled=not can("export"),
        key=f"pilot_report_{lang}",
    ):
        audit("export_pilot_report", target_type="pilot_report", status="success")


def render_result(lang: str, extraction: dict[str, Any]) -> None:
    for warning in extraction["warnings"]:
        st.warning(warning)

    records = extraction["records"]
    st.subheader(tr(lang, "result_table"))
    if records:
        edited_records = st.data_editor(
            records,
            hide_index=True,
            width="stretch",
            disabled=[
                "name",
                "value",
                "evidence",
                "location",
                "confidence",
                "normalized_value",
                "validation_status",
                "validation_message",
                *(["review_status"] if not can("modify_review") else []),
            ],
            column_config={
                "review_status": st.column_config.SelectboxColumn(
                    tr(lang, "review_status_column"),
                    options=list(REVIEW_STATUS_OPTIONS),
                    required=True,
                ),
                "normalized_value": st.column_config.TextColumn(tr(lang, "normalized_value_column")),
                "validation_status": st.column_config.TextColumn(tr(lang, "validation_status_column")),
                "validation_message": st.column_config.TextColumn(tr(lang, "validation_message_column")),
            },
            key=f"review_table_{extraction['signature_id']}",
        )
        reviewed_records = apply_review_decisions(edited_records)
        extraction["records"] = reviewed_records
        extraction["result_dict"]["nodes"] = reviewed_records
        extraction["result_json"] = json.dumps(extraction["result_dict"], ensure_ascii=False, indent=2)
        if can("modify_review") and reviewed_records != records:
            audit("modify_review_status", target_type="extraction", target_id=extraction["signature_id"], status="success")
            st.rerun()
        st.subheader(tr(lang, "highlighted_evidence"))
        highlighted_html = highlighted_evidence_html(reviewed_records, extraction.get("segments", []))
        if highlighted_html:
            st.markdown(highlighted_html, unsafe_allow_html=True)
        else:
            st.caption(tr(lang, "no_highlighted_evidence"))
    else:
        st.info(tr(lang, "no_nodes"))

    st.subheader(tr(lang, "json_result"))
    st.code(extraction["result_json"], language="json")
    st.download_button(
        label=tr(lang, "export_json"),
        data=extraction["result_json"].encode("utf-8"),
        file_name=safe_export_filename("document_nodes.json"),
        mime="application/json",
        disabled=not can("export"),
    )
    excel_rows = excel_rows_from_records(
        extraction["records"],
        extraction["documents"],
        extraction["template_name"],
    )
    st.download_button(
        label=tr(lang, "export_excel"),
        data=build_extraction_xlsx(excel_rows),
        file_name=safe_export_filename("document_nodes.xlsx"),
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        disabled=not excel_rows or not can("export"),
    )

    st.subheader(tr(lang, "save_section"))
    save_title = st.text_input(
        tr(lang, "save_title"),
        value=extraction["default_title"],
        key=f"save_title_{extraction['signature_id']}",
    )
    if st.button(
        tr(lang, "save_button"),
        width="stretch",
        key=f"save_result_{extraction['signature_id']}",
        disabled=not can("extract"),
    ):
        saved_id = save_extraction(
            title=save_title.strip() or extraction["default_title"],
            query=extraction["query"],
            mode=extraction["mode"],
            documents=extraction["documents"],
            result=extraction["result_dict"],
        )
        audit("save_result", target_type="saved_extraction", target_id=saved_id, target_name=save_title, status="success")
        st.success(tr(lang, "saved_success", id=saved_id))
    render_pilot_feedback_form(
        lang,
        key_prefix=f"extraction_feedback_{extraction['signature_id']}",
        extraction_id=extraction["signature_id"],
        template_name=extraction.get("template_name", "自定义"),
        template_version=extraction.get("template_version", "v1"),
    )


@dataclass(frozen=True)
class ExtractionSettings:
    selected_template_id: str
    template_name: str
    template_version: str
    effective_query: str
    translate_to_simplified_chinese: bool


def render_page_navigation(lang: str) -> str:
    labels = {
        "single": "单次抽取" if lang == "zh" else "Single Extraction",
        "batch": tr(lang, "batch_section"),
        "library": tr(lang, "library_section"),
        "pilot": tr(lang, "pilot_dashboard"),
        "users": tr(lang, "user_management"),
        "audit": tr(lang, "audit_logs"),
    }
    page_ids = ["single", "library"]
    if can("upload") and can("extract"):
        page_ids.insert(1, "batch")
    if current_role() in {"admin", "reviewer"}:
        page_ids.append("pilot")
    if can("manage_users"):
        page_ids.append("users")
    if can("view_audit"):
        page_ids.append("audit")

    options = [labels[page_id] for page_id in page_ids]
    nav_key = f"active_page_{lang}"
    if st.session_state.get(nav_key) not in options:
        st.session_state[nav_key] = options[0]

    st.sidebar.divider()
    selected_label = st.sidebar.radio(
        "功能导航" if lang == "zh" else "Navigation",
        options=options,
        key=nav_key,
    )
    return page_ids[options.index(selected_label)]


def render_template_controls(lang: str) -> ExtractionSettings:
    template_labels = template_options(lang)
    selected_template_label = st.selectbox(
        tr(lang, "template_label"),
        options=list(template_labels.values()),
        help=tr(lang, "template_help"),
        key=f"template_label_{lang}",
    )
    selected_template_id = next(
        (
            template_id
            for template_id, label in template_labels.items()
            if label == selected_template_label
        ),
        CUSTOM_TEMPLATE_ID,
    )
    selected_template = get_template(selected_template_id)
    template_query = build_template_query(selected_template_id, lang)
    if selected_template:
        st.caption(tr(lang, "template_fields", fields="、".join(selected_template.fields)))
        st.caption(tr(lang, "template_prompt_caption"))

    query = st.text_area(
        tr(lang, "query_label"),
        value=template_query if selected_template_id != CUSTOM_TEMPLATE_ID else tr(lang, "default_query"),
        height=90,
        placeholder=tr(lang, "query_placeholder"),
        disabled=selected_template_id != CUSTOM_TEMPLATE_ID,
        key=f"query_{lang}_{selected_template_id}",
    )
    effective_query = template_query if selected_template_id != CUSTOM_TEMPLATE_ID else query
    template_name = selected_template.name(lang) if selected_template else template_labels[CUSTOM_TEMPLATE_ID]

    translate_to_simplified_chinese = st.checkbox(
        tr(lang, "translate_to_zh"),
        value=(lang == "zh"),
        help=tr(lang, "translate_to_zh_help"),
        key=f"translate_to_zh_{lang}",
    )

    return ExtractionSettings(
        selected_template_id=selected_template_id,
        template_name=template_name,
        template_version=get_template_version(selected_template_id),
        effective_query=effective_query,
        translate_to_simplified_chinese=translate_to_simplified_chinese,
    )


lang = select_language()
app_config = load_config()
if not render_login_gate(lang, app_config):
    st.stop()
render_status(lang)
render_saved_history(lang)
render_upload_styles()
active_page = render_page_navigation(lang)

if active_page == "batch":
    batch_settings = render_template_controls(lang)
    render_batch_processing(
        lang,
        config=app_config,
        selected_template_id=batch_settings.selected_template_id,
        template_name=batch_settings.template_name,
        template_version=batch_settings.template_version,
        effective_query=batch_settings.effective_query,
        translate_to_simplified_chinese=batch_settings.translate_to_simplified_chinese,
    )
    st.stop()

if active_page == "library":
    render_document_library(
        lang,
        config=app_config,
        translate_to_simplified_chinese=bool(st.session_state.get(f"translate_to_zh_{lang}", lang == "zh")),
    )
    st.stop()

if active_page == "pilot":
    render_pilot_dashboard(lang)
    st.stop()

if active_page == "users":
    render_user_management(lang)
    st.stop()

if active_page == "audit":
    render_audit_logs(lang)
    st.stop()

st.title(tr(lang, "page_title"))
st.caption(tr(lang, "main_caption"))

st.subheader(tr(lang, "upload_title"))
st.caption(tr(lang, "upload_caption", max_files=MAX_UPLOAD_FILES))

uploaded_files = st.file_uploader(
    tr(lang, "uploader_label"),
    type=sorted(SUPPORTED_EXTENSIONS),
    help=tr(lang, "uploader_help"),
    accept_multiple_files=True,
) if can("upload") else []

saved_document_previews = render_saved_documents_picker(lang)
settings = render_template_controls(lang)
selected_template_id = settings.selected_template_id
effective_query = settings.effective_query
template_name = settings.template_name
translate_to_simplified_chinese = settings.translate_to_simplified_chinese

config = load_config()
max_upload_files = min(MAX_UPLOAD_FILES, config.max_batch_files)
selected_files = uploaded_files[:max_upload_files] if uploaded_files else []
skipped_count = max(0, len(uploaded_files) - max_upload_files) if uploaded_files else 0
upload_document_previews: list[DocumentPreview] = []
document_rows: list[dict[str, str | int]] = []

if skipped_count:
    st.warning(tr(lang, "skip_warning", max_files=max_upload_files, skipped=skipped_count))

if selected_files:
    progress = st.progress(0, text=tr(lang, "progress_ready"))
    for index, uploaded_file in enumerate(selected_files, start=1):
        payload = uploaded_file.getvalue()
        upload_validation = validate_upload_file(
            uploaded_file.name,
            len(payload),
            max_file_size_mb=config.max_file_size_mb,
            allowed_extensions=config.allowed_extensions,
        )
        if not upload_validation.allowed:
            st.error(tr(lang, "upload_rejected", filename=uploaded_file.name, reason=upload_validation.message))
            audit(
                "upload_document",
                target_type="document",
                target_name=uploaded_file.name,
                status="failed",
                message=upload_validation.message,
            )
            continue
        audit(
            "upload_document",
            target_type="document",
            target_name=uploaded_file.name,
            status="success",
            metadata={"size": len(payload)},
        )
        progress.progress(
            (index - 1) / len(selected_files),
            text=tr(lang, "progress_processing", index=index, total=len(selected_files), filename=uploaded_file.name),
        )
        extracted = cached_extract_document(
            filename=uploaded_file.name,
            content=payload,
            ocr_engine=config.ocr_engine,
            ocr_lang=config.ocr_lang,
            tesseract_cmd=config.tesseract_cmd,
        )

        file_size = format_file_size(getattr(uploaded_file, "size", len(payload)))
        upload_document_previews.append(
            DocumentPreview(
                filename=uploaded_file.name,
                file_type=extracted.file_type.upper(),
                file_size=file_size,
                segments=extracted.segments,
                warnings=extracted.warnings,
            )
        )

        for warning in extracted.warnings:
            st.warning(tr(lang, "warning_prefix", filename=uploaded_file.name, warning=warning))

    progress.progress(1.0, text=tr(lang, "progress_done"))

document_previews = [*upload_document_previews, *saved_document_previews]
all_segments: list[TextSegment] = []
for document in document_previews:
    all_segments.extend(with_filename_locations(document.filename, document.segments))
    document_rows.append(
        {
            tr(lang, "col_filename"): document.filename,
            tr(lang, "col_source"): tr(lang, "source_saved" if document.source == "saved" else "source_upload"),
            tr(lang, "col_type"): document.file_type,
            tr(lang, "col_size"): document.file_size,
            tr(lang, "col_segments"): len(document.segments),
            tr(lang, "col_status"): tr(lang, "status_extracted") if document.segments else tr(lang, "status_no_text"),
        }
    )

if document_previews:
    if upload_document_previews:
        upload_segment_count = sum(len(document.segments) for document in upload_document_previews)
        st.success(
            tr(
                lang,
                "batch_success",
                count=len(upload_document_previews),
                segments=upload_segment_count,
            )
        )
    st.info(tr(lang, "documents_ready", count=len(document_previews), segments=len(all_segments)))
    st.dataframe(document_rows, hide_index=True, width="stretch")

    st.subheader(tr(lang, "raw_preview"))
    if all_segments:
        for index, document in enumerate(document_previews, start=1):
            preview = preview_text_with_locations(document.segments)
            segment_count = len(document.segments)

            st.caption(
                tr(
                    lang,
                    "doc_preview_caption",
                    index=index,
                    filename=document.filename,
                    file_type=document.file_type,
                    file_size=document.file_size,
                    segments=segment_count,
                )
            )
            if preview:
                st.text_area(
                    tr(lang, "text_content"),
                    value=preview,
                    height=260,
                    label_visibility="collapsed",
                    key=f"preview_{lang}_{index}_{document.source}_{document.saved_document_id}_{document.filename}",
                )
            else:
                st.info(tr(lang, "doc_no_text", filename=document.filename))
    else:
        st.info(tr(lang, "no_text_info"))

    render_document_library_saver(lang, document_previews)

col_extract, col_hint = st.columns([1, 3])
with col_extract:
    run_clicked = st.button(
        tr(lang, "start_extract"),
        type="primary",
        width="stretch",
        disabled=not can("extract"),
    )
with col_hint:
    st.caption(tr(lang, "not_found_hint"))

if document_previews:
    extraction_signature = current_signature(
        query=effective_query,
        document_previews=document_previews,
        lang=lang,
        translate_to_simplified_chinese=translate_to_simplified_chinese,
    )
    extraction_signature_id = signature_id(extraction_signature)

    if run_clicked:
        if not effective_query.strip():
            st.error(tr(lang, "query_required"))
        elif not all_segments:
            st.error(tr(lang, "no_segments_error"))
        else:
            with st.spinner(tr(lang, "extracting")):
                extractor = NodeExtractor(config)
                result = extractor.extract(
                    query=effective_query,
                    segments=all_segments,
                    output_language=lang,
                    translate_to_simplified_chinese=translate_to_simplified_chinese,
                )

            records = apply_template_fields(selected_template_id, [node.to_dict() for node in result.nodes])
            records = validate_records(selected_template_id, records, all_segments)
            result_dict = result.to_dict()
            result_dict["nodes"] = records
            result_dict["translate_to_simplified_chinese"] = translate_to_simplified_chinese
            result_dict["template_id"] = selected_template_id
            result_dict["template_name"] = template_name
            result_dict["template_version"] = settings.template_version
            result_json = json.dumps(result_dict, ensure_ascii=False, indent=2)
            st.session_state["last_extraction"] = {
                "signature": extraction_signature,
                "signature_id": extraction_signature_id,
                "query": effective_query,
                "mode": result.mode,
                "warnings": result.warnings,
                "records": records,
                "result_dict": result_dict,
                "result_json": result_json,
                "documents": documents_for_storage(document_previews),
                "segments": all_segments,
                "default_title": default_save_title(document_previews, lang),
                "template_id": selected_template_id,
                "template_name": template_name,
                "template_version": settings.template_version,
            }
            audit(
                "run_single_extraction",
                target_type="document",
                target_name=default_save_title(document_previews, lang),
                status="success",
                metadata={"template_id": selected_template_id, "document_count": len(document_previews)},
            )

    last_extraction = st.session_state.get("last_extraction")
    if last_extraction and last_extraction.get("signature") == extraction_signature:
        render_result(lang, last_extraction)
else:
    st.info(tr(lang, "initial_info"))
