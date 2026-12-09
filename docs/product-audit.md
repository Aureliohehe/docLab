# DocLab v0.2.0 产品成熟度审计

2026-12-09 · 基线 `d25c222`（v0.1.0）

本轮在隔离的临时数据目录启动 Uvicorn，由 FastAPI 同源提供实际的 Vue 生产构建、PDF.js 和 API。使用测试生成的 PDF，以及本机运行的 Chat Completions 测试服务。审计覆盖前后端源码、测试、迁移、部署和备份配置。下方保留基线发现和后续修复记录。

## 成熟度评估

| 领域 | 核对结果 |
| --- | --- |
| 核心流程 | 通过浏览器完成上传、目录与文本导航、索引、原文检索、流式问答、引用跳页、会话回放、笔记和产物下载。独立 API 验证用 pypdf 重新打开下载产物并核对正文。 [浏览器用例](../frontend/tests/workspace.spec.ts) |
| 界面与无障碍 | 审阅了实际渲染的首页、文档库及带助手面板的阅读器。首页和文档库展示真实条目，阅读器区分目录缺失、渲染及索引状态。窄屏导航、键盘搜索和主要页面 axe 检查通过。适合先解决阅读中断和当前文档不可用的操作入口。 [阅读器](../frontend/src/views/Reader.vue) · [浏览器用例](../frontend/tests/workspace.spec.ts) |
| 架构与维护性 | Vue 负责交互，FastAPI 按业务拆分路由，SQLite 记录归属和任务状态，PDF 子进程执行解析和转换。工作区、任务轮询和模型适配已有可复用入口。阅读器同时承担渲染、搜索及面板状态，后续改动应按交互单独测试。 [前端轮询](../frontend/src/taskPolling.ts) · [后端任务服务](../backend/doclab/service.py) |
| 文件安全与模型隐私 | 自动化覆盖工作区隔离、错误来源、无效 PDF、上传体积和页数限制。源码核对原件和产物使用 UUID 与独立目录，查询校验归属，处理子进程限制资源。AI 校验模型目标和文档范围，密钥留在后端，文档片段放在请求数据中，回答在 Vue 中按文本渲染。Markdown 预览关闭原始 HTML 和图片。 [文件接口](../backend/doclab/documents.py) · [请求限制](../backend/doclab/main.py) · [模型适配](../backend/doclab/model_client.py) · [笔记预览](../frontend/src/views/Notes.vue) |
| 任务与数据 | 自动化覆盖八个活动任务时的拒绝、释放后恢复，以及启动后将遗留运行状态标为失败。扩展样本运行中 SQLite `quick_check` 返回 `ok`，外键检查无记录，五份原件和三份产物与磁盘文件一一对应，正常任务结束后暂存目录为空。重启后核对同一工作区的笔记与产物。 [任务与恢复测试](../backend/tests/test_workspace.py) · [队列与备份测试](../backend/tests/test_release.py) |
| 检索与引用 | 精确关键词及指定页命中预期页，零词项重合时不调用模型。引用编号从本轮证据映射，已验证可导航到原页。同义改写及证据不足场景有明确缺口。 [检索实现](../backend/doclab/retrieval.py) · [引用检查](../backend/doclab/assistant.py) |
| 部署与性能 | 原生生产模式、空库升级至 Alembic `0003`、离线备份和恢复回归通过。完成三档文本样本、约 34.8 MiB 位图 PDF 及单页英语 OCR 测量。当前 WSL 实例无法连接 Docker Engine，Compose 验收来自上一版发布记录。 [性能基线](performance.md) · [上一版部署验证](verification.md) |

## 已确认问题

P0 代表发布阻塞，P1 代表关键流程问题，P2 代表一般改进。本轮未确认 P0，见下方待验证范围。

