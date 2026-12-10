import asyncio
import shutil
import subprocess
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .dependencies import owner, session
from .model_client import ModelFailure, answer_tokens
from .models import Artifact, Document, DocumentIndex, Task, WorkspaceModel, WorkspaceSettings, identifier
from .service import Problem
from .workspace_models import ModelDraft, ModelSave, draft_model, issue_receipt, model_metadata, require_receipt, resolve_model

router = APIRouter(prefix="/settings")
OCR_MAX_PAGES = 20


def detect_capabilities():
    png = shutil.which("pdftoppm") is not None
    ocr = []
    if png and shutil.which("tesseract"):
        try:
            command = subprocess.run(["tesseract", "--list-langs"], capture_output=True,
                                     text=True, timeout=5, check=True)
            found = set(command.stdout.splitlines())
            ocr = [lang for lang in ("eng", "chi_sim") if lang in found]
            if len(ocr) == 2:
                ocr.append("chi_sim+eng")
        except (OSError, subprocess.SubprocessError):
            pass
    return {"png": png, "ocr_languages": ocr, "ocr_max_pages": OCR_MAX_PAGES}


class SettingsInput(BaseModel):
    ocr_language: Literal["eng", "chi_sim", "chi_sim+eng"]

class ModelTestInput(BaseModel):
    destination: str


def preferences(request, key, db):
    options = request.app.state.capabilities
    saved = db.get(WorkspaceSettings, key)
    languages = options["ocr_languages"]
    language = saved.ocr_language if saved and saved.ocr_language in languages else next(iter(languages), None)
    return {**options, "ocr_language": language, "storage": "local", "version": request.app.version,
            **model_metadata(request, db, key)}


@router.get("")
def get_settings(request: Request, key: str = Depends(owner), db: Session = Depends(session)):
    return {"data": preferences(request, key, db)}


@router.get("/storage")
def storage_usage(key: str = Depends(owner), db: Session = Depends(session)):
    documents, original_bytes = db.execute(select(
        func.count(Document.id), func.coalesce(func.sum(Document.size), 0),
    ).where(Document.workspace_id == key)).one()
    artifacts, artifact_bytes = db.execute(select(
        func.count(Artifact.id), func.coalesce(func.sum(Artifact.size), 0),
    ).join(Task, Artifact.task_id == Task.id).where(Task.workspace_id == key, Task.status == "succeeded")).one()
    indexed, chunks = db.execute(select(
        func.count(DocumentIndex.document_id), func.coalesce(func.sum(DocumentIndex.chunk_count), 0),
    ).join(Document, DocumentIndex.document_id == Document.id).where(
        Document.workspace_id == key, DocumentIndex.chunk_count > 0,
    )).one()
    return {"data": {"documents": documents, "original_bytes": original_bytes,
                     "artifacts": artifacts, "artifact_bytes": artifact_bytes,
                     "indexed_documents": indexed, "index_chunks": chunks}}


@router.post("/model-test")
async def test_model_connection(payload: ModelTestInput, request: Request, key: str = Depends(owner),
                                db: Session = Depends(session)):
    model = resolve_model(request, db, key)
    if not model:
        raise Problem(503, "ai_unavailable", "请在工作区设置中配置模型服务。")
    if payload.destination != model.destination:
        raise Problem(409, "model_destination_changed", "模型服务地址已变化，请刷新设置后重试。")
    db.close()
    await probe_model(request, model)
    return {"data": {"connected": True}}


async def probe_model(request, model):
    slots = request.app.state.model_slots
    if slots.locked():
        raise Problem(429, "ai_busy", "模型请求繁忙，请稍后重试。")
    sample = [{"id": "S1", "content": "DocLab connection test."}]
    try:
        async with slots, asyncio.timeout(12):
            async for _ in answer_tokens(model, "Confirm the connection in one sentence.", sample, "question"):
                pass
    except TimeoutError as cause:
        raise Problem(504, "model_timeout", "模型连接测试超时。") from cause
    except ModelFailure as cause:
        raise Problem(502, "model_test_failed", str(cause)) from cause


@router.post("/model/test")
async def test_workspace_model(payload: ModelDraft, request: Request, key: str = Depends(owner),
                               db: Session = Depends(session)):
    model = draft_model(request, db, key, payload)
    db.close()
    await probe_model(request, model)
    return {"data": {"receipt": issue_receipt(request, key, model)}}


@router.put("/model")
def save_workspace_model(payload: ModelSave, request: Request, key: str = Depends(owner),
                         db: Session = Depends(session)):
    with request.app.state.service.write_lock:
        model = draft_model(request, db, key, payload)
        require_receipt(request, key, model, payload.receipt)
        encrypted = request.app.state.model_cipher.encrypt((key + "\0" + model.api_key).encode()).decode() if model.api_key else None
        db.merge(WorkspaceModel(workspace_id=key, revision=identifier(), base_url=model.base_url,
                                model=model.model, encrypted_key=encrypted))
        db.commit()
    return {"data": preferences(request, key, db)}


@router.delete("/model")
def clear_workspace_model(request: Request, key: str = Depends(owner), db: Session = Depends(session)):
    with request.app.state.service.write_lock:
        db.merge(WorkspaceModel(workspace_id=key, revision=identifier(), base_url=None, model=None, encrypted_key=None))
        db.commit()
    return {"data": preferences(request, key, db)}


@router.patch("")
def set_settings(payload: SettingsInput, request: Request, key: str = Depends(owner),
                 db: Session = Depends(session)):
    if payload.ocr_language not in request.app.state.capabilities["ocr_languages"]:
        raise Problem(422, "ocr_unavailable", "服务器未安装对应的 OCR 语言包。")
    with request.app.state.service.write_lock:
        db.merge(WorkspaceSettings(workspace_id=key, ocr_language=payload.ocr_language))
        db.commit()
    return {"data": preferences(request, key, db)}
