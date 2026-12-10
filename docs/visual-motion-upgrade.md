# DocLab 视觉与动效升级

## 审查与实施

上一轮已建立统一的页面布局和基础主题。此次审查发现，工作台的导入区、智能文档区与最近文档主要依赖同一种背景和边线，品牌色集中在小按钮与线性图标。全站共享一种弱阴影，浮层与内容面的深度差别小。已有的真实 PDF 封面按可视区域加载，但生成工作排在单一队列。动效主要由组件库管理，页面、侧栏、排序和助手模式切换缺少共用节奏。

实施以工作台品牌主视觉为核心，将同系列的小幅插画分配给有明确含义的入口。其余页面通过纸张色、表面分层、选择反馈和有限动效建立区分。沿用已有页面、控件与 PDF 数据来源。

## 品牌与表面

- 品牌色阶覆盖森林绿 `#082F27`、深翡翠 `#104A3A`、主色 `#166C55`、亮翡翠 `#269478` 和柔绿 `#79C8AA`。象牙纸色 `#F7F4ED` 用于导入操作和纸张质感。
- 画布、内容面、抬升面、浮层和模态层分别使用语义令牌。PDF 保留自身纸张颜色。深色主题定义独立的纸张、抬升和浮层配色。
- 纹理来自生成插画中的棉纸材质。阅读和写作区域主要使用色调和阴影，避免额外的背景纹理下载及滤镜开销。
- 主题和阴影定义在 [design.css](../frontend/src/design.css)，工作台样式在 [workbench.css](../frontend/src/workbench.css)。

## 资产清单和使用规范

素材由内置 ImageGen 工具生成。工作台主图生成一次，透明九宫格生成一次，再切片并压缩为独立 WebP。源图保存在生成环境，应用使用 [brand](../frontend/src/assets/brand) 目录中的文件。

| 资源文件 | 尺寸 | 用途 |
| --- | --- | --- |
| `import.webp`、`import-small.webp` | 960×640、520×347 | 导入主视觉，按浏览器尺寸和像素密度选择 |
| `understand.webp` | 192×192 | 智能文档入口、助手欢迎区 |
| `index.webp` | 192×192 | 文档索引、Markdown、空文档库和导入空状态 |
| `scan.webp` | 192×192 | OCR 入口、PNG 工具 |
| `notes.webp` | 192×192 | 知识笔记入口及空状态 |
| `merge.webp`、`split.webp`、`rotate.webp`、`extract.webp` | 各 192×192 | 页面管理工具 |
| `convert.webp` | 192×192 | 文本转换 |

11 个文件共 124,312 字节，约 121 KiB，两种主图约 7 KiB 和 23 KiB。主图预留固有尺寸，使用 `srcset`。其余资产按实际页面引用加载，装饰图使用空替代文本。新图沿用同一布光、纸张材质与四分之三视角。普通文件封面和页面缩略图继续使用 PDF.js 的真实页面内容。

### 生成提示词

```text
Use case: productivity-visual. Asset type: compact document import hero for the DocLab research workspace, wide landscape 3:2. Premium editorial product photography of three floating ivory cotton-paper research folios, one emerald translucent filing tab and a slim jade-green document tray, all arranged as one sculptural object to the right. Subtle blind embossed lines and abstract grid marks on sheets, no readable writing. Quiet museum-grade softbox lighting from above left, clean material realism, strong edges at miniature size, tactile paper grain, soft contact shadows. Deep forest green background (#082F27), especially uniformly dark along the entire leftmost quarter and left corners so this edge blends into a dark green website panel with a CSS fade. Keep objects fully within frame, generous safety spacing top and bottom to allow a 1.7:1 crop. Restrained ivory and emerald palette, no gold, no icon sprites, no people, no lettering, no watermark. This is a polished original illustration of adding research documents, not a UI mockup.
```

```text
Use case: productivity-visual. Asset type: one production sprite sheet of NINE small matching DocLab editorial 3D paper illustrations. EXACTLY 3 columns and 3 rows, square canvas, precisely centered within each equal cell, artwork contained well within the central 68% of each cell, no grid lines or captions. Each needs equal size, transparent background overall and across gutters, separate objects that can be sliced cleanly. Row 1 left to right: two ivory research sheets with an emerald magnifier for document understanding; ivory sheet with a molded emerald index tab for document indexing; translucent emerald scan frame surrounding a small sheet of paper for OCR. Row 2 left to right: ivory notebook with a slim jade ribbon for knowledge notes; two ivory layers neatly joined with an emerald paper clip for merging; two separated ivory leaves with an emerald edge for splitting. Row 3 left to right: ivory sheet at an angle beneath a small curved emerald arrow for rotation; offset cutout rectangle of ivory paper with a small emerald extraction tab for extracting pages; two ivory document panels with distinct jade stepped line grooves for document format conversion. Same slightly elevated three-quarter angle, ivory cotton paper, deep forest and muted emerald accents, soft studio lighting and delicate contact shadows. Solid, tactile miniature sculptures with strong silhouettes, professional and restrained, no words, no letters, no numbers, no decorative confetti. Maintain clear empty margins to separate all nine small scenes.
```

