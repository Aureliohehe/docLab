from uuid import NAMESPACE_URL, uuid5

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .dependencies import owned, owner, session
from .documents import pdf_name, store_pdf, view as document_view
from .models import Artifact, Document, Task
from .pdf_worker import MAX_BYTES, MAX_PAGES
from .schemas import TaskInput
from .service import Problem, check_queue, page_groups

router = APIRouter()


def view(task: Task):
    return {"id": task.id, "operation": task.operation, "status": task.status, "error": task.error,
            "created_at": task.created_at, "source_ids": task.parameters["documents"],
            "document_id": task.parameters["documents"][0] if task.operation in ("index", "ocr") else None, "artifacts": [
                {"id": artifact.id, "name": artifact.name, "size": artifact.size}
                for artifact in task.artifacts
            ]}


@router.get("/tasks")
def tasks(key: str = Depends(owner), db: Session = Depends(session)):
    query = select(Task).where(Task.workspace_id == key).order_by(Task.created_at.desc()).limit(100)
    return {"data": [view(task) for task in db.scalars(query)]}


@router.get("/tasks/{task_id}")
def task(task_id: str, key: str = Depends(owner), db: Session = Depends(session)):
    return {"data": view(owned(db, Task, key, task_id))}


@router.post("/tasks", status_code=202)
def create_task(payload: TaskInput, request: Request, key: str = Depends(owner),
                db: Session = Depends(session)):
    service = request.app.state.service
    count = len(payload.documents)
    if payload.operation == "merge":
        if count < 2 or len(set(payload.documents)) != count:
            raise Problem(422, "invalid_documents", "请选择 2 至 10 份不同的 PDF。")
    elif count != 1:
        raise Problem(422, "invalid_documents", "请选择一份 PDF。")

    with service.write_lock:
        documents = [owned(db, Document, key, doc_id) for doc_id in payload.documents]
        if sum(doc.pages for doc in documents) > MAX_PAGES or sum(doc.size for doc in documents) > 2 * MAX_BYTES:
            raise Problem(422, "task_too_large", "单次任务限制为 500 页、80 MB。")
        ranges = payload.ranges.strip()
        parameters = {"documents": payload.documents, "angle": payload.angle}
        if payload.output_name is not None:
            if payload.operation != "merge":
                raise Problem(422, "invalid_name", "目前仅合并 PDF 支持自定义产物名称。")
            parameters["output_name"] = pdf_name(payload.output_name)
        if payload.operation == "png" and not request.app.state.capabilities["png"]:
            raise Problem(503, "png_unavailable", "服务器需要安装 Poppler 才能导出 PNG。")
        if payload.page_numbers is not None:
            if ranges or payload.operation not in ("rotate", "extract"):
                raise Problem(422, "invalid_pages", "请使用页码范围或缩略图选页其中一种方式。")
            if any(not 1 <= page <= documents[0].pages for page in payload.page_numbers):
                raise Problem(422, "invalid_pages", f"页码必须在 1 至 {documents[0].pages} 之间。")
            groups = [[page - 1 for page in payload.page_numbers]]
        else:
            if payload.operation in ("rotate", "text", "markdown") and not ranges:
                ranges = f"1-{documents[0].pages}"
            groups = page_groups(ranges, documents[0].pages) if payload.operation != "merge" else []
        if payload.operation == "png" and (len(groups) != 1 or len(groups[0]) != 1):
            raise Problem(422, "invalid_pages", "PNG 导出每次请选择一页。")
        if payload.operation in ("rotate", "extract", "text", "markdown"):
            groups = [[index for group in groups for index in group]]
        check_queue(db)
        task = Task(workspace_id=key, operation=payload.operation, parameters={**parameters, "groups": groups})
        db.add(task)
        db.commit()
        response = view(task)
        service.executor.submit(service.run_task, task.id)
        return {"data": response}


def owned_artifact(db, key, artifact_id):
    artifact = db.scalar(select(Artifact).join(Task).where(
        Artifact.id == artifact_id, Task.workspace_id == key, Task.status == "succeeded"
    ))
    if not artifact:
        raise Problem(404, "not_found", "找不到该产物。")
    return artifact


@router.get("/artifacts/{artifact_id}/file")
def artifact_file(artifact_id: str, request: Request, download: bool = True,
                  key: str = Depends(owner), db: Session = Depends(session)):
    artifact = owned_artifact(db, key, artifact_id)
    suffix = artifact.name.rsplit(".", 1)[-1]
    media_type = {"png": "image/png", "txt": "text/plain", "md": "text/markdown"}.get(suffix, "application/pdf")
    return FileResponse(request.app.state.service.artifacts / artifact.id, media_type=media_type,
                        filename=artifact.name, content_disposition_type="attachment" if download else "inline",
                        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.post("/artifacts/{artifact_id}/document", status_code=201)
def import_artifact(artifact_id: str, request: Request, key: str = Depends(owner),
                    db: Session = Depends(session)):
    artifact = owned_artifact(db, key, artifact_id)
    name = pdf_name(artifact.name)
    if artifact.size > MAX_BYTES:
        raise Problem(413, "file_too_large", "单份 PDF 限制为 40 MB。")
    document_id = uuid5(NAMESPACE_URL, f"doclab:artifact:{artifact.id}").hex
    existing = db.get(Document, document_id)
    if existing and existing.workspace_id == key:
        return {"data": document_view(existing)}
    service = request.app.state.service
    with (service.artifacts / artifact.id).open("rb") as source:
        document = store_pdf(service, db, key, name, source, document_id)
    return {"data": document_view(document)}
