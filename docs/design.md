# Noema 需求分析与系统设计

## 选题与使用场景

Noema 面向需要阅读课程材料、论文或项目文档的学生，也适合经常整理 PDF 的个人用户。选题将 Vue 组件化、REST API、关系数据库和异步任务结合在一条可演示的流程中。用户把文档导入工作区，按课程或主题归档，在浏览器查看正文，再按需生成并下载新的 PDF。阅读时也可检索原文，或向已配置的模型提问并从回答跳回原文。

| 使用场景 | 第一阶段验收标准 |
| --- | --- |
| 从浏览器导入资料 | 上传真实 PDF 后可看到名称、页数、大小与上传时间。非 PDF、加密文件和超限文件返回清晰错误 |
| 整理课程文档 | 可创建分类文件夹、移动文档、重命名、编辑标签、搜索、筛选、收藏、下载和删除 |
| 阅读论文 | 可打开 PDF、按页翻阅、输入页码、调整缩放、访问内置目录、搜索可提取文本并跳到结果页 |
| 整理需提交的附件 | 可改变合并顺序、按范围拆分、旋转指定页、按输入顺序提取页并下载，原件仍可下载 |
| 跟踪处理结果 | 显示排队、处理中、完成和失败。刷新后可查看近期记录，服务中断的任务可重新提交 |

原生部署从本地 SQLite 读取数据目录选中的工作区，服务端按该工作区校验资源归属。浏览器部署模式通过 Cookie 隔离工作区。阅读器的文内搜索依赖 PDF 文本层。扫描件可经 OCR 建立索引，再用研究助手检索。账号登录和跨设备共享属于后续阶段。

非功能要求包括键盘可访问、窄屏可导航、明确的加载及错误反馈、上传与处理限额，以及本地文件隔离。第一阶段目标是单机课程演示和日常个人使用，性能和多浏览器兼容性按实测环境记录。

## 系统架构

```mermaid
flowchart LR
    UI["Vue 3 · 工作台、资料库、阅读器、工具、记录"]
    Reader["PDF.js · Web Worker"]
    API["FastAPI · Workspace / Documents / Tasks"]
    DB[("SQLite · SQLAlchemy / Alembic")]
    Local[("本地文件 · 原件 / 产物 / 暂存")]
    Queue["单进程任务调度 · 状态持久化"]
    Worker["pypdf 子进程 · 独立资源限制"]
    UI <-->|"同源 HTTP / JSON"| API
    UI --> Reader
    API -->|"用户确认后 · SSE"| Model["OpenAI 兼容模型服务"]
    Reader <-->|"PDF 字节范围请求"| API
    API --> DB
    API --> Local
    API --> Queue
    Queue --> DB
    Queue --> Worker
    Worker --> Local
```

Vue Router 负责导航，Pinia 持有文档、文件夹和任务列表。Naive UI 提供对话框、反馈和进度控件，Tailwind CSS 与 CSS 设计令牌维护主题和响应式布局。阅读器只渲染当前页，离开页面时取消 PDF.js 渲染并销毁 Worker。PDF 文内搜索提取页面文本，在侧栏显示摘要并定位到页。

后端为前后端分离的模块化单体。FastAPI 负责文件接口、请求校验和业务错误，SQLAlchemy 负责元数据事务，Alembic 管理 SQLite 版本。文件名用于展示与下载。存储路径仅使用服务端生成的 UUID。单个 API 进程对数据目录持锁，队列限制为最多八个活动任务，由一条后台工作线程调度。PDF 校验与处理在受内存、CPU、文件大小和墙钟时间限制的子进程中执行。队列保存状态和参数。服务异常退出后，遗留的排队或运行任务标记为失败。

```mermaid
flowchart TD
    A["选择已导入的原件"] --> B["配置范围、顺序或角度"]
    B --> C["验证归属、范围和限额"]
    C --> D["保存任务 · 排队"]
    D --> E["后台处理 · 运行中"]
    E --> F{"生成文件"}
    F -->|成功| G["保存产物并更新任务状态"]
    F -->|失败| H["记录用户可读的失败原因"]
    G --> I["前端轮询并提供下载"]
    H --> I
```

| 层级 | 技术 | 用途 |
| --- | --- | --- |
| 前端 | Vue 3、TypeScript 5、Vite 8、Pinia 3、Vue Router 5 | 路由、状态及项目构建 |
| 界面 | Naive UI 2、Tailwind CSS 4、CSS 自定义属性 | 对话框、进度反馈、主题和响应式布局 |
| 阅读 | PDF.js 5 | 文档渲染、目录解析、文本提取 |
| 后端 | Python 3.12、FastAPI、Pydantic 2、pypdf 7 | 接口校验、PDF 检查和处理 |
| 数据 | SQLite、SQLAlchemy 2、Alembic 1 | 应用数据、事务与迁移 |
| 验证 | Pytest、Playwright | API、处理产物、浏览器端到端验证 |