## 页面改动

| 页面 | 视觉与反馈 |
| --- | --- |
| 工作台 | 森林绿导入位、象牙纸浮雕主图、清楚的上传按钮和拖入反馈。最近文档采用纸张托底和真实封面，在宽屏排至四列。 |
| 文档库 | 增加文件夹和选择态辨识度，网格预览使用纸张光影和实体封面，列表维持现有密度与滚动结构。 |
| 文档工具 | 各工具使用相应的纸张插画。合并 PDF 的源文件拖动显示目标，顺序变化采用 Vue 位移动画。页面选取、旋转预览和输出逻辑沿用现有工具。 |
| 任务记录 | 区分任务状态表面、进度轨道、消息通知和详情抽屉的抬升层级。进度取真实任务数据。 |
| 知识笔记 | 编辑区使用轻微纸张色调，引用卡以窄色线区分出处，空状态加入小幅笔记插画。 |
| 设置中心 | 主题预览有更明确的抬升和选中反馈，模型概览以细强调线建立层次，测试与保存继续读取真实状态。 |
| PDF 阅读器 | PDF 纸面阴影、工具栏和选区浮层使用分层表面。移动或调整助手时给予短反馈。 |
| 文档助手 | 欢迎区加入纸张插画。有结果时聚焦对话内容。生成反馈使用小幅脉冲，引用与正文分层。停靠与悬浮共用同一面板实例。 |

## 动效设计

[motion.css](../frontend/src/motion.css) 使用 120、200、300 ms 三档时间和两种缓动。短按压、工具卡抬升、菜单、路由淡入和助手展开覆盖最常用的反馈。笔记换页使用短淡入，排序使用 Vue TransitionGroup 的位置差，助手停靠切换仅在切换时读取前后两次边界，并用 Web Animations 做短位移。Naive UI 的浮层沿用其原生时长和焦点行为，统一主要缓动。减少动态效果时位移、过渡和活动脉冲停用，文字状态仍提供反馈。

侧栏宽度过渡只覆盖非阅读路由。PDF 滚动面及流式输出正文不参与布局动画。封面依旧在进入可视近邻时生成，PDF.js 封面队列并发上限为两路，每份封面仍受超时和卸载取消约束。新增动效使用 CSS、Vue 或 Web Animations，无独立动效运行时。

## 验证与性能

| 检查 | 结果 |
| --- | --- |
| 生产构建与类型检查 | `npm run build` 通过，包含 `vue-tsc --noEmit`。 |
| 后端 | 44 项通过。 |
| Chromium 回归 | 分批通过 20 项，新增视觉用例验证 WebP 实际加载、真实首封面、顶部导入区域尺寸、助手悬浮与停靠，以及减少动效。 |
| 布局与辅助技术 | 覆盖浅色桌面、深色桌面和 390px 深色窄屏，包含键盘和 axe 自动无障碍检查。桌面布局用例覆盖四种视口、长列表、笔记、PDF 缩放和错误重试。 |
| 浏览器性能 | 经 CDP 采样，收起并展开侧栏，再导航至文档工具，共产生 25 次布局、42 次样式计算，累计布局约 20.1 ms，脚本约 2.7 ms，主线程任务约 86.5 ms。该样本使用本机 Chromium，覆盖真实路由和界面操作。 |
| 图片传输 | 资源库总计约 121 KiB，应用仅请求实际展示的图片。工作台优先加载一个响应式主图版本，PDF 封面按视口调度。 |

前后对照采用实际浏览器截图。工作台上方的浅色导入区升级为森林绿纸张主视觉，工具中心采用分用途的立体图形，文档库、笔记和设置保持内容导向。对照包含对应页面的浅色及深色版本，以及本轮的悬浮面板和窄屏工作台。展示文档由测试生成，任务和阅读状态均来自各截图的测试工作区。

## 限制与后续

- 空档案、OCR、笔记和格式转换复用了同系列素材。独立空状态场景或专用 PNG／Markdown 插画可以复用上述透明切片规范，当前页面已有各自的资源映射。
- 独立循环动画、视频和全局纸纹资源属于可选扩展。当前动效来自界面状态和交互，纸纹由主视觉承担。
- PDF 页面选择及旋转保留已有交互。移动动画覆盖合并工具中可改变顺序的源文件列表。
- 跨浏览器和高负载硬件表现需要补充测试。浏览器性能数据反映本机 Chromium 测试场景。
