import re
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .dependencies import owned, owner, session
from .models import Answer, Conversation, Document, Note, identifier, timestamp
from .service import Problem

router = APIRouter(prefix="/notes")
source_link = re.compile(r"\[第 (\d{1,6}) 页\]\(/reader/([a-f0-9]{32})\?page=\1\)[ \t]*\n\n((?:>[^\n]*(?:\n|$))+)")
Coordinate = Annotated[float, Field(ge=0, le=1)]


class SourceRect(BaseModel):
    x: Coordinate
    y: Coordinate
    width: Coordinate
    height: Coordinate

    @model_validator(mode="after")
    def inside_page(self):
        if self.x + self.width > 1.00001 or self.y + self.height > 1.00001:
            raise ValueError("Source position must be within the page.")
        return self


class SourceInput(BaseModel):
    page: int = Field(ge=1)
    text: str = Field(min_length=1, max_length=2400)
    chapter: str | None = Field(default=None, max_length=240)
    rects: list[SourceRect] = Field(default_factory=list, max_length=150)


class NoteInput(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(default="", max_length=50_000)
    document_id: str | None = Field(default=None, min_length=32, max_length=32)
    favorite: bool = False
    tags: list[Annotated[str, Field(min_length=1, max_length=24)]] = Field(default_factory=list, max_length=12)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str):
        if not value.strip():
            raise ValueError("Title is required.")
        return value.strip()

    @field_validator("tags")
    @classmethod
    def clean_tags(cls, value: list[str]):
        return list(dict.fromkeys(tag.strip() for tag in value if tag.strip()))


class NoteCreate(NoteInput):
    client_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    source: SourceInput | None = None


def make_source(document_id, page, text, *, source_id=None, chapter=None, rects=None):
    return {"id": source_id or identifier(), "document_id": document_id, "page": page, "text": text,
            "chapter": chapter, "rects": rects or []}


def references(note, document):
    if note.sources is not None:
        return note.sources
    if document is None:
        return []
    result = []
    for index, match in enumerate(source_link.finditer(note.body[:50_000])):
        number, document_id, quote = match.groups()
        page = int(number)
        if document_id != document.id or not 1 <= page <= document.pages:
            continue
        text = "\n".join(line.removeprefix(">").lstrip() for line in quote.splitlines())
        result.append(make_source(document_id, page, text[:2400], source_id=f"legacy-{index}"))
        if len(result) >= 30:
            break
    return result


def note_view(note, document, *, summary=False):
    sources = references(note, document)
    origin = note.origin or ("excerpt" if sources else "personal")
    result = {"id": note.id, "title": note.title, "document_id": note.document_id,
              "answer_id": note.answer_id, "updated_at": note.updated_at, "favorite": note.favorite,
              "tags": note.tags or [], "origin": origin}
    if summary:
        preview = note.body or (sources[0]["text"] if sources else "")
        excerpt = re.sub(r"\[([^\]]+)\]\([^\s)]+\)", r"\1", preview[:600])
        excerpt = re.sub(r"(?m)^[>#*-]+\s*", "", excerpt)
        result["excerpt"] = " ".join(excerpt.split())[:160]
    else:
        result.update(body=note.body, sources=sources)
    return result


@router.get("")
def list_notes(document_id: str | None = None, key: str = Depends(owner), db: Session = Depends(session)):
    query = select(Note, Document).outerjoin(Document, (Document.id == Note.document_id) & (Document.workspace_id == key))
    query = query.where(Note.workspace_id == key)
    if document_id:
        owned(db, Document, key, document_id)
        query = query.where(Note.document_id == document_id)
    return {"data": [note_view(item, doc, summary=True) for item, doc in db.execute(query.order_by(Note.updated_at.desc()))]}


@router.get("/body-matches")
def match_note_bodies(q: Annotated[str, Query(min_length=1, max_length=500)],
                      key: str = Depends(owner), db: Session = Depends(session)):
    needle = q.strip().lower()
    if not needle:
        return {"data": []}
    ids = select(Note.id).where(Note.workspace_id == key, func.instr(func.lower(Note.body), needle) > 0)
    return {"data": list(db.scalars(ids))}


