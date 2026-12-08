import shutil
import subprocess
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .dependencies import owner, session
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


@router.patch("")
def set_settings(payload: SettingsInput, request: Request, key: str = Depends(owner),
                 db: Session = Depends(session)):
    if payload.ocr_language not in request.app.state.capabilities["ocr_languages"]:
        raise Problem(422, "ocr_unavailable", "服务器未安装对应的 OCR 语言包。")
    with request.app.state.service.write_lock:
        db.merge(WorkspaceSettings(workspace_id=key, ocr_language=payload.ocr_language))
        db.commit()
    return {"data": preferences(request, key, db)}
