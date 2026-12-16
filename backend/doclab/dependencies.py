import hashlib
from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Workspace
from .service import Problem

COOKIE = "doclab_workspace"


def session(request: Request) -> Iterator[Session]:
    with request.app.state.service.sessions() as db:
        yield db


def workspace_key(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def owner(request: Request) -> str:
    if (local_id := request.app.state.local_workspace_id) is not None:
        return local_id
    token = request.cookies.get(COOKIE, "")
    key = workspace_key(token)
    with request.app.state.service.sessions() as db:
        if not token or not db.get(Workspace, key):
            raise Problem(401, "workspace_required", "请重新打开 Noema 以建立工作区。")
    return key


def owned(db, model, key, object_id):
    item = db.scalar(select(model).where(model.id == object_id, model.workspace_id == key))
    if not item:
        raise Problem(404, "not_found", "找不到该项目。")
    return item
