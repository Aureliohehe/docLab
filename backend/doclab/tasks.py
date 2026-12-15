from uuid import NAMESPACE_URL, uuid5

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .assistant import queue_document_index
from .dependencies import owned, owner, session
from .documents import pdf_name, store_pdf, view as document_view
from .models import Artifact, Document, DocumentIndex, ResearchRun, Task, timestamp
from .pdf_worker import MAX_BYTES, MAX_PAGES
from .research.api import cancel_locked, retry_locked
from .schemas import TaskInput
from .service import ACTIVE_TASKS, Problem, check_queue, page_groups, task_sources

router = APIRouter()


def artifact_name(task: Task, name: str) -> str:
    if task.parameters.get("output_name"):
        return name
    sources = task.parameters.get("source_documents") or []
    source_name = sources[0].get("name", "") if sources else ""
    base = source_name[:-4] if source_name.lower().endswith(".pdf") else source_name
    if not base or name.startswith(f"{base}-"):
        return name
    # Leave room for the operation suffix when the result is imported back as a PDF.
    return f"{base[:180 - len(name) - 1]}-{name}"


def view(task: Task, service):
    return {"id": task.id, "operation": task.operation, "status": task.status, "error": task.error,
            "created_at": task.created_at, "started_at": task.started_at, "finished_at": task.finished_at,
            "source_ids": task.parameters["documents"], "source_documents": task.parameters.get("source_documents", []),
            "progress": service.task_progress(task), "result": task.result,
            **({"research_field": task.parameters.get("field")} if task.operation == "research" else {}),
            "document_id": task.parameters["documents"][0] if task.operation in ("index", "ocr") else None, "artifacts": [
                {"id": artifact.id, "name": artifact_name(task, artifact.name), "size": artifact.size}
                for artifact in task.artifacts
            ]}


@router.get("/tasks")
def tasks(request: Request, key: str = Depends(owner), db: Session = Depends(session)):
    recent = select(Task.id).where(Task.workspace_id == key).order_by(Task.created_at.desc(), Task.id.desc()).limit(100)
    query = select(Task).where(Task.workspace_id == key, or_(Task.id.in_(recent), Task.status.in_(ACTIVE_TASKS)))
    return {"data": [view(task, request.app.state.service)
                     for task in db.scalars(query.order_by(Task.created_at.desc(), Task.id.desc()))]}


@router.get("/tasks/{task_id}")
def task(task_id: str, request: Request, key: str = Depends(owner), db: Session = Depends(session)):
    return {"data": view(owned(db, Task, key, task_id), request.app.state.service)}


@router.get("/tasks/{task_id}/details")
def task_details(task_id: str, request: Request, key: str = Depends(owner), db: Session = Depends(session)):
    job = owned(db, Task, key, task_id)
    data = view(job, request.app.state.service)
    parameters = job.parameters
    document_ids = data["source_ids"]
    if not data["source_documents"]:
        documents = {doc.id: doc for doc in db.scalars(select(Document).where(
            Document.workspace_id == key, Document.id.in_(document_ids),
        ))}
        data["source_documents"] = task_sources([documents[item] for item in document_ids if item in documents])
    if job.status == "succeeded" and data["result"] is None and data["document_id"]:
        index = db.get(DocumentIndex, data["document_id"])
        if index and index.task_id == job.id and index.indexed_at:
            data["result"] = {"index_chunks": index.chunk_count}
    data["details"] = {
        "groups": [[page + 1 for page in group] for group in parameters.get("groups", [])],
        "angle": parameters.get("angle") if job.operation == "rotate" else None,
        "language": parameters.get("language"),
        "retry_of": parameters.get("retry_of"),
    }
    return {"data": data}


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
        parameters = {"documents": payload.documents, "angle": payload.angle, "source_documents": task_sources(documents)}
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
        response = view(task, service)
        service.executor.submit(service.run_task, task.id)
        return {"data": response}


@router.post("/tasks/{task_id}/cancel")
def cancel_task(task_id: str, request: Request, key: str = Depends(owner), db: Session = Depends(session)):
    service = request.app.state.service
    with service.write_lock:
        job = owned(db, Task, key, task_id)
        if job.operation == "research":
            cancel_locked(db, job)
        elif job.status == "queued":
            job.status = "cancelled"
            job.finished_at = timestamp()
            db.commit()
        elif job.status != "cancelled":
            raise Problem(409, "task_not_queued", "仅排队中的任务可以取消。")
        return {"data": view(job, service)}


@router.post("/tasks/{task_id}/retry", status_code=202)
def retry_task(task_id: str, request: Request, key: str = Depends(owner), db: Session = Depends(session)):
    service = request.app.state.service
    with service.write_lock:
        original = owned(db, Task, key, task_id)
        if original.operation == "research":
            run = owned(db, ResearchRun, key, (original.result or {}).get("research_id"))
            if run.task_id != original.id:
                return {"data": view(owned(db, Task, key, run.task_id), service)}
            return {"data": view(retry_locked(service, db, run), service)}
        index_operation = original.operation in ("index", "ocr")
        if original.status not in ("failed", "cancelled") and not (index_operation and original.status == "succeeded"):
            raise Problem(409, "task_not_retryable", "当前任务状态无法重新执行。")
        existing = db.scalar(select(Task).where(Task.workspace_id == key, Task.status.in_(ACTIVE_TASKS),
                                                Task.parameters["retry_of"].as_string() == original.id))
        if existing:
            return {"data": view(existing, service)}
        documents = [owned(db, Document, key, item) for item in original.parameters["documents"]]
        if index_operation:
            index = queue_document_index(request, db, key, documents[0], original.operation,
                                         language=original.parameters.get("language"), retry_of=original.id)
            return {"data": view(index.task, service)}
        if original.operation == "png" and not request.app.state.capabilities["png"]:
            raise Problem(503, "png_unavailable", "服务器需要安装 Poppler 才能导出 PNG。")
        check_queue(db)
        job = Task(workspace_id=key, operation=original.operation,
                   parameters={**original.parameters, "source_documents": task_sources(documents), "retry_of": original.id})
        db.add(job)
        db.commit()
        response = view(job, service)
        service.executor.submit(service.run_task, job.id)
        return {"data": response}


def owned_artifact(db, key, artifact_id):
    result = db.execute(select(Artifact, Task).join(Task).where(
        Artifact.id == artifact_id, Task.workspace_id == key, Task.status == "succeeded"
    )).one_or_none()
    if result is None:
        raise Problem(404, "not_found", "找不到该产物。")
    return result


@router.get("/artifacts/{artifact_id}/file")
def artifact_file(artifact_id: str, request: Request, download: bool = True,
                  key: str = Depends(owner), db: Session = Depends(session)):
    artifact, job = owned_artifact(db, key, artifact_id)
    name = artifact_name(job, artifact.name)
    suffix = name.rsplit(".", 1)[-1]
    media_type = {"png": "image/png", "txt": "text/plain", "md": "text/markdown"}.get(suffix, "application/pdf")
    return FileResponse(request.app.state.service.artifacts / artifact.id, media_type=media_type,
                        filename=name, content_disposition_type="attachment" if download else "inline",
                        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.post("/artifacts/{artifact_id}/document", status_code=201)
def import_artifact(artifact_id: str, request: Request, key: str = Depends(owner),
                    db: Session = Depends(session)):
    artifact, job = owned_artifact(db, key, artifact_id)
    name = pdf_name(artifact_name(job, artifact.name))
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
