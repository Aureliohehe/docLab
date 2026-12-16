# Noema · 智能阅读与知识空间

**让阅读成为思考。** Read deeply. Think clearly.

Noema is an Intelligent Reading & Thinking Space. Noema 将 PDF 阅读、原文检索与笔记整理放进同一个研究空间。接入兼容模型后，可在阅读时流式问答、总结、解释或翻译选区。工具提供页面处理、格式转换和 OCR。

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

本机直接启动时，Noema 从数据目录加载工作区。刷新、重启服务或更换浏览器，都可访问同一个资料库。升级旧数据时，首次启动会选中最近有文档、笔记或任务活动的工作区，并将选择保存在数据库中。其他工作区仍保存在原数据目录，可按[部署文档](docs/deployment.md)切换。

## 演示流程

1. 上传一份包含目录和文本的 PDF。在资料库创建文件夹，编辑文档标签并收藏。
2. 打开文档，点击目录、输入页码，或在左侧搜索正文。从搜索结果定位到页。
3. 从阅读器打开「提取页面」。输入 `1-2`，提交并下载产物。拆分时用 `1-2,3` 生成两个独立文件，合并时可以调整源文件顺序。
4. 刷新「活动」检查处理结果与下载链接。初次打开工作区时，首页显示真实空状态。

需要本地生成一份三页、带目录的演示 PDF 时，可在 `backend/` 运行：

```bash
uv run python tests/pdf_fixture.py /tmp/doclab-demo.pdf "Noema Course Research"
```

## 自动领域调研

在「研究」输入领域名称并授权检索。标准调研将学术记录整理成阅读集合，并在笔记空间生成领域导读。用户可选择自动获取开放 PDF 并导入资料库，也可在结果中逐篇下载到电脑。可预览和修改检索词、配置预算、开启本地索引，以及调整论文分类和阅读优先级。 [研究工作流、数据源与验收](docs/research-discovery.md)

研究项目长期维护论文集合、阅读状态和关联笔记。可针对同一项目追新、补录已知论文、扩展研究方向或从核心论文追查引文。每轮独立保留进度、预算、成果变化和原有手动调整。 [项目使用与质量评测](docs/research-phase-2.md)

## 研究助手与模型配置

打开 PDF 后点击阅读器工具栏的「研究助手」，选择「建立索引」。索引生成后，可在当前页或整份文档查找原文。检索通过本地稀疏词项向量匹配中英文，无需模型服务。点击检索结果的页码即可跳页。

在「偏好设置 → AI 模型服务」选择「DeepSeek 官方」，填写 API Key，点击「测试连接」，成功后点击「保存配置」。预设使用 `https://api.deepseek.com` 和 `deepseek-flash`。使用其他 OpenAI 兼容模型时，选择「自定义接口」并填写接口基址、模型 ID 和所需的 API Key。接口基址应保留服务前缀（例如 `/v1`），Noema 会拼接 `/chat/completions`。测试只发送固定测试短句。工作区分别保存自己的模型配置，密钥在服务端加密保存，页面只显示是否已保存。更换接口地址时需输入该地址对应的密钥。

工作区可以连接公网 HTTPS 接口。使用本机模型、内网模型或采用特殊 DNS 转发的部署时，由服务管理员设置 `DOCLAB_AI_ALLOWED_BASE_URLS`，以英文逗号分隔预先授权的完整接口基址。现有 `DOCLAB_AI_BASE_URL`、`DOCLAB_AI_MODEL` 和 `DOCLAB_AI_API_KEY` 仍可提供部署默认模型。工作区保存自己的配置后使用该配置，也可单独停用模型服务。

界面显示目标服务地址。确认后，提问发送问题和最多 8 个检索片段，续问时附带同一范围内最近两轮问答。总结最多发送 12 个片段，长文档均匀抽样并显示覆盖范围。选区解释和翻译仅发送经索引校验的本页选区，最多 500 个字符。生成完成的回答及引用写入 SQLite，可在「会话历史」回放。

## 笔记与 OCR

- 在回答下点击「保存为笔记」，把回答和可跳页的引用保存为 Markdown。也可独立创建笔记，选择关联文档，并实时预览或导出 `.md`。删除原件时，已保存的笔记正文会保留。
- 在研究助手选择「OCR 识别扫描页」，用 Tesseract 为缺少文本的页面识别正文，并将结果加入索引。一次最多识别 20 页，可从活动下载 OCR 文本。
- 工具可将 PDF 转为 TXT、按页分节的 Markdown，或将单页导出为 PNG。PNG 依赖 Poppler，OCR 还需要 Tesseract 和语言包。未安装时，界面会显示相应能力状态。

Ubuntu 或 Debian 可安装这些可选依赖，并重启后端。在「偏好设置」中选择已安装的 OCR 语言。

```bash
sudo apt install poppler-utils tesseract-ocr tesseract-ocr-eng tesseract-ocr-chi-sim
```

## 存储与限制

- 数据默认存放在 `backend/data/`，也可用 `DOCLAB_DATA_DIR` 指定绝对路径。SQLite、原件和产物都保存在这个目录内。
- 现阶段面向本地单进程使用。原生部署的资料库、笔记和调研记录随数据目录保留。容器镜像沿用浏览器工作区模式，使用 HttpOnly Cookie 识别工作区。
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
