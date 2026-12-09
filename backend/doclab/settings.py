import asyncio
import shutil
import subprocess
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .dependencies import owner, session
from .model_client import ModelFailure, answer_tokens
from .models import WorkspaceSettings
from .service import Problem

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
    model = request.app.state.model_config
    return {**options, "ocr_language": language, "storage": "local",
            "model": model.model if model else None, "destination": model.destination if model else None}


@router.get("")
def get_settings(request: Request, key: str = Depends(owner), db: Session = Depends(session)):
    return {"data": preferences(request, key, db)}


@router.post("/model-test")
async def test_model_connection(payload: ModelTestInput, request: Request, key: str = Depends(owner)):
    model = request.app.state.model_config
    if not model:
        raise Problem(503, "ai_unavailable", "请在服务器配置模型后再测试连接。")
    if payload.destination != model.destination:
        raise Problem(409, "model_destination_changed", "模型服务地址已变化，请刷新设置后重试。")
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
    return {"data": {"connected": True}}


@router.patch("")
def set_settings(payload: SettingsInput, request: Request, key: str = Depends(owner),
                 db: Session = Depends(session)):
    if payload.ocr_language not in request.app.state.capabilities["ocr_languages"]:
        raise Problem(422, "ocr_unavailable", "服务器未安装对应的 OCR 语言包。")
    with request.app.state.service.write_lock:
        db.merge(WorkspaceSettings(workspace_id=key, ocr_language=payload.ocr_language))
        db.commit()
    return {"data": preferences(request, key, db)}
