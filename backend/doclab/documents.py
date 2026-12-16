import re
from hashlib import sha256

from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .dependencies import owned, owner, session
from .models import Document, DocumentIndex, Folder, Tag, Task, identifier
from .pdf_worker import MAX_BYTES
from .schemas import DocumentInput, FolderInput
from .service import ACTIVE_TASKS, Problem

router = APIRouter()


def clean_name(name: str, limit: int) -> str:
    return re.sub(r"[\x00-\x1f\x7f]", "", name).strip()[:limit]


def pdf_name(name: str) -> str:
    name = clean_name(name.replace("\\", "/").rsplit("/", 1)[-1], 400)
    if not name.lower().endswith(".pdf") or not name[:-4].strip(". "):
        raise Problem(422, "invalid_name", "文件名必须以 .pdf 结尾。")
    return name[:-4][:176] + ".pdf"


def view(document: Document):
    return {"id": document.id, "name": document.name, "size": document.size, "pages": document.pages,
            "favorite": document.favorite, "folder_id": document.folder_id,
            "tags": [tag.name for tag in document.tags], "created_at": document.created_at}


@router.get("/documents")
def documents(q: str = "", folder: str = "", tag: str = "", favorite: bool = False, include_index: bool = False,
              key: str = Depends(owner), db: Session = Depends(session)):
    query = select(Document).where(Document.workspace_id == key)
    if q.strip():
        text = q.strip()[:180]
        query = query.where(Document.name.icontains(text, autoescape=True) |
                            Document.tags.any(Tag.name.icontains(text, autoescape=True)))
    if folder:
        query = query.where(Document.folder_id == folder)
    if tag:
        query = query.where(Document.tags.any(Tag.name == tag))
    if favorite:
        query = query.where(Document.favorite.is_(True))
    query = query.order_by(Document.created_at.desc())
    if not include_index:
        return {"data": [view(doc) for doc in db.scalars(query)]}
    query = (query.add_columns(Task.status, DocumentIndex.chunk_count, DocumentIndex.method)
             .outerjoin(DocumentIndex, DocumentIndex.document_id == Document.id)
             .outerjoin(Task, (Task.id == DocumentIndex.task_id) & (Task.workspace_id == Document.workspace_id)))
    return {"data": [{**view(doc), "index": {"status": status, "chunk_count": chunks, "method": method}
                      if status is not None else None} for doc, status, chunks, method in db.execute(query)]}


@router.post("/documents", status_code=201)
def upload(request: Request, file: UploadFile = File(), key: str = Depends(owner),
           db: Session = Depends(session)):
    name = pdf_name(file.filename or "")
    if file.content_type not in ("application/pdf", "application/octet-stream"):
        raise Problem(415, "invalid_type", "请选择 PDF 文件。")
    return {"data": view(store_pdf(request.app.state.service, db, key, name, file.file))}


def store_pdf(service, db, key, name, source, document_id=None, *, reuse_content=False,
              folder_id=None, labels=(), deadline=None, on_store=None):
    document_id = document_id or identifier()
    staged = service.staging / f"{identifier()}.upload"
    target = service.originals / document_id
    size = 0
    digest = sha256()
    try:
        with staged.open("xb") as stream:
            while block := source.read(1024 * 1024):
                size += len(block)
                if size > MAX_BYTES:
                    raise Problem(413, "file_too_large", "单份 PDF 限制为 40 MB。")
                digest.update(block)
                stream.write(block)
        payload = {"operation": "inspect", "sources": [str(staged)]}
        pages = service.pdf(payload, deadline=deadline) if deadline is not None else service.pdf(payload)
        with service.write_lock:
            existing = db.get(Document, document_id)
            if existing and existing.workspace_id == key:
                return existing
            if existing:
                raise Problem(409, "document_conflict", "无法为 PDF 分配文档编号，请重试。")
            if folder_id:
                owned(db, Folder, key, folder_id)
            checksum = digest.hexdigest()
            document = None
            if reuse_content:
                document = db.scalar(select(Document).where(
                    Document.workspace_id == key, Document.sha256 == checksum,
                ).order_by(Document.created_at, Document.id).limit(1))
            created = document is None
            if created:
                document = Document(id=document_id, workspace_id=key, name=name, size=size, pages=pages,
                                    folder_id=folder_id, sha256=checksum)
                staged.replace(target)
                db.add(document)
            try:
                for label in labels:
                    if len(document.tags) >= 12:
                        break
                    tag = db.scalar(select(Tag).where(Tag.workspace_id == key, Tag.name == label))
                    if tag is None:
                        tag = Tag(workspace_id=key, name=label)
                        db.add(tag)
                    if tag not in document.tags:
                        document.tags.append(tag)
                if on_store:
                    on_store(db, document)
                db.commit()
            except Exception:
                if created:
                    target.unlink(missing_ok=True)
                raise
            return document
    finally:
        staged.unlink(missing_ok=True)