| 优先级 | 发现及验证方法 | 影响与修复方向 |
| --- | --- | --- |
| P1 | 启动会把遗留任务标记为失败，模拟中断遗留的暂存文件仍保留。验证时停止隔离实例，在其 `staging` 目录放置测试标记，重启后标记仍在。 [服务启动与任务清理](../backend/doclab/service.py#L55) | 生产进程异常中断可能积累中间文件。基于目录锁，在启动时安全清理服务拥有的暂存内容，增加启动恢复回归。文件移动与数据库提交之间的硬中断另做故障注入。 |
| P1 | 普通阅读链接在第 3 页刷新后回到第 1 页。显式 `?page=3` 链接仍打开第 3 页。 [阅读器初始化](../frontend/src/views/Reader.vue#L247) | 长文档难以继续阅读。按文档与工作区保存最近页码，显式引用页保持优先，并验证跨文档切换与失效页码。 |
| P1 | 文档含 `voltage`，没有质保信息。查询 `voltage warranty duration` 返回八个片段，并触发一次测试模型调用。有第 3 页证据的 `When did they accept the timetable?` 查询无结果。 [排序和命中条件](../backend/doclab/retrieval.py#L46) · [模型调用条件](../backend/doclab/assistant.py#L184) | 词面命中会扩大无答案请求的模型调用范围，同义改写可能漏检。先冻结标注样本，分别评价证据命中、引用支持度和拒答，再比较检索改进。测试模型响应无法用来推断真实模型的回答忠实度。 |
| P2 | 在 500 页测试文档里，OCR 按钮可用，同时面板提示最多 20 页。对同一文档提交 OCR 得到 `422 ocr_too_large`。 [助手按钮](../frontend/src/components/DocumentAssistant.vue#L241) · [OCR 校验](../backend/doclab/assistant.py#L77) | 已知超限时可在操作前显示明确提示，并提供已有的拆分页入口。继续保留服务端校验。 |

## 潜在风险与待验证项

- **任务恢复。** 现行流程通过重新提交恢复，普通 PDF 任务缺少取消、尝试次数和重复提交识别。审计已覆盖既有队列上限和正常失败恢复。下一轮优先验证硬中断时的暂存、原件、产物与数据库状态，以及产物写入失败时的回滚。 [任务提交](../backend/doclab/tasks.py#L34) · [文件提交](../backend/doclab/documents.py#L69) · [产物提交](../backend/doclab/service.py#L124)
- **模型和外部输入。** 现有测试覆盖确认、错误目标、断流和引用编号。真实模型的提示注入抵抗、证据忠实度、上游 429 和超时体验仍待独立验证。此次未重新发送样本到外部服务。 [模型测试](../backend/tests/test_assistant.py) · [模型错误处理](../backend/doclab/model_client.py#L115)
- **设备和部署。** 本轮仅运行 Chromium 和原生生产模式。Firefox、WebKit、中文 OCR、容器重建、旧数据升级及多工作区持续负载留待扩展验证。人工界面检查覆盖浅色桌面，窄屏和键盘结论来自现有自动化。 [浏览器配置](../frontend/playwright.config.ts) · [部署说明](deployment.md)
- **阅读增强。** 当前引用定位到页，证据卡可查看片段。精确定位到句子、PDF 高亮、批注和自建书签可在最近页码和引用改进验证后确定首版范围。 [引用操作](../frontend/src/components/DocumentAssistant.vue#L306)

## 首批修复

- 后端在持有数据目录锁时清理命名符合服务规则的暂存上传和任务目录。重启测试同时核对遗留任务状态、原件、已完成产物，以及无关文件和符号链接。 [重启回归](../backend/tests/test_workspace.py)
- 在当前浏览器按文档保存最近阅读页。浏览器回归覆盖刷新、重新打开和笔记引用页优先。 [阅读回归](../frontend/tests/workspace.spec.ts)
- OCR 超限时在助手面板链接到已预选原件的拆分页。API 与浏览器测试分别覆盖页数上限和超过上限一页的情况。 [OCR 边界测试](../backend/tests/test_knowledge_tools.py) · [助手入口测试](../frontend/tests/workspace.spec.ts)

修复后重新运行全套验证，后端 27 项通过，前端类型检查与生产构建通过，Chromium 同源生产模式 6 项通过。

## 基线测试结果与开发顺序

- 后端 26 项通过，覆盖上传、权限、任务、索引、OCR、流式输出、历史、笔记和备份恢复。
- 前端 `vue-tsc --noEmit` 和 Vite 生产构建通过。
- 同源生产模式下 Chromium 134 的 5 项 Playwright 用例全部通过，包含窄屏、键盘和主要页面无障碍检查。
- 接下来扩充单文档检索评估样本，为 v0.3.0 的联合检索决策提供依据。 [产品路线图](roadmap.md)
