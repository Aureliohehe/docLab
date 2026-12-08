# DocLab · AI 智能文档处理工作台

DocLab 是面向学习与研究的 Web 文档工作台。支持 PDF 管理与阅读、原文检索、页面处理、OCR 和知识笔记。接入兼容模型后，可在阅读时流式问答、总结、解释或翻译选区。

**v0.1.0** 已验证原生生产模式、Docker Compose、三种浏览器引擎及 DeepSeek 接入。 [发布验收记录](docs/verification.md)

## 本地启动

需要 Linux、macOS 或 WSL、Python 3.12、uv，以及支持 Vite 8 的 Node.js（建议 24 LTS）。

后端在第一个终端运行。

```bash
cd backend
uv sync --locked --python 3.12
uv run uvicorn doclab.main:app --host 127.0.0.1 --port 8000
```

前端在第二个终端运行。

```bash
cd frontend
npm ci
npm run dev -- --host 127.0.0.1
```

浏览器打开 <http://127.0.0.1:5173>。接口文档位于 <http://127.0.0.1:8000/api/docs>。Vite 默认将 `/api` 转发到 8000 端口。使用其他后端地址时配置 `DOCLAB_API_URL`。应用启动时自动应用 Alembic 迁移。

生产构建可由 FastAPI 直接提供，也可使用 Docker Compose 启动。部署、备份与恢复步骤见 [部署文档](docs/deployment.md)。

## 演示流程

1. 上传一份包含目录和文本的 PDF。在文档库创建文件夹，编辑文档标签并收藏。
2. 打开文档，点击目录、输入页码，或在左侧搜索正文。从搜索结果定位到页。
3. 从阅读器打开「提取页面」。输入 `1-2`，提交并下载产物。拆分时用 `1-2,3` 生成两个独立文件，合并时可以调整源文件顺序。
4. 刷新「任务记录」检查处理结果与下载链接。初次打开工作区时，首页显示真实空状态。

需要本地生成一份三页、带目录的演示 PDF 时，可在 `backend/` 运行：

```bash
uv run python tests/pdf_fixture.py /tmp/doclab-demo.pdf "DocLab Course Research"
```

## 文档助手与模型配置

打开 PDF 后点击阅读器工具栏的「文档助手」，选择「建立索引」。索引生成后，可在当前页或整份文档查找原文。检索通过本地稀疏词项向量匹配中英文，无需模型服务。点击检索结果的页码即可跳页。

在后端启动前设置以下环境变量，启用问答和总结。基址保留服务前缀（例如 `/v1`）。DocLab 会自动拼接 `/chat/completions`。本机 loopback 服务可以使用 HTTP，其他地址使用 HTTPS。

```bash
export DOCLAB_AI_BASE_URL="https://your-provider.example/v1"
export DOCLAB_AI_MODEL="your-chat-model"
# 如服务要求密钥，在后端环境设置 DOCLAB_AI_API_KEY。
uv run uvicorn doclab.main:app --host 127.0.0.1 --port 8000
```

如果终端已经设置 `DEEPSEEK_API_KEY`，可以使用已实测的 `deepseek-flash`。在启动后端或运行 `docker compose up` 前，执行以下配置。密钥保留在进程环境中。 [DeepSeek API 文档](https://api-docs.deepseek.com/)

```bash
export DOCLAB_AI_BASE_URL="https://api.deepseek.com"
export DOCLAB_AI_MODEL="deepseek-flash"
export DOCLAB_AI_API_KEY="${DEEPSEEK_API_KEY:?请先设置 DEEPSEEK_API_KEY}"
```

界面显示目标服务地址。确认后，提问发送问题和最多 8 个检索片段，续问时附带同一范围内最近两轮问答。总结最多发送 12 个片段，长文档均匀抽样并显示覆盖范围。选区解释和翻译仅发送经索引校验的本页选区，最多 500 个字符。生成完成的回答及引用写入 SQLite，可在「会话历史」回放。

## 知识笔记与 OCR

- 在回答下点击「保存为笔记」，把回答和可跳页的引用保存为 Markdown。也可独立创建笔记，选择关联文档，并实时预览或导出 `.md`。删除原件时，已保存的笔记正文会保留。
- 在文档助手选择「OCR 识别扫描页」，用 Tesseract 为缺少文本的页面识别正文，并将结果加入索引。一次最多识别 20 页，可从任务记录下载 OCR 文本。
- 文档工具可将 PDF 转为 TXT、按页分节的 Markdown，或将单页导出为 PNG。PNG 依赖 Poppler，OCR 还需要 Tesseract 和语言包。未安装时，界面会显示相应能力状态。

Ubuntu 或 Debian 可安装这些可选依赖，并重启后端。在「设置」中选择已安装的 OCR 语言。

```bash
sudo apt install poppler-utils tesseract-ocr tesseract-ocr-eng tesseract-ocr-chi-sim
```

## 存储与限制

- 数据默认存放在 `backend/data/`，也可用 `DOCLAB_DATA_DIR` 指定绝对路径。SQLite、原件和产物都保存在这个目录内。
- 现阶段面向本地单进程使用。工作区由浏览器中的 HttpOnly Cookie 识别。清除站点 Cookie 或切换浏览器会打开新工作区。备份时应保留数据目录和原浏览器工作区。
- 支持未加密的 PDF。单份上传最多 40 MB 和 500 页，文本搜索需要 PDF 中可提取的正文。页面处理会生成独立文件，产物保留页面内容，原文档的交互式批注和目录可能不会被复制。
- 上传、阅读、页面处理、笔记编辑和索引在本机运行。模型只在用户确认后接收本轮分析所需片段及相关会话上下文。

## 验证

```bash
(cd backend && uv run pytest -q)
(cd frontend && npm run build)
(cd frontend && npx playwright install chromium && npm run test:e2e)
```

Playwright 启动独立的前后端、本地 Chat Completions 测试服务与临时数据目录。旧版 Linux 可设置 `DOCLAB_TEST_CHROMIUM` 指向已有的 Chromium 可执行文件。测试覆盖文档隔离、处理产物、扫描页 OCR、SSE 断流、引用跳页、会话回放和笔记保存。

在支持当前 Playwright 版本的系统上，可用以下命令验证同源生产构建、三个浏览器引擎及键盘和 axe-core 检查。

```bash
cd frontend
npm run build
npx playwright install chromium firefox webkit
DOCLAB_E2E_PRODUCTION=1 DOCLAB_E2E_BROWSERS=chromium,firefox,webkit npm run test:e2e
```

[需求、架构、数据库与 REST API](docs/design.md) · [分阶段计划](docs/roadmap.md) · [开发规范](AGENTS.md)