精确的依赖版本以 `uv.lock` 和 `package-lock.json` 为准。PDF.js 采用 Apache-2.0，pypdf 采用 BSD-3-Clause。Poppler 与 Tesseract 作为可选的系统命令调用。 [PDF.js](https://github.com/mozilla/pdf.js) · [pypdf](https://github.com/py-pdf/pypdf) · [Poppler 命令文档](https://manpages.debian.org/bookworm/poppler-utils/pdftoppm.1.en.html) · [Tesseract 命令文档](https://tesseract-ocr.github.io/tessdoc/Command-Line-Usage.html)

## 数据库设计

```mermaid
erDiagram
    WORKSPACES ||--o{ FOLDERS : owns
    WORKSPACES ||--o{ TAGS : owns
    WORKSPACES ||--o{ DOCUMENTS : owns
    WORKSPACES ||--o{ TASKS : owns
    FOLDERS o|--o{ DOCUMENTS : classifies
    DOCUMENTS ||--o{ DOCUMENT_TAGS : links
    DOCUMENTS ||--o| DOCUMENT_INDEXES : indexes
    DOCUMENTS ||--o{ DOCUMENT_CHUNKS : contains
    TASKS ||--o| DOCUMENT_INDEXES : updates
    TAGS ||--o{ DOCUMENT_TAGS : links
    TASKS ||--o{ ARTIFACTS : produces
    DOCUMENTS ||--o{ CONVERSATIONS : groups
    CONVERSATIONS ||--o{ ANSWERS : records
    WORKSPACES ||--o{ NOTES : owns
    DOCUMENTS o|--o{ NOTES : relates
    ANSWERS o|--o| NOTES : exports
    WORKSPACES ||--o| WORKSPACE_SETTINGS : prefers
```

| 表 | 主要字段及约束 |
| --- | --- |
| `workspaces` | `id` 存储工作区令牌的 SHA-256 哈希。明文令牌保留在 HttpOnly Cookie |
| `documents` | UUID、工作区、可空文件夹外键、文件名、字节数、页数、收藏状态、UTC 上传时间 |
| `folders` | UUID、工作区和名称，工作区内名称唯一 |
| `tags` | UUID、工作区和名称，工作区内名称唯一 |
| `document_tags` | 文档与标签联合主键，文档删除时级联删除关联 |
| `tasks` | UUID、工作区、操作、输入 UUID 与页码参数、状态、错误、UTC 创建时间 |
| `artifacts` | UUID、任务外键、产物文件名、字节数、产物顺序，任务内序号唯一 |
| `document_indexes` | 文档主键、最近索引任务、最近成功建立索引的时间、方式与片段数 |
| `document_chunks` | UUID、文档外键、原文页码、页内序号、正文和本地稀疏向量，删除文档时级联删除 |
| `conversations` | 文档外键、会话标题、更新时间 |
| `answers` | 会话外键、输入和范围、覆盖数量、正文与校验后的引用快照 |
| `notes` | 工作区外键、可空的文档与回答外键、标题、Markdown 和更新时间 |
| `workspace_settings` | 工作区主键和 OCR 语言偏好 |

文档与任务按工作区和创建时间建立组合索引。任务参数记录提交时的文档 ID 与页码顺序。正在执行的任务阻止删除源文档，完成后产物独立于原件保留。删除文档会删除其索引和会话，关联笔记保留正文并解除对应关联。多账号阶段新增 `users` 并关联工作区。模型接入由服务端环境管理。

## 源码目录

```text
AGENTS.md                     开发规则
docs/design.md                需求、架构、数据库与接口
docs/roadmap.md               分阶段计划与验收
backend/
  doclab/
    main.py                   应用、生命周期、API 防护与错误响应
    db.py / models.py         SQLAlchemy 数据模型
    dependencies.py           请求会话和归属校验
    documents.py / tasks.py   文档及任务 API
    schemas.py                请求模型
    service.py / pdf_worker.py  队列、页码范围与 PDF 子进程
    assistant.py / retrieval.py / model_client.py  索引、检索与模型流式输出
  migrations/                 Alembic 迁移
  tests/                      单元及 API 测试、真实测试 PDF 生成
frontend/
  src/
    api.ts / store.ts         API 客户端与工作区状态
    components/              上传和共享状态组件
    views/                   工作台、资料库、阅读器、工具及记录
    style.css                布局和主题令牌
  tests/                     浏览器端到端测试
```

## 核心 REST API

以下路径均以 `/api` 为前缀。成功 JSON 返回 `{"data": ...}`，错误返回 `{"error": {"code": "...", "message": "..."}}`。删除成功返回 204。下载按产物类型返回 PDF、PNG、TXT 或 Markdown。

| 方法与路径 | 用途 |
| --- | --- |
| `GET /health` | 服务探测 |
| `POST /workspace` | 建立或恢复当前浏览器的工作区 |
| `GET /documents` | 查询文档，支持 `q`、`folder`、`tag`、`favorite` |
| `POST /documents` | multipart 表单上传，字段为 `file`，成功返回 201 |
| `GET /documents/{id}` | 文档详情 |
| `PATCH /documents/{id}` | 可更新 `name`、`folder_id`、`tags`、`favorite`。空文件夹 ID 使用 `null` |
| `DELETE /documents/{id}` | 删除文档，当前任务占用时返回 409 |
| `GET /documents/{id}/file` | 在线预览，支持 Range。加 `download=true` 下载 |
| `GET /folders` / `POST /folders` | 文件夹列表与创建，创建时提供 `name` |
| `GET /tasks` | 最近 100 条任务 |
| `POST /tasks` | 提交操作，输入 `operation`、保序的 `documents`、`ranges` 与可选 `angle`，返回 202 |
| `GET /tasks/{id}` | 查询进度状态和产物 |
| `GET /artifacts/{id}/file` | 下载当前工作区的处理产物 |
| `GET /assistant/config` | 返回模型是否可用和目标服务地址 |
| `GET /documents/{id}/index` | 查询索引状态、失败原因和片段计数 |
| `POST /documents/{id}/index` | 建立或重建索引，`method=ocr` 在扫描页识别文字，返回 202 |
| `POST /documents/{id}/evidence` | 本地原文检索，接收 `question`、可选 `page` 和 `mode` |
| `POST /documents/{id}/analysis` | 校验 `consent_destination`，经 SSE 推送回答、引用及已保存回答 ID |
| `GET /documents/{id}/conversations` | 最近会话列表 |
| `GET /documents/{id}/conversations/{conversation_id}` | 回放回答和引用 |
| `GET /notes` / `POST /notes` | 列出或创建笔记 |
| `GET` / `PATCH` / `DELETE /notes/{id}` | 读取、编辑或删除指定笔记 |
| `POST /notes/from-answer/{id}` | 保存回答及原文链接。重复请求返回同一回答生成的笔记 |
| `GET /settings` / `PATCH /settings` | 查看运行能力与模型状态、保存 OCR 语言偏好 |

处理错误使用 422，队列满使用 429，PDF 操作繁忙使用 503。服务端根据 Cookie 验证归属，跨工作区资源返回 404。修改请求检查同源。上传限制 40 MB、500 页，合并最多 10 份、总体最多 80 MB 和 500 页。拆分一次最多生成 20 份文件。产物总大小限制为 120 MB。

## AI 分析与原文引用

索引任务复用 PDF 子进程及持久化队列，先提取各页正文，再按最多 850 字符切块，相邻片段重叠 110 字符。每个片段记录文档 ID、从 1 开始的页码、页内序号、正文和稀疏词项向量。扫描件无文本时给出 OCR 提示。单份正文超出 60 万字符时提示先拆分文档。重建成功后以事务替换旧索引，失败时可继续使用之前成功建立的索引。

请求先校验工作区、文档与页码，再用中英文稀疏词项及词频权重计算相关性。提问最多选择八段，总结最多选择十二段，长文档在整个所选范围内均匀抽样。纯检索无需配置模型。AI 请求须附带用户确认的服务地址，服务端校验后才会发送问题和片段。文档内容按数据处理，模型请求没有工具、命令执行或任意文件访问能力。

流式解析器暂存被拆到多个增量里的引用编号，过滤不属于本轮检索集合的编号，并从 SQLite 片段读取页码和证据。正文与确认后的引用经独立 SSE 事件发送。生成完整后一次提交会话与回答，原文引用作为快照随回答保存，支持索引重建后的历史回放。续问只附带同一页码范围内最近两轮问答。选区解释和翻译先校验选区与本页索引匹配。

OCR 和格式转换复用后台队列。Poppler 将扫描页逐页渲染为受尺寸限制的图片，Tesseract 只识别缺少可提取文本的页面。成果包含可检索索引及 TXT，转换产物与原件分开存储。Markdown 预览使用关闭原始 HTML 和图片规则的解析器。
