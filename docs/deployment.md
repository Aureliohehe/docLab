# Noema 本地部署与备份

本发布配置用于单机课程演示和个人工作区。原生部署默认从服务端数据目录加载工作区，API 仅接受本机回环访问。容器镜像沿用以 HttpOnly Cookie 识别工作区的浏览器模式，以兼容容器网络转发和已有工作区。

## Docker Compose

安装并启动 Docker Engine 和 Compose。项目根目录运行：

```bash
docker compose up --build --wait
docker compose ps
```

访问 <http://127.0.0.1:8080>。可在项目根目录的本地 `.env` 设置 `DOCLAB_PORT`、`DOCLAB_AI_BASE_URL`、`DOCLAB_AI_MODEL`、`DOCLAB_AI_API_KEY` 和 `DOCLAB_AI_ALLOWED_BASE_URLS`。默认使用名为 `workspace` 的 Compose 卷，容器路径为 `/data`。停止或重建服务时应保留卷。镜像包含 Poppler、Tesseract 及英中语言包。后端以非 root 用户和单工作进程启动，部署时自动应用数据库迁移。

若在容器内访问同一主机上的模型，使用容器可以访问的地址并按模型配置要求提供 HTTPS。容器内的 `127.0.0.1` 指向 Noema 容器自身。

## 无 Docker 的生产模式

前端编译后由 FastAPI 同源提供页面、API 和 PDF.js 资源。以下命令在项目根目录运行：

```bash
(cd frontend && npm ci && npm run build)
export DOCLAB_STATIC_DIR="$(pwd)/frontend/dist"
(cd backend && uv sync --locked --no-dev --python 3.12)
(cd backend && uv run --no-dev uvicorn doclab.main:app --host 127.0.0.1 --port 8080 --workers 1)
```

部署成功后，`/api/health` 返回 `{"data":{"status":"ok"}}`。直接打开 `/notes` 也应加载应用。可选的 OCR 和 PNG 依赖安装说明见 README。

### 旧工作区

原生部署首次打开已有数据目录时，会选中最近有资料活动的工作区。选中的工作区记录保存在 `doclab.sqlite3`，之后更换浏览器或清除 Cookie 仍会加载该工作区。如果旧数据目录包含多个工作区，可用下列只读命令核对文档和调研数量。

```bash
sqlite3 -readonly backend/data/doclab.sqlite3 '
  SELECT w.id,
         (SELECT count(*) FROM documents d WHERE d.workspace_id = w.id) AS documents,
         (SELECT count(*) FROM research_runs r WHERE r.workspace_id = w.id) AS research_runs
  FROM workspaces w ORDER BY documents DESC, research_runs DESC;'
```

如需把另一个已有工作区设为本机默认值，用 `DOCLAB_LOCAL_WORKSPACE_ID` 指定完整 ID 后重启一次。该选择会保存到数据库。需要沿用原来的浏览器隔离方式时，使用 `DOCLAB_WORKSPACE_MODE=browser` 启动。

## 备份与验证恢复

工作区的数据包括 SQLite、PDF 原件及任务产物。它们需要处于同一次快照。先正常停止后端并等待当前任务结束。原生部署可使用离线备份命令，目标目录必须是新目录，建议保存于工作区目录之外。

```bash
(cd backend && uv run --no-dev python -m doclab.backup data /path/to/doclab-backup)
(cd backend && uv run --no-dev python -m doclab.backup /path/to/doclab-backup /path/to/doclab-restore)
```

工具使用 SQLite Backup API 并复制与数据库记录相匹配的文件。如果后端仍持有数据目录锁，命令会拒绝备份。用 `DOCLAB_DATA_DIR=/path/to/doclab-restore` 启动恢复副本，核对文档、笔记和下载产物。浏览器模式需要使用原浏览器和访问地址核对。备份目录包含文档及分析内容，应按资料本身的保密要求存放。备份会保留数据目录中的工作区模型加密密钥文件 `.doclab-model-key`，请仅向可信管理员开放备份。浏览器 Cookie 和部署默认模型的凭据分别保存在浏览器及运行配置中。 [SQLite Backup API](https://www.sqlite.org/backup.html)

Compose 部署先运行 `docker compose stop doclab`。创建私有的新备份目录，再用 `docker compose cp doclab:/data/. /path/to/doclab-backup` 复制已停止服务的数据。可按上面的原生步骤在新的数据目录中恢复，先行验证副本。恢复到 Compose 时，可给新实例使用独立的 Compose 项目和端口，将已验证的数据目录绑定到 `/data`，并让容器用户 `10001:10001` 拥有读写权限。确认恢复结果后再切换服务地址。

## 共享部署的账户与配额设计

浏览器模式的 Cookie 对应匿名工作区。对于校园网或多人部署，可采用下列设计，再对外开放服务。

| 方面 | 共享部署设计 |
| --- | --- |
| 登录与会话 | 对接学校 OIDC 服务，以发行者与主体标识关联用户。登陆后旋转会话，在 HTTPS 下使用 Secure、HttpOnly Cookie。 |
| 私有文件 | 工作区记录账户归属。文档、索引、会话、笔记与产物接口沿工作区校验访问权限。匿名历史可由持有有效 Cookie 的用户确认归并。 |
| 容量配额 | 按账户统计原件与已完成产物字节数。上传与任务结果提交时在事务中检查配额，并给等待中的任务预留估算空间，失败或取消时释放。 |
| 并发与清理 | 在全局队列限制外，按账户限制活动任务。产物保留时间与磁盘阈值由部署方设置，清理时同步文件与元数据。 |
| 运维 | 私有部署启用 TLS，代理传递原始 Host 并关闭 SSE 响应缓冲。监控队列、磁盘余量和失败率，通过恢复副本定期验证备份。 |

共享登录、配额计量与自动回收属于部署演进设计。本发布验证面向本机单进程。
