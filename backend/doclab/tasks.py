from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .dependencies import owned, owner, session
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
        if payload.operation == "png" and not request.app.state.capabilities["png"]:
            raise Problem(503, "png_unavailable", "服务器需要安装 Poppler 才能导出 PNG。")
        if payload.operation in ("rotate", "text", "markdown") and not ranges:
            ranges = f"1-{documents[0].pages}"
        groups = page_groups(ranges, documents[0].pages) if payload.operation != "merge" else []
        if payload.operation == "png" and (len(groups) != 1 or len(groups[0]) != 1):
            raise Problem(422, "invalid_pages", "PNG 导出每次请选择一页。")
        if payload.operation in ("rotate", "extract", "text", "markdown"):
            groups = [[index for group in groups for index in group]]
        check_queue(db)
        task = Task(workspace_id=key, operation=payload.operation,
                    parameters={"documents": payload.documents, "groups": groups, "angle": payload.angle})
        db.add(task)
        db.commit()
        response = view(task)
        service.executor.submit(service.run_task, task.id)
        return {"data": response}


@router.get("/artifacts/{artifact_id}/file")
def artifact_file(artifact_id: str, request: Request, key: str = Depends(owner),
                  db: Session = Depends(session)):
    artifact = db.scalar(select(Artifact).join(Task).where(
        Artifact.id == artifact_id, Task.workspace_id == key, Task.status == "succeeded"
    ))
    if not artifact:
        raise Problem(404, "not_found", "找不到该产物。")
    suffix = artifact.name.rsplit(".", 1)[-1]
    media_type = {"png": "image/png", "txt": "text/plain", "md": "text/markdown"}.get(suffix, "application/pdf")
    return FileResponse(request.app.state.service.artifacts / artifact.id, media_type=media_type,
                        filename=artifact.name, headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
