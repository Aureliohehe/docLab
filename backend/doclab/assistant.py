import json
import re
from functools import partial
from typing import Literal

from anyio import to_thread
from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .dependencies import owned, owner, session
from .evidence_ranking import cover_question_parts, rerank_candidates
from .history import AnswerDraft, context, get_conversation, save_answer
from .model_client import ModelFailure, answer_tokens
from .workspace_models import resolve_model
from .models import Document, DocumentChunk, DocumentIndex, Task
from .question_evidence import EvidenceStatus, assess_question_evidence
from .retrieval import evidence, relevant, summary_sample
from .service import ACTIVE_TASKS, Problem, check_queue, task_sources
from .settings import OCR_MAX_PAGES, preferences

router = APIRouter()
CITATION = re.compile(r"\[S([0-9]{1,20})\]")


class SearchInput(BaseModel):
    question: str = Field(default="", max_length=1000)
    page: int | None = Field(default=None, ge=1)
    mode: Literal["question", "summary"] = "question"

    @field_validator("question")
    @classmethod
    def trim_question(cls, value: str):
        return value.strip()


class AnalysisInput(SearchInput):
    consent_destination: str = Field(min_length=1, max_length=512)
    consent_model_revision: str | None = Field(default=None, max_length=32)
    conversation_id: str | None = Field(default=None, max_length=32)
    mode: Literal["question", "summary", "explain", "translate"] = "question"
    selected_text: str | None = Field(default=None, min_length=1, max_length=500)
    target_language: Literal["中文", "English"] = "中文"


def index_state(index: DocumentIndex | None):
    return {"status": index.task.status if index else "missing",
            "error": index.task.error if index else None,
            "chunk_count": index.chunk_count if index else 0,
            "indexed_at": index.indexed_at if index else None,
            "method": index.method if index else None}


@router.get("/assistant/config")
def config(request: Request, key: str = Depends(owner), db: Session = Depends(session)):
    model = resolve_model(request, db, key, credentials=False)
    data = {"available": model is not None, "destination": model.destination if model else None}
    if model and model.revision:
        data["revision"] = model.revision
    return {"data": data}


@router.get("/documents/{document_id}/index")
def get_index(document_id: str, key: str = Depends(owner), db: Session = Depends(session)):
    doc = owned(db, Document, key, document_id)
    return {"data": index_state(db.get(DocumentIndex, doc.id))}


@router.post("/documents/{document_id}/index", status_code=202)
def index_document(document_id: str, request: Request, method: Literal["text", "ocr"] = "text",
                   key: str = Depends(owner),
                   db: Session = Depends(session)):
    service = request.app.state.service
    with service.write_lock:
        doc = owned(db, Document, key, document_id)
        index = queue_document_index(request, db, key, doc, "ocr" if method == "ocr" else "index")
        return {"data": index_state(index)}


def queue_document_index(request, db, key, doc, operation, *, language=None, retry_of=None):
    """Queue an index under the service write lock, keeping previous searchable text."""
    service = request.app.state.service
    index = db.get(DocumentIndex, doc.id)
    if index and index.task.status in ACTIVE_TASKS:
        if retry_of:
            raise Problem(409, "index_in_progress", "这份文档已有索引任务正在处理。")
        return index
    check_queue(db)
    task = prepare_document_index(db, key, doc, operation, language=language, retry_of=retry_of,
                                  request=request, index=index)
    db.commit()
    service.executor.submit(service.run_task, task.id)
    return db.get(DocumentIndex, doc.id)


def prepare_document_index(db, key, doc, operation, *, language=None, retry_of=None, request=None, index=None):
    parameters = {"documents": [doc.id], "source_documents": task_sources([doc])}
    if retry_of:
        parameters["retry_of"] = retry_of
    if operation == "ocr":
        options = preferences(request, key, db)
        language = language or options["ocr_language"]
        if language not in options["ocr_languages"]:
            raise Problem(503, "ocr_unavailable", "此任务所需的 OCR 语言尚未启用。")
        if doc.pages > OCR_MAX_PAGES:
            raise Problem(422, "ocr_too_large", f"OCR 每次最多识别 {OCR_MAX_PAGES} 页，请先拆分文档。")
        parameters["language"] = language
    task = Task(workspace_id=key, operation=operation, parameters=parameters)
    db.add(task)
    if index is None:
        index = DocumentIndex(document_id=doc.id, task=task)
        db.add(index)
    else:
        index.task = task
    return task


