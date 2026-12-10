# Noema 品牌迁移与体验升级

> 让阅读成为思考。
> Read deeply. Think clearly.

Noema 是面向深度阅读、知识理解与个人研究的智能阅读与知识空间（Intelligent Reading & Thinking Space）。

## 审查与迁移

前端使用 Vue 3、Vue Router、Pinia、Naive UI、Tailwind 4 和 CSS 语义变量。PDF.js 负责阅读与封面，Markdown-it 与 KaTeX 负责文本和公式。此次审查覆盖七个主路由、工具子页、任务详情、模型设置和研究助手。主要问题是版式中分别维护了桌面和移动品牌入口，首页主图采用裁切填充，PDF 封面加载与失败共用图标，窄目录允许横向滚动，阅读器适应宽度时会先清空可见画布。

可见品牌迁移到 Noema。侧栏依次为首页、资料库、笔记、工具、活动，偏好设置位于底部。浏览器标题、图标、页面描述、服务错误、关于页、新建的 AI 笔记来源及使用文档已改用新名称。项目目前没有 PWA Manifest 或单独的国际化词库，界面文案来自 Vue 组件。

沿用路由、API 响应结构、SQLite 文件与数据目录、Cookie、浏览器存储键、`DOCLAB_*` 环境变量和 Compose 卷。现有笔记正文、模型密钥和索引沿用原数据。GitHub 项目地址及 Python 包仍使用既有路径。Chromium 回归用例写入旧版阅读位置键，验证 Noema 会恢复第 2 页，并将实际第 2 页用于首页预览。

## 品牌资产与视觉系统

| 资产 | 使用方式 |
| --- | --- |
| [Noema 图形标](../frontend/public/noema.svg) | 折纸与连续思考轨迹组成抽象 N。复用为 Favicon、导航独立标和应用小图标。 |
| [BrandLogo](../frontend/src/components/BrandLogo.vue) | 扩展导航使用完整字标，折叠和移动导航使用图形。深色主题给图形补足边缘对比，组件提供单色变体。 |
| `import.webp`、`import-small.webp` | 保留原有森林绿导入场景，以 960 和 520 两档响应式加载。保留纸张、夹片和底座，淡化图片边缘。 |
| `understand.webp`、`index.webp`、`scan.webp`、`notes.webp` | 复用至探索入口、资料库空状态和研究助手欢迎态。透明插画原始尺寸为 192 × 192。 |
| `merge.webp`、`split.webp`、`rotate.webp`、`extract.webp`、`convert.webp` | 复用为工具配图，工具图组同时复用文本、扫描主题资产，按实际动作匹配。 |
| PDF 封面 | PDF.js 实际页面渲染，首页优先展示最近阅读页，资料库展示首页。 |

语义层级由 `surface`、`panel`、`panel-raised`、`panel-float` 和模态阴影承载。浅色使用 `#F2F3EF` 画布、`#E9EDE7` 导航、`#FDFCF8` 纸面和 `#172820` 正文。深色使用独立的近黑画布、暖绿灰内容面和浅墨色文字。翡翠绿贯穿选择、焦点和主要操作。字标固定单行，章标题、长文件名和辅助信息分别使用适合其场景的字号与截断。沿用压缩 WebP，新增的静态品牌文件只有图形标。

## 各空间的改动

| 空间 | 实现 |
| --- | --- |
| 首页 | 紧凑品牌主视觉、导入与资料库双入口，保留拖拽和真实导入限制。继续阅读前移，有两份文档时均衡排列，卡片显示真实封面、阅读位置、访问时间和索引状态。探索入口放大插画，常用工具与活动保持紧凑。 |
| 资料库 | 保留全高导航、选中、批量管理和切换网格。纸面预览与主题整合，封面加载占位、失败图标和成功预览分开，长文件名使用完整标题。 |
| 工具与活动 | 放大七项工具插画，页面管理与格式转换继续使用既有工作空间。活动详情抽屉使用浮层表面，任务进度与产物由后端提供。 |
| 笔记 | 延续纸面编辑与三种视图，调整引用卡排版，保留已有摘录定位、来源和自动保存链路，以及此前修复的 Markdown 编辑区焦点样式。 |
| 偏好设置 | 更新关于信息和模型帮助入口，主题预览与导航同步。工作区独立模型配置、连接测试、密钥加密和授权流程沿用既有逻辑。 |
| 阅读空间 | 搜索区可用宽度由网格约束，目录保留竖向滚动，缩进与完整标题提示兼顾窄栏。实际 PDF 目录来自原文节点，原文标题标记为无需浏览器翻译。缩放与面板调整通过完整帧替换画布，保留同页滚动比例。 |
| 研究助手 | 与 Noema 共用图形标。对话后收起欢迎插画，底部保留输入、检索范围、真实目标和发送授权。补充复制回答反馈，流式期间仅跟随接近回答底部的滚动位置。悬浮与停靠沿用同一个助手实例，保留当前会话和输入内容。 |

