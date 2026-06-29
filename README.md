# 智能文档节点抽取助手

一个从 0 搭建的企业级 MVP：上传 PDF、Word、TXT 或图片，系统抽取文本，并根据用户输入的需求生成结构化信息节点、原文依据和定位信息。

## 功能

- 上传 PDF、DOCX、TXT、PNG、JPG、JPEG、BMP、TIFF、WEBP
- 自动识别文件类型并提取文本
- PDF 使用 PyMuPDF
- Word 使用 python-docx
- 图片 OCR 支持 Tesseract、EasyOCR、PaddleOCR 的本地方案
- 大模型调用封装在独立模块中，通过环境变量配置
- 无 API Key 时启用规则降级抽取，避免编造
- 页面展示原始文本预览、结果表格、JSON 结果
- 支持导出 JSON 文件

## 快速开始

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
copy .env.example .env
streamlit run app.py
```

打开 Streamlit 输出的本地地址即可使用。

## FastAPI 与接口探测

启动 FastAPI：

```powershell
cd /d E:\codex\MVP
python -m uvicorn api:app --host 0.0.0.0 --port 8000
```

如 `.env` 配置了 `API_TOKEN`，请求需带：

```text
Authorization: Bearer <API_TOKEN>
```

常用检查：

```powershell
curl http://localhost:8000/health -H "Authorization: Bearer <API_TOKEN>"
curl http://localhost:8000/templates -H "Authorization: Bearer <API_TOKEN>"
curl http://localhost:8000/metrics/pilot -H "Authorization: Bearer <API_TOKEN>"
```

也可以用内置脚本一次检查 `/health`、`/templates` 和 token 鉴权：

```powershell
python scripts\probe_api.py --base-url http://localhost:8000 --token <API_TOKEN>
```

`/metrics/pilot` 支持可选查询参数：`start_date`、`end_date`、`template_name`、`template_version`、`username`、`issue_type`。

## 局域网访问

如需让同一局域网内的其他主机访问，请在本机启动：

```cmd
cd /d E:\codex\MVP
scripts\start_lan.bat
```

如果你使用 PowerShell，也可以运行 `.\scripts\start_lan.ps1`。若 PowerShell 提示禁止运行脚本，请改用上面的 `.bat` 启动方式。

如果希望启动后关闭当前终端也继续运行，可使用后台启动脚本：

```cmd
cd /d E:\codex\MVP
scripts\start_lan_detached.bat
```

脚本会打开一个最小化的服务窗口；保持该窗口打开，关闭它就会停止应用。日志会写入 `logs\streamlit-8501.out.log`。

注意：在 Windows 命令提示符里从 `C:` 盘切到 `E:` 盘时，必须使用 `cd /d E:\codex\MVP`，只输入 `cd E:\codex\MVP` 不会切换盘符。

脚本会打印本机地址和局域网地址，例如：

```text
Local:   http://localhost:8501
LAN:     http://192.168.1.10:8501
```

其他主机访问 `LAN` 地址即可。若无法打开，请确认两台机器在同一网络，并允许 Python 或端口 `8501` 通过 Windows 防火墙。

## 公网临时访问

如果需要让不在同一网络里的测试人员访问 MVP，推荐使用 Cloudflare Tunnel 生成临时 HTTPS 地址。它不需要配置路由器端口映射，适合演示和试点验证。

先安装 `cloudflared`：

```powershell
winget install --id Cloudflare.cloudflared
```

也可以从 Cloudflare GitHub Release 下载 `cloudflared-windows-amd64.exe`，并放到：

```text
E:\codex\MVP\tools\cloudflared.exe
```

启动公网演示：

```cmd
cd /d E:\codex\MVP
scripts\start_public_tunnel.bat
```

脚本会在本机启动 Streamlit，并运行：

```text
cloudflared tunnel --protocol http2 --url http://127.0.0.1:8501
```

终端输出里会出现类似下面的地址：

```text
https://example.trycloudflare.com
```

把这个 HTTPS 地址发给外网测试人员即可。保持该窗口打开，关闭窗口后公网地址会失效。

安全提醒：

- 分享公网地址前，请在 `.env` 中设置强 `ADMIN_PASSWORD`。
- 公网临时隧道适合演示和小范围试点，不建议上传高敏感或未获授权的真实文档。
- 如需长期稳定公网部署，建议改用有鉴权、HTTPS、备份和监控的服务器或 Docker 部署。
## 环境变量

复制 `.env.example` 为 `.env`，按需填写：

```text
OPENAI_API_KEY=你的 API Key
OPENAI_MODEL=gpt-4o-mini
OPENAI_BASE_URL=
OCR_ENGINE=auto
OCR_LANG=chi_sim+eng
TESSERACT_CMD=
```

说明：

- `OPENAI_API_KEY` 为空时，系统不会调用大模型，会使用规则降级抽取并标注低置信度。
- `API_TOKEN` 用于保护 FastAPI；内部试点部署建议设置为随机长字符串。
- `OPENAI_BASE_URL` 可用于兼容 OpenAI SDK 的代理或私有网关。
- `OCR_ENGINE` 可选：`auto`、`tesseract`、`easyocr`、`paddleocr`。
- `OCR_LANG` 主要用于 Tesseract，例如 `chi_sim+eng`。
- `TESSERACT_CMD` 可选：当 Tesseract 未加入 PATH 时，可填写 `tesseract.exe` 的绝对路径。

## 图片 OCR 依赖

默认依赖中包含轻量的 `pytesseract` 和 `pillow`，但 Tesseract 还需要安装本机 OCR 程序，并配置到 PATH。

如果要启用 EasyOCR 或 PaddleOCR，可按需安装：

```powershell
python -m pip install -r requirements-ocr-optional.txt
```

这些 OCR 依赖较重，且可能受 Python 版本、CPU/GPU、系统环境影响。若安装失败，TXT/PDF/Word 和大模型抽取仍可使用。

## 测试

```powershell
python -m unittest discover -s tests
```

## Docker Compose

```powershell
cd /d E:\codex\MVP
docker compose up --build
```

默认同时启动：

- Streamlit：`http://localhost:8501`
- FastAPI：`http://localhost:8000`

`.dockerignore` 已排除 `.env`、`data/`、`logs/`、`exports/`、虚拟环境和缓存目录，避免 API Key、SQLite 数据和运行时导出文件进入镜像构建上下文。

## 数据清理

```powershell
python scripts\cleanup_old_records.py
```

脚本按 `DATA_RETENTION_DAYS` 清理 `saved_extractions`、`saved_documents`、`batch_items`、`batch_jobs` 中超过保留期的记录。它会删除文档库中保存的识别文本和批量记录中的文本片段，不删除 `audit_logs`，也不会清理 `.env` 或日志文件。运行前会打印计划清理数量，运行后写入一条系统审计日志。

## 项目结构

```text
.
├── app.py
├── requirements.txt
├── requirements-ocr-optional.txt
├── .env.example
├── src/
│   └── docnode_assistant/
│       ├── config.py
│       ├── extractors.py
│       ├── heuristics.py
│       ├── llm_client.py
│       └── models.py
└── tests/
    ├── test_extractors.py
    ├── test_heuristics.py
    └── test_llm_client.py
```

