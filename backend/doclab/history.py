"""Persist completed responses and verified citation snapshots."""
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from .dependencies import owned, owner, session
from .models import Answer, Conversation, Document, timestamp
from .service import Problem

router = APIRouter()


def get_conversation(db, document_id, conversation_id):
    conversation = db.get(Conversation, conversation_id)
    if conversation is None or conversation.document_id != document_id:
        raise Problem(404, "not_found", "找不到该会话。")
    return conversation


def summary(conversation):
    return {"id": conversation.id, "title": conversation.title, "updated_at": conversation.updated_at}


def answer_view(answer):
    return {"id": answer.id, "conversation_id": answer.conversation_id, "question": answer.question,
            "mode": answer.mode, "page": answer.page, "parts": answer.parts, "selected_text": answer.selected_text,
            "sent_chunks": answer.sent_chunks, "total_chunks": answer.total_chunks, "created_at": answer.created_at}


class AnswerDraft:
    def __init__(self):
        self.parts = []

    def append(self, event, data):
        if event == "delta":
            text = data["text"]
            if self.parts and isinstance(self.parts[-1], str):
                self.parts[-1] += text
            else:
                self.parts.append(text)
        elif event == "citation":
            self.parts.append(data)

    def has_text(self):
        return any(isinstance(part, str) and part.strip() for part in self.parts)


def context(db, conversation_id, page):
    if not conversation_id:
        return []
    query = select(Answer).where(Answer.conversation_id == conversation_id, Answer.page == page,
                                 Answer.mode == "question").order_by(Answer.created_at.desc()).limit(2)
    results = list(db.scalars(query))
    return [{"question": answer.question, "answer": "".join(part for part in answer.parts
             if isinstance(part, str))[:1800]} for answer in reversed(results)]


def save_answer(service, document_id, key, payload, question, parts, source_count, total):
    with service.write_lock, service.sessions.begin() as db:
        owned(db, Document, key, document_id)
        if payload.conversation_id:
            conversation = get_conversation(db, document_id, payload.conversation_id)
            conversation.updated_at = timestamp()
        else:
            conversation = Conversation(document_id=document_id, title=question[:100])
            db.add(conversation)
            db.flush()
        answer = Answer(conversation_id=conversation.id, question=question, mode=payload.mode,
                        page=payload.page, selected_text=payload.selected_text, parts=parts,
                        sent_chunks=source_count, total_chunks=total)
        db.add(answer)
        db.flush()
        return answer_view(answer)


@router.get("/documents/{document_id}/conversations")
def conversations(document_id: str, key: str = Depends(owner), db: Session = Depends(session)):
    doc = owned(db, Document, key, document_id)
    query = select(Conversation).where(Conversation.document_id == doc.id).order_by(
        Conversation.updated_at.desc()).limit(50)
    return {"data": [summary(item) for item in db.scalars(query)]}


@router.get("/documents/{document_id}/conversations/{conversation_id}")
def conversation_detail(document_id: str, conversation_id: str,
                        key: str = Depends(owner), db: Session = Depends(session)):
    doc = owned(db, Document, key, document_id)
    conversation = get_conversation(db, doc.id, conversation_id)
    query = select(Answer).where(Answer.conversation_id == conversation.id).order_by(Answer.created_at.desc())
    return {"data": {"conversation": summary(conversation), "answers": [answer_view(item) for item in db.scalars(query)]}}