## 动效与性能

动效使用 `80 / 120 / 200 / 300 ms` 四档时长，配合标准、减速和双向缓动。按钮压下使用 80 ms 档，路由切换、任务抽屉、助手、工具排序和拖拽继续采用共享动效。侧栏布局过渡限制于非阅读路由，支持减少动态效果。新增实现使用 CSS 与浏览器 API。

PDF 封面继续在可视区域附近触发，使用双路渲染队列、取消与超时，缓存按文档和页码区分。阅读器的同页缩放先在脱离 DOM 的画布渲染，再替换可见帧。目标页面、尺寸与像素比相同时复用现有帧。Chromium 逐帧回归用例在悬浮切换时检查 PDF 内容保持可见。

通过 Chromium CDP 测量折叠和展开导航，再进入工具页的单次操作，观察到 38 次布局、56 次样式计算，累计布局约 24.6 ms、脚本约 2.6 ms、主线程任务约 101.3 ms。上一轮对应记录约 20.1 ms 布局、86.5 ms 主线程。两次是各自环境中的单次样本，不能据此判断整体速度变化。

## 主要修改入口

- [App.vue](../frontend/src/App.vue)、[BrandLogo.vue](../frontend/src/components/BrandLogo.vue)、[index.html](../frontend/index.html)、[theme.ts](../frontend/src/theme.ts)
- [design.css](../frontend/src/design.css)、[style.css](../frontend/src/style.css)、[motion.css](../frontend/src/motion.css)
- [Home.vue](../frontend/src/views/Home.vue)、[workbench.css](../frontend/src/workbench.css)、[DocumentCover.vue](../frontend/src/components/DocumentCover.vue)、[pdf.ts](../frontend/src/pdf.ts)
- [Reader.vue](../frontend/src/views/Reader.vue)、[reader.css](../frontend/src/reader.css)、[DocumentAssistant.vue](../frontend/src/components/DocumentAssistant.vue)
- [workspace.spec.ts](../frontend/tests/workspace.spec.ts)、[README](../README.md)、[部署文档](deployment.md)

## 验证与验收

- Chromium 生产模式分组运行 21 项用例并通过，覆盖资料库、批量选择与弹窗、可视化工具、OCR 文本预览、任务产物、键盘与 axe 自动可访问性检查、笔记保存与 PDF 引用，以及模型连接、授权、回答和会话回放。
- 独立浏览器检查使用本地生成的 40 页 PDF。1280 × 720、1440 × 900、1920 × 1080 与 2560 × 1440 的浅色和深色均检查七个主路由。还验证了 390px 深色窄屏、长文件名、真实封面、无模型使用原文检索、悬浮与停靠保留输入、空状态、长双语章节、PDF 加载失败恢复及检索失败后重试。健康流程采集到零未捕获异常及零控制台错误。
- 后端 pytest 44 项通过，Vue 类型检查、Vite 生产构建和 `git diff --check` 通过。项目没有 Lint 脚本。
- 截图包包括上一轮真实运行截图，以及本轮浅色、深色、多窗口首页、各主页面和悬浮检索的真实运行截图。截图使用测试生成的 PDF，没有使用用户文件。

人工验收可沿用原访问地址和浏览器配置，抽查旧 PDF、笔记、阅读位置与现有模型，然后用真实长论文复核缩放、选区、引用及悬浮切换。浏览器验证使用本机 Chromium，Firefox、WebKit、第三方翻译扩展、实际外部模型服务及低性能设备的长时间表现仍待覆盖。本轮复用现有合格的位图素材。

研究助手沿用现有失败重试和会话回放。已成功回答的单独重新生成入口尚未加入，需先确定新回答与已有历史记录的关系。收起和关闭复用同一会话保留逻辑。原生文件操作菜单具有进入反馈，关闭由浏览器的原生交互处理。