@router.get("/documents/{document_id}")
def document(document_id: str, key: str = Depends(owner), db: Session = Depends(session)):
    return {"data": view(owned(db, Document, key, document_id))}


@router.patch("/documents/{document_id}")
def edit_document(document_id: str, payload: DocumentInput, request: Request,
                  key: str = Depends(owner), db: Session = Depends(session)):
    service = request.app.state.service
    with service.write_lock:
        doc = owned(db, Document, key, document_id)
        if payload.name is not None:
            doc.name = pdf_name(payload.name)
        if payload.favorite is not None:
            doc.favorite = payload.favorite
        if "folder_id" in payload.model_fields_set:
            doc.folder_id = owned(db, Folder, key, payload.folder_id).id if payload.folder_id else None
        if payload.tags is not None:
            names = sorted(set(clean_name(name, 32) for name in payload.tags) - {""})
            tags = {tag.name: tag for tag in db.scalars(select(Tag).where(
                Tag.workspace_id == key, Tag.name.in_(names)
            ))}
            doc.tags = [tags.get(name) or Tag(workspace_id=key, name=name) for name in names]
        db.commit()
        return {"data": view(doc)}


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(document_id: str, request: Request, key: str = Depends(owner),
                    db: Session = Depends(session)):
    service = request.app.state.service
    with service.write_lock:
        doc = owned(db, Document, key, document_id)
        active = db.scalars(select(Task).where(Task.workspace_id == key, Task.status.in_(ACTIVE_TASKS)))
        if any(document_id in task.parameters["documents"] for task in active):
            raise Problem(409, "document_in_use", "文档正在处理，请在任务完成后删除。")
        db.delete(doc)
        db.commit()
        (service.originals / document_id).unlink(missing_ok=True)


@router.get("/documents/{document_id}/file")
def document_file(document_id: str, request: Request, download: bool = False,
                  key: str = Depends(owner), db: Session = Depends(session)):
    doc = owned(db, Document, key, document_id)
    return FileResponse(request.app.state.service.originals / doc.id, media_type="application/pdf",
                        filename=doc.name, content_disposition_type="attachment" if download else "inline",
                        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.get("/folders")
def folders(key: str = Depends(owner), db: Session = Depends(session)):
    return {"data": [{"id": f.id, "name": f.name} for f in db.scalars(
        select(Folder).where(Folder.workspace_id == key).order_by(Folder.name)
    )]}


@router.post("/folders", status_code=201)
def create_folder(payload: FolderInput, request: Request, key: str = Depends(owner),
                  db: Session = Depends(session)):
    name = clean_name(payload.name, 60)
    if not name:
        raise Problem(422, "invalid_name", "请输入文件夹名称。")
    with request.app.state.service.write_lock:
        if db.scalar(select(Folder).where(Folder.workspace_id == key, Folder.name == name)):
            raise Problem(409, "duplicate_folder", "已存在同名文件夹。")
        folder = Folder(workspace_id=key, name=name)
        db.add(folder)
        db.commit()
        return {"data": {"id": folder.id, "name": name}}
