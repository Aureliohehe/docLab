import asyncio
import fcntl
import os
import re
import secrets
from contextlib import asynccontextmanager
from ipaddress import ip_address
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi import APIRouter, Depends, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session, sessionmaker
from starlette.exceptions import HTTPException

from . import assistant, documents, history, notes, settings, tasks
from .db import make_engine
from .dependencies import COOKIE, session, workspace_key
from .local_workspace import load_local_workspace
from .model_client import ModelConfig
from .models import Workspace
from .pdf_worker import MAX_BYTES
from .research import api as research
from .research.workflow import Discovery
from .service import Problem, WorkspaceService
from .web import WebApp
from .workspace_models import open_model_cipher

PROJECT = Path(__file__).resolve().parents[1]
LOCAL_HOST = re.compile(rb"(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]{1,5})?", re.IGNORECASE)


def error_response(status, code, message):
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


class RequestGuard:
    def __init__(self, app, local_workspace):
        self.app = app
        self.local_workspace = local_workspace

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = dict(scope["headers"])
        origin = headers.get(b"origin")
        host = headers.get(b"host", b"")
        path = scope["path"]
        if self.local_workspace and (path == "/api" or path.startswith("/api/")):
            client = scope.get("client")
            try:
                loopback = client is not None and ip_address(client[0]).is_loopback
            except ValueError:
                loopback = False
            if not loopback or not LOCAL_HOST.fullmatch(host):
                await error_response(403, "local_access_required", "本地工作区仅允许通过本机地址访问。")(scope, receive, send)
                return
            if headers.get(b"sec-fetch-site") not in (None, b"same-origin", b"none"):
                await error_response(403, "invalid_origin", "请求来源无效。")(scope, receive, send)
                return
        elif scope["method"] in {"GET", "HEAD", "OPTIONS"}:
            await self.app(scope, receive, send)
            return
        if origin and origin not in (b"http://" + host, b"https://" + host):
            await error_response(403, "invalid_origin", "请求来源无效。")(scope, receive, send)
            return
        if scope["method"] in {"GET", "HEAD", "OPTIONS"}:
            await self.app(scope, receive, send)
            return

        limit = 65536
        if path == "/api/documents":
            limit += MAX_BYTES
        elif path == "/api/notes" or path.startswith("/api/notes/"):
            limit = 350_000
        length = headers.get(b"content-length", b"0")
        if not length.isdigit() or int(length) > limit:
            await error_response(413, "body_too_large", "请求内容超出大小限制。")(scope, receive, send)
            return
        received = 0

        async def receive_limited():
            nonlocal received
            event = await receive()
            received += len(event.get("body", b""))
            if received > limit:
                raise HTTPException(413, "请求内容超出大小限制。")
            return event

        await self.app(scope, receive_limited, send)


def create_app(data_dir: Path | None = None, *, workspace_mode: str = "browser"):
    if workspace_mode not in {"local", "browser"}:
        raise ValueError("DOCLAB_WORKSPACE_MODE must be local or browser.")
    local_workspace = workspace_mode == "local"

    @asynccontextmanager
    async def lifespan(app):
        root = (data_dir or Path(os.environ.get("DOCLAB_DATA_DIR", PROJECT / "data"))).resolve()
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        with (root / ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            engine = make_engine(root / "doclab.sqlite3")
            try:
                config = Config(PROJECT / "alembic.ini")
                with engine.begin() as connection:
                    config.attributes["connection"] = connection
                    command.upgrade(config, "head")
                sessions = sessionmaker(engine, expire_on_commit=False)
                app.state.local_workspace_id = None
                if local_workspace:
                    with sessions.begin() as db:
                        app.state.local_workspace_id = load_local_workspace(db, os.environ.get("DOCLAB_LOCAL_WORKSPACE_ID"))
                app.state.capabilities = settings.detect_capabilities()
                app.state.model_config = ModelConfig.from_env()
                allowed = os.environ.get("DOCLAB_AI_ALLOWED_BASE_URLS", "").split(",")
                app.state.approved_model_bases = {
                    ModelConfig.create(base, "endpoint", "").base_url for base in allowed if base.strip()
                }
                app.state.approved_model_bases.add("https://api.deepseek.com")
                if app.state.model_config:
                    app.state.approved_model_bases.add(app.state.model_config.base_url)
                app.state.model_cipher = open_model_cipher(root)
                app.state.model_slots = asyncio.Semaphore(2)
                app.state.service = WorkspaceService(root, sessions)
                app.state.service.discovery = Discovery(app.state.service)
                try:
                    yield
                finally:
                    app.state.service.discovery.shutdown()
                    app.state.service.executor.shutdown(wait=True)
            finally:
                engine.dispose()

    app = FastAPI(title="Noema", version="0.1.0", lifespan=lifespan, docs_url="/api/docs",
                  openapi_url="/api/openapi.json")
    app.add_middleware(RequestGuard, local_workspace=local_workspace)

    @app.exception_handler(Problem)
    async def handle_problem(_, error):
        return error_response(error.status, error.code, error.message)

    @app.exception_handler(RequestValidationError)
    async def handle_validation(_, __):
        return error_response(422, "validation_error", "请求参数无效，请检查填写内容。")

    @app.exception_handler(HTTPException)
    async def handle_http(_, error):
        return error_response(error.status_code, f"http_{error.status_code}", str(error.detail))

    @app.exception_handler(Exception)
    async def handle_unexpected(_, __):
        return error_response(500, "internal_error", "服务出现错误，请稍后重试。")

    api = APIRouter(prefix="/api")

    @api.get("/health")
    def health():
        return {"data": {"status": "ok"}}

    @api.post("/workspace")
    def create_workspace(request: Request, response: Response, db: Session = Depends(session)):
        response.headers["Cache-Control"] = "no-store"
        token = request.cookies.get(COOKIE)
        if (local_id := request.app.state.local_workspace_id) is not None:
            data = {"mode": "local", "draft_scope": workspace_key("doclab-local-drafts:" + local_id)[:32]}
            if token and workspace_key(token) == local_id:
                data["legacy_draft_scope"] = workspace_key("doclab-drafts:" + token)[:32]
            return {"data": data}
        if not token or not db.get(Workspace, workspace_key(token)):
            token = secrets.token_urlsafe(32)
            db.add(Workspace(id=workspace_key(token)))
            db.commit()
            response.set_cookie(COOKIE, token, httponly=True, samesite="strict", path="/api",
                                secure=os.environ.get("DOCLAB_SECURE_COOKIE") == "1",
                                max_age=60 * 60 * 24 * 365)
        return {"data": {"mode": "local", "draft_scope": workspace_key("doclab-drafts:" + token)[:32]}}

    api.include_router(documents.router)
    api.include_router(tasks.router)
    api.include_router(assistant.router)
    api.include_router(history.router)
    api.include_router(notes.router)
    api.include_router(settings.router)
    api.include_router(research.router)
    app.include_router(api)
    if static_dir := os.environ.get("DOCLAB_STATIC_DIR"):
        root = Path(static_dir).resolve()
        if not (root / "index.html").is_file():
            raise RuntimeError("DOCLAB_STATIC_DIR must contain a built index.html.")
        app.mount("/", WebApp(directory=root, html=True), name="frontend")
    return app


app = create_app(workspace_mode=os.environ.get("DOCLAB_WORKSPACE_MODE", "local"))