def select_evidence(doc: Document, payload: SearchInput, db: Session):
    if payload.page is not None and payload.page > doc.pages:
        raise Problem(422, "invalid_page", "请选择文档中的有效页码。")
    if payload.mode == "question" and not payload.question:
        raise Problem(422, "empty_question", "请输入问题或检索关键词。")
    index = db.get(DocumentIndex, doc.id)
    if not index or not index.indexed_at:
        raise Problem(409, "index_required", "请先建立文档索引。")
    statement = select(DocumentChunk).where(DocumentChunk.document_id == doc.id)
    if payload.page is not None:
        statement = statement.where(DocumentChunk.page_number == payload.page)
    chunks = list(db.scalars(statement.order_by(DocumentChunk.page_number, DocumentChunk.position)))
    if payload.mode in ("explain", "translate"):
        if not payload.page or not payload.selected_text or not payload.selected_text.strip():
            raise Problem(422, "selection_required", "请先选择本页正文。")
        snippet = payload.selected_text.strip()
        normalized = "".join(snippet.split())
        for chunk in chunks:
            if normalized in "".join(chunk.content.split()):
                source = evidence([chunk])[0]
                source["content"] = snippet
                return [source], 1
        raise Problem(422, "selection_mismatch", "未能在本页索引中验证选区，请尝试更短的连续文字。")
    if payload.mode == "summary":
        chosen = summary_sample(chunks)
    else:
        ranked = rerank_candidates(payload.question, relevant(chunks, payload.question))
        chosen = cover_question_parts(payload.question, chunks, ranked)
    return evidence(chosen), len(chunks)


@router.post("/documents/{document_id}/evidence")
def search(document_id: str, payload: SearchInput, key: str = Depends(owner), db: Session = Depends(session)):
    doc = owned(db, Document, key, document_id)
    sources, total = select_evidence(doc, payload, db)
    return {"data": {"sources": sources, "total_chunks": total}}


def sse(event: str, payload):
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


class CitationStream:
    def __init__(self, sources):
        self.sources = {item["id"]: item for item in sources}
        self.pending = ""
        self.citation_count = 0

    def feed(self, text: str, *, final: bool = False):
        self.pending += text
        body = self.pending
        self.pending = ""
        if not final:
            start = body.rfind("[")
            if start >= 0 and re.fullmatch(r"\[(?:S[0-9]{0,20})?", body[start:]):
                self.pending = body[start:]
                body = body[:start]
        elif re.search(r"\[S[0-9]*$", body):
            body = re.sub(r"\[S[0-9]*$", "", body)

        cursor = 0
        for item in CITATION.finditer(body):
            if item.start() > cursor:
                yield "delta", {"text": body[cursor:item.start()]}
            source = self.sources.get("S" + item[1])
            if source and self.citation_count < 40:
                self.citation_count += 1
                yield "citation", source
            cursor = item.end()
        if cursor < len(body):
            yield "delta", {"text": body[cursor:]}


@router.post("/documents/{document_id}/analysis")
def analysis(document_id: str, payload: AnalysisInput, request: Request,
             key: str = Depends(owner), db: Session = Depends(session)):
    doc = owned(db, Document, key, document_id)
    model = resolve_model(request, db, key)
    if not model:
        raise Problem(503, "ai_unavailable", "请在工作区设置中配置模型后再使用 AI。")
    if payload.consent_destination != model.destination or payload.consent_model_revision != model.revision:
        raise Problem(409, "model_destination_changed", "模型配置已变更，请重新确认发送范围。")
    if payload.conversation_id:
        get_conversation(db, doc.id, payload.conversation_id)
    previous = context(db, payload.conversation_id, payload.page) if payload.mode == "question" else []
    sources, total = select_evidence(doc, payload, db)
    db.close()
    service = request.app.state.service
    slots = request.app.state.model_slots

    async def stream():
        status = EvidenceStatus.SUFFICIENT
        if sources and payload.mode == "question":
            status = assess_question_evidence(payload.question, [source["content"] for source in sources])
        can_send = status is EvidenceStatus.SUFFICIENT
        yield sse("coverage", {"sent_chunks": len(sources) if can_send else 0, "total_chunks": total})
        if not sources or not can_send:
            if status is EvidenceStatus.PARTIAL:
                message = "检索到的片段只能回答部分问题，未调用模型。请缩小问题范围，或点击「查找原文」核对片段。"
            elif status is EvidenceStatus.INSUFFICIENT:
                message = "检索到的片段不足以回答这个问题，未调用模型。可点击「查找原文」核对片段。"
            else:
                message = "所选范围内没有找到可用证据，未调用模型。"
            yield sse("empty", {"message": message})
            yield sse("done", {})
            return
        if slots.locked():
            yield sse("error", {"message": "模型请求繁忙，请稍后重试。"})
            return
        async with slots:
            citations = CitationStream(sources)
            draft = AnswerDraft()
            question = {
                "question": payload.question,
                "summary": "总结提供的文档片段",
                "explain": "解释选中文字",
                "translate": f"将选中文字翻译为 {payload.target_language}",
            }[payload.mode]
            try:
                async for text in answer_tokens(model, question, sources, payload.mode, previous):
                    for event, data in citations.feed(text):
                        draft.append(event, data)
                        yield sse(event, data)
                for event, data in citations.feed("", final=True):
                    draft.append(event, data)
                    yield sse(event, data)
            except ModelFailure as error:
                yield sse("error", {"message": str(error)})
                return
            if not draft.has_text():
                yield sse("error", {"message": "模型没有返回可保存的正文。"})
                return
            try:
                saved = await to_thread.run_sync(partial(save_answer, service, document_id, key, payload,
                                                         question, draft.parts, len(sources), total))
            except Exception:
                yield sse("error", {"message": "未能保存回答，请确认文档仍在工作区后重试。"})
                return
            yield sse("done", {"answer_id": saved["id"], "conversation_id": saved["conversation_id"]})

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
