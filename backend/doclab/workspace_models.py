"""Workspace model credentials and short-lived connection test receipts."""

import hashlib
import hmac
import json
import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from pydantic import BaseModel, Field, SecretStr

from .model_client import ModelConfig
from .models import WorkspaceModel
from .service import Problem

MODEL_KEY_FILE = ".doclab-model-key"


class ModelDraft(BaseModel):
    base_url: str = Field(min_length=1, max_length=500)
    model: str = Field(min_length=1, max_length=160)
    api_key: SecretStr | None = Field(default=None, max_length=4096)


class ModelSave(ModelDraft):
    receipt: str = Field(min_length=1, max_length=512)


def open_model_cipher(root: Path):
    path = root / MODEL_KEY_FILE
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return Fernet(path.read_bytes())
    with os.fdopen(descriptor, "wb") as stream:
        key = Fernet.generate_key()
        stream.write(key)
        stream.flush()
        os.fsync(stream.fileno())
    return Fernet(key)


def read_key(request, row):
    if not row.encrypted_key:
        return ""
    try:
        value = request.app.state.model_cipher.decrypt(row.encrypted_key.encode()).decode()
        owner, secret = value.split("\0", 1)
        if owner != row.workspace_id:
            raise ValueError("credential owner mismatch")
        return secret
    except (InvalidToken, ValueError) as error:
        raise Problem(409, "model_key_unavailable", "无法读取已保存的 API Key，请重新输入密钥。") from error


def resolve_model(request, db, key, *, credentials=True):
    row = db.get(WorkspaceModel, key)
    default = request.app.state.model_config
    if not row:
        return default
    if not row.base_url or not row.model:
        return None
    return ModelConfig(row.base_url, row.base_url, row.model, read_key(request, row) if credentials else "",
                       public_only=row.base_url not in request.app.state.approved_model_bases, revision=row.revision)


def draft_model(request, db, key, payload):
    row = db.get(WorkspaceModel, key)
    base = payload.base_url.strip().rstrip("/")
    if payload.api_key is not None:
        secret = payload.api_key.get_secret_value().strip()
    else:
        secret = read_key(request, row) if row and base == row.base_url else ""
    try:
        config = ModelConfig.create(base, payload.model, secret, workspace=True,
                                    trusted_endpoint=base in request.app.state.approved_model_bases,
                                    revision=row.revision if row else None)
    except ValueError as error:
        raise Problem(422, "invalid_model_config",
                      "请输入公网 HTTPS 接口地址和模型 ID。服务端预先配置的模型地址也可使用。请核对 API Key。") from error
    return config


def receipt_payload(key, config):
    return hashlib.sha256(json.dumps([key, config.revision, config.base_url, config.model, config.api_key]).encode()).digest()


def issue_receipt(request, key, config):
    return request.app.state.model_cipher.encrypt(receipt_payload(key, config)).decode()


def require_receipt(request, key, config, receipt):
    try:
        tested = request.app.state.model_cipher.decrypt(receipt.encode(), ttl=600)
    except InvalidToken as error:
        raise Problem(409, "model_test_required", "连接测试已过期，请重新测试。") from error
    if not hmac.compare_digest(tested, receipt_payload(key, config)):
        raise Problem(409, "model_test_required", "配置已变化，请重新测试连接。")


def model_metadata(request, db, key):
    row = db.get(WorkspaceModel, key)
    model = resolve_model(request, db, key, credentials=False)
    return {
        "model": model.model if model else None,
        "destination": model.destination if model else None,
        "model_base_url": model.base_url if model else None,
        "model_source": "workspace" if model and row else "deployment" if model else None,
        "model_key_saved": bool(row and row.encrypted_key),
    }
