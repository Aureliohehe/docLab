from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .dependencies import owned, owner, session
from .models import Answer, Conversation, Document, Note, timestamp
from .service import Problem

router = APIRouter(prefix="/notes")


class NoteInput(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(default="", max_length=50_000)
    document_id: str | None = Field(default=None, min_length=32, max_length=32)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str):
        if not value.strip():
            raise ValueError("Title is required.")
        return value.strip()


def view(note):
    return {"id": note.id, "title": note.title, "body": note.body,
            "document_id": note.document_id, "answer_id": note.answer_id, "updated_at": note.updated_at}


def list_view(note):
    result = view(note)
    result.pop("body")
    return result


@router.get("")
def list_notes(document_id: str | None = None, key: str = Depends(owner), db: Session = Depends(session)):
    query = select(Note).where(Note.workspace_id == key)
    if document_id:
        owned(db, Document, key, document_id)
        query = query.where(Note.document_id == document_id)
    return {"data": [list_view(item) for item in db.scalars(query.order_by(Note.updated_at.desc()))]}


@router.get("/{note_id}")
def get_note(note_id: str, key: str = Depends(owner), db: Session = Depends(session)):
    return {"data": view(owned(db, Note, key, note_id))}


@router.post("", status_code=201)
def create_note(payload: NoteInput, request: Request, key: str = Depends(owner), db: Session = Depends(session)):
    with request.app.state.service.write_lock:
        if payload.document_id:
            owned(db, Document, key, payload.document_id)
        note = Note(workspace_id=key, **payload.model_dump())
        db.add(note)
        db.commit()
        return {"data": view(note)}


@router.patch("/{note_id}")
def edit_note(note_id: str, payload: NoteInput, request: Request,
              key: str = Depends(owner), db: Session = Depends(session)):
    with request.app.state.service.write_lock:
        note = owned(db, Note, key, note_id)
        if payload.document_id:
            owned(db, Document, key, payload.document_id)
        note.title = payload.title
        note.body = payload.body
        note.document_id = payload.document_id
        note.updated_at = timestamp()
        db.commit()
        return {"data": view(note)}


@router.delete("/{note_id}", status_code=204)
def remove_note(note_id: str, request: Request, key: str = Depends(owner), db: Session = Depends(session)):
    with request.app.state.service.write_lock:
        db.delete(owned(db, Note, key, note_id))
        db.commit()


@router.post("/from-answer/{answer_id}")
def save_as_note(answer_id: str, request: Request, key: str = Depends(owner), db: Session = Depends(session)):
    with request.app.state.service.write_lock:
        pair = db.execute(select(Answer, Conversation.document_id)
                          .join(Conversation, Conversation.id == Answer.conversation_id)
                          .join(Document, Document.id == Conversation.document_id)
                          .where(Answer.id == answer_id, Document.workspace_id == key)).one_or_none()
        if pair is None:
            raise Problem(404, "not_found", "找不到该回答。")
        answer, document_id = pair
        existing = db.scalar(select(Note).where(Note.workspace_id == key, Note.answer_id == answer_id))
        if existing:
            return {"data": view(existing)}
        citations = {part["id"]: part for part in answer.parts if isinstance(part, dict)}
        body = "".join(part if isinstance(part, str) else f"【{part['id']}】" for part in answer.parts)
        if citations:
            body += "\n\n## 原文引用\n\n"
            for item in citations.values():
                page = item["page_number"]
                body += f"- {item['id']}：[第 {page} 页](/reader/{document_id}?page={page})\n\n"
                body += "\n".join("> " + line for line in item["content"].splitlines()) + "\n\n"
        note = Note(workspace_id=key, document_id=document_id, answer_id=answer.id,
                    title=answer.question[:120], body=body)
        db.add(note)
        db.commit()
        return {"data": view(note)}
