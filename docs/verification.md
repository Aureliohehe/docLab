# 发布验证与答辩演练

## 验证记录

测试环境为 Ubuntu 20.04 WSL、Python 3.12、Node.js 24 和 Docker Engine 29.1.3。自动化回归使用本地 Chat Completions 测试服务。真实模型验收另外使用 DeepSeek 和专门生成的 PDF。

| 项目 | 验证结果 |
| --- | --- |
| 后端 | 26 项 Pytest 通过，包括原件隔离、PDF 操作、OCR、SSE、索引重建、历史与笔记 |
| 跨浏览器 | Chromium 134、Firefox 132、WebKit 18.2 上各 5 项通过。Firefox 和 WebKit 使用适配 Ubuntu 20.04 的 Playwright 1.49.1 运行同一组测试 |
| 无障碍 | 三个引擎的键盘跳转和搜索通过，首页、文档库、笔记和设置页的 axe-core WCAG A/AA 标签扫描无违规 |
| 资源限制 | 验证了超大请求 413、501 页 PDF 拒绝、8 个活动任务后的 429，以及释放队列后继续完成处理 |
| 数据恢复 | 备份拒绝正在运行的实例，离线备份恢复后可核对原件、任务产物与 Markdown 笔记 |
| 部署 | Docker Compose 从空数据卷构建并启动通过。浏览器可上传 PDF、渲染正文和按目录跳页。容器强制重建后，原件、OCR 索引、Markdown 笔记和下载产物可继续访问 |
| OCR | Docker 镜像含英语、简体中文和中英文混合选项。混排扫描样例通过识别和检索，另一个短扫描样例出现单字误识别 |
| 真实模型 | DeepSeek `deepseek-flash` 完成整份文档问答、指定页问答和选区翻译。双页引用定位正确，无匹配证据时不调用模型。浏览器回放回答后成功保存笔记并下载对应页 |

浏览器与无障碍结果仅覆盖上述测试流程和页面。队列测试通过控制首个任务执行时机来验证限流，未进行多人并发容量测量。 [Playwright 浏览器说明](https://playwright.dev/docs/browsers) · [自动无障碍测试说明](https://playwright.dev/docs/accessibility-testing)

## 答辩演练

1. 上传一份有目录和文本的三页 PDF，从文档库打开并建立索引。
2. 在第二页提问，从 SSE 回答点击引用，确认页码回到对应原文。
3. 将回答保存为 Markdown 笔记。刷新后核对正文，再点击笔记引用返回对应页面。
4. 提取该页并下载 PDF，在任务记录核对状态和产物。
5. 对照截图和实测表说明数据如何在 Vue、FastAPI、处理队列和 SQLite 之间流动。

本轮先用测试模型演练完整流程，再用实际 DeepSeek 回答验证引用、笔记重开和下载。整份文档问题返回校准码 `AURORA-714`，引用第 2 页。指定页问题返回 `Tuesday`，引用第 3 页。第 2 页选区翻译保留了校准码和对应引用。课程报告、截图和设计图保存在本地 `report/`。 [DeepSeek API 文档](https://api-docs.deepseek.com/api/create-chat-completion/)