@router.get("/{note_id}")
def get_note(note_id: str, key: str = Depends(owner), db: Session = Depends(session)):
    note = owned(db, Note, key, note_id)
    doc = owned(db, Document, key, note.document_id) if note.document_id else None
    return {"data": note_view(note, doc)}


@router.post("", status_code=201)
def create_note(payload: NoteCreate, request: Request, key: str = Depends(owner), db: Session = Depends(session)):
    with request.app.state.service.write_lock:
        doc = owned(db, Document, key, payload.document_id) if payload.document_id else None
        if payload.client_id:
            existing = db.get(Note, payload.client_id)
            if existing is not None:
                if existing.workspace_id != key:
                    raise Problem(409, "note_id_in_use", "无法创建笔记，请重新新建。")
                current_doc = owned(db, Document, key, existing.document_id) if existing.document_id else None
                return {"data": note_view(existing, current_doc)}
        note = Note(id=payload.client_id or identifier(), workspace_id=key,
                    **payload.model_dump(exclude={"source", "client_id"}))
        if payload.source:
            if doc is None or payload.source.page > doc.pages:
                raise Problem(422, "invalid_source", "请选择关联文档中的有效页码。")
            source = payload.source.model_dump()
            note.origin = "excerpt"
            note.sources = [make_source(doc.id, **source)]
        db.add(note)
        db.commit()
        return {"data": note_view(note, doc)}


@router.patch("/{note_id}")
def edit_note(note_id: str, payload: NoteInput, request: Request,
              key: str = Depends(owner), db: Session = Depends(session)):
    with request.app.state.service.write_lock:
        note = owned(db, Note, key, note_id)
        doc = owned(db, Document, key, payload.document_id) if payload.document_id else None
        if note.sources is None and note.document_id:
            old_doc = owned(db, Document, key, note.document_id)
            legacy = references(note, old_doc)
            if legacy:
                note.sources = legacy
                note.origin = note.origin or "excerpt"
        for field in ("title", "body", "document_id"):
            setattr(note, field, getattr(payload, field))
        for field in ("favorite", "tags"):
            if field in payload.model_fields_set:
                setattr(note, field, getattr(payload, field))
        note.updated_at = timestamp()
        db.commit()
        return {"data": note_view(note, doc)}


@router.delete("/{note_id}", status_code=204)
def remove_note(note_id: str, request: Request, key: str = Depends(owner), db: Session = Depends(session)):
    with request.app.state.service.write_lock:
        db.delete(owned(db, Note, key, note_id))
        db.commit()


@router.post("/from-answer/{answer_id}")
def save_as_note(answer_id: str, request: Request, key: str = Depends(owner), db: Session = Depends(session)):
    with request.app.state.service.write_lock:
        pair = db.execute(select(Answer, Document)
                          .join(Conversation, Conversation.id == Answer.conversation_id)
                          .join(Document, Document.id == Conversation.document_id)
                          .where(Answer.id == answer_id, Document.workspace_id == key)).one_or_none()
        if pair is None:
            raise Problem(404, "not_found", "找不到该回答。")
        answer, doc = pair
        existing = db.scalar(select(Note).where(Note.workspace_id == key, Note.answer_id == answer_id))
        if existing:
            return {"data": note_view(existing, doc)}
        citations = {part["id"]: part for part in answer.parts if isinstance(part, dict)}
        response = "".join(part if isinstance(part, str) else f"【{part['id']}】" for part in answer.parts)
        quoted_response = "\n".join("> " + line for line in response.splitlines())
        body = f"## 研究助手生成\n\n{quoted_response}\n\n## 我的笔记\n\n"
        sources = [make_source(doc.id, item["page_number"], item["content"][:2400])
                   for item in citations.values() if 1 <= item["page_number"] <= doc.pages]
        note = Note(workspace_id=key, document_id=doc.id, answer_id=answer.id, origin="assistant",
                    sources=sources, title=answer.question[:120], body=body[:50_000])
        db.add(note)
        db.commit()
        return {"data": note_view(note, doc)}
