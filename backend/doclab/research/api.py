"""Workspace-owned research discovery endpoints."""

import time
from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..dependencies import owned, owner, session
from ..models import Document, ResearchPaper, ResearchRun, ScholarlyWork, Task, timestamp
from ..service import ACTIVE_TASKS, Problem, check_queue
from .acquisition import DownloadError, MAX_FILE
from .assessment import RULE_VERSION, query_plan
from .providers import normalize
from .workflow import (MAX_ATTEMPTS, STAGES, import_location, limits, open_locations,
                       paper_order, paper_rows, record_import, save_guide)

router = APIRouter(prefix="/research")
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Year = Annotated[int, Field(ge=1500, le=2100)]
USAGE = {"requests": 0, "candidates": 0, "download_attempts": 0, "download_bytes": 0}


class Scope(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    field: Text
    goal: str = Field(default="", max_length=500)
    focus: str = Field(default="", max_length=300)
    year_from: Year | None = None
    year_to: Year | None = None
    depth: Literal["quick", "standard", "deep"] = "standard"
    paper_limit: int = Field(default=16, ge=3, le=36)
    request_limit: int | None = Field(default=None, ge=4, le=36)
    download_policy: Literal["open_access", "metadata"] = "metadata"
    download_limit: int = Field(default=5, ge=0, le=12)
    download_mb: int = Field(default=48, ge=4, le=128)
    index: bool = False
    queries: list[Text] = Field(default_factory=list, max_length=6)

    @field_validator("field")
    @classmethod
    def validate_field(cls, field):
        if not normalize(field):
            raise ValueError("Missing research subject")
        return field

    @field_validator("queries")
    @classmethod
    def validate_queries(cls, queries):
        if any(not normalize(query) for query in queries):
            raise ValueError("Missing query terms")
        return list(dict.fromkeys(queries))

    @model_validator(mode="after")
    def validate_scope(self):
        if self.year_from and self.year_to and self.year_from > self.year_to:
            raise ValueError("Invalid year range")
        if self.download_policy == "metadata":
            self.download_limit = 0
            self.index = False
        return self


class RunInput(Scope):
    consent: Literal[True]


class PaperAcquisition(BaseModel):
    consent: Literal[True]


class PaperEdit(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    category: Annotated[str, StringConstraints(min_length=1, max_length=80)] | None = None
    priority: Literal["优先阅读", "随后阅读", "按需阅读"] | None = None
    position: int | None = Field(default=None, ge=1, le=36)
    tags: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]] | None = Field(
        default=None, max_length=8)


def summary(run, task):
    return {"id": run.id, "field": run.scope["field"], "status": task.status, "error": task.error,
            "task_id": task.id, "created_at": run.created_at, "attempts": run.attempts,
            "completed": run.checkpoint["completed"], "folder_id": run.folder_id, "note_id": run.note_id}


def detail(db, run):
    task = db.get(Task, run.task_id)
    checkpoint = run.checkpoint
    papers = []
    for paper, work in sorted(paper_rows(db, run), key=paper_order):
        status = paper.acquisition
        if not work.document_id and status.get("status") in {"reused", "imported"}:
            status = {**status, "status": "unavailable", "reason": "已从资料库移除"}
        elif work.document_id and status.get("status") not in {"reused", "imported"}:
            status = {**status, "status": "reused", "reason": "已关联工作区中的 PDF"}
        papers.append({"id": work.id, "work": paper.snapshot, "position": paper.position,
                       "evaluation": paper.assessment, "overrides": paper.overrides,
                       "acquisition": status, "document_id": work.document_id,
                       "can_download": bool(open_locations(paper)) and checkpoint["completed"] >= 9})
    retriable = any(paper["acquisition"].get("status") == "failed" and not paper["document_id"] for paper in papers)
    return {**summary(run, task), "scope": run.scope, "plan": checkpoint["plan"], "stages": STAGES,
            "rule": checkpoint.get("rule", RULE_VERSION), "budgets": limits(run.scope), "usage": checkpoint["usage"],
            "totals": checkpoint["totals"], "stage_error": checkpoint.get("stage_error"),
            "warnings": checkpoint["warnings"], "normalized": checkpoint.get("normalized"),
            "relevant": checkpoint.get("relevant"), "papers": papers,
            "can_retry": run.attempts < MAX_ATTEMPTS and (task.status in {"failed", "cancelled"}
                                                        or (task.status == "succeeded" and retriable))}


@router.post("/plan")
def plan(payload: Scope, key: str = Depends(owner)):
    scope = payload.model_dump()
    return {"data": {**query_plan(scope), "budgets": limits(scope)}}


@router.get("")
def list_runs(key: str = Depends(owner), db: Session = Depends(session)):
    rows = db.execute(select(ResearchRun, Task).join(Task, Task.id == ResearchRun.task_id).where(
        ResearchRun.workspace_id == key, Task.workspace_id == key,
    ).order_by(ResearchRun.created_at.desc()).limit(100))
    return {"data": [summary(run, task) for run, task in rows]}


@router.post("", status_code=202)
def create_run(payload: RunInput, request: Request, key: str = Depends(owner), db: Session = Depends(session)):
    service = request.app.state.service
    with service.write_lock:
        check_queue(db)
        if db.scalar(select(Task.id).where(Task.workspace_id == key, Task.operation == "research",
                                          Task.status.in_(ACTIVE_TASKS)).limit(1)):
            raise Problem(409, "research_in_progress", "当前工作区已有领域调研任务。")
        scope = payload.model_dump(exclude={"consent"})
        task = Task(workspace_id=key, operation="research", parameters={"documents": [], "field": scope["field"]})
        db.add(task)
        db.flush()
        checkpoint = {"completed": 0, "plan": query_plan(scope), "actions": [], "records": {},
                      "warnings": {}, "usage": dict(USAGE), "totals": dict(USAGE),
                      "evaluation_year": datetime.now(timezone.utc).year, "rule": RULE_VERSION,
                      "authorized_at": timestamp()}
        run = ResearchRun(workspace_id=key, task_id=task.id, scope=scope, checkpoint=checkpoint)
        db.add(run)
        db.flush()
        task.result = {"research_id": run.id, "research_stage": 0, "research_current": STAGES[0]}
        db.commit()
        response = detail(db, run)
        service.discovery.submit(run.id, task.id)
    return {"data": response}


@router.get("/{run_id}")
def get_run(run_id: str, key: str = Depends(owner), db: Session = Depends(session)):
    return {"data": detail(db, owned(db, ResearchRun, key, run_id))}


def cancel_locked(db, task):
    if task.status in ACTIVE_TASKS:
        task.status = "cancelled"
        task.finished_at = timestamp()
        db.commit()
    elif task.status != "cancelled":
        raise Problem(409, "task_not_cancellable", "这项调研已经结束。")


def retry_locked(service, db, run):
    current = db.get(Task, run.task_id)
    if current.status in ACTIVE_TASKS:
        raise Problem(409, "research_in_progress", "领域调研正在进行。")
    if not detail(db, run)["can_retry"]:
        raise Problem(409, "research_not_retryable", "没有可重试的阶段，或已用完重试额度。")
    if db.scalar(select(Task.id).where(Task.workspace_id == run.workspace_id, Task.operation == "research",
                                      Task.status.in_(ACTIVE_TASKS)).limit(1)):
        raise Problem(409, "research_in_progress", "当前工作区已有领域调研任务。")
    check_queue(db)
    checkpoint = dict(run.checkpoint)
    checkpoint["usage"] = dict(USAGE, candidates=len(checkpoint["records"]))
    checkpoint["stage_error"] = None
    if current.status == "succeeded":
        checkpoint["completed"] = 8
    if checkpoint["completed"] < 3 and not checkpoint["records"]:
        checkpoint["actions"] = []
    task = Task(workspace_id=run.workspace_id, operation="research",
                parameters={**current.parameters, "retry_of": current.id},
                result={"research_id": run.id, "research_stage": checkpoint["completed"],
                        "research_current": STAGES[min(checkpoint["completed"], len(STAGES) - 1)]})
    db.add(task)
    db.flush()
    run.attempts += 1
    run.task_id = task.id
    run.checkpoint = checkpoint
    db.commit()
    service.discovery.submit(run.id, task.id)
    return task


@router.post("/{run_id}/papers/{work_id}/acquire")
def acquire_paper(run_id: str, work_id: str, payload: PaperAcquisition, request: Request,
                  key: str = Depends(owner), db: Session = Depends(session)):
    service = request.app.state.service
    run = owned(db, ResearchRun, key, run_id)
    work = owned(db, ScholarlyWork, key, work_id)
    paper = db.get(ResearchPaper, (run_id, work_id))
    if paper is None:
        raise Problem(404, "not_found", "找不到集合中的论文。")
    if work.document_id:
        document = owned(db, Document, key, work.document_id)
        return {"data": {"document_id": document.id}}
    if run.checkpoint["completed"] < 9 or db.get(Task, run.task_id).status in ACTIVE_TASKS:
        raise Problem(409, "research_in_progress", "请在调研结束后获取 PDF。")
    locations = open_locations(paper)
    if not locations:
        raise Problem(422, "open_pdf_unavailable", "数据源未提供受支持的开放 PDF 位置。")
    folder_id = run.folder_id
    db.close()

    deadline = time.monotonic() + 45
    remaining = MAX_FILE

    def guard():
        seconds = deadline - time.monotonic()
        if seconds <= 0 or service.discovery.stopping.is_set():
            raise DownloadError("获取 PDF 已超时，请重试")
        return seconds

    def consume(length):
        nonlocal remaining
        remaining -= length

    lock = service.discovery.download_lock
    if not lock.acquire(blocking=False):
        raise Problem(429, "download_busy", "正在获取其他 PDF，请稍后重试。")
    try:
        with service.sessions() as current:
            work = owned(current, ScholarlyWork, key, work_id)
            if work.document_id:
                document = owned(current, Document, key, work.document_id)
                return {"data": {"document_id": document.id}}
        reason = "没有可用的开放 PDF"
        for location in locations[:2]:
            if remaining <= 0:
                break
            try:
                document, url = import_location(service, key, paper, folder_id, location,
                                                guard, remaining, consume, deadline)
            except (DownloadError, Problem) as error:
                reason = error.message if isinstance(error, Problem) else str(error)
                continue
            with service.write_lock, service.sessions.begin() as current:
                record = current.get(ResearchPaper, (run_id, work_id))
                record.acquisition = {
                    **record.acquisition, **record_import(current, key, work_id, document.id, location, url)
                }
                current_run = owned(current, ResearchRun, key, run_id)
                if current_run.note_id and current_run.checkpoint["completed"] == len(STAGES):
                    checkpoint = dict(current_run.checkpoint)
                    save_guide(current, current_run, checkpoint, paper_rows(current, current_run))
                    current_run.checkpoint = checkpoint
            return {"data": {"document_id": document.id}}
        raise Problem(502, "open_pdf_failed", f"无法获取开放 PDF。{reason}。")
    finally:
        lock.release()


@router.patch("/{run_id}/papers/{work_id}")
def edit_paper(run_id: str, work_id: str, payload: PaperEdit, request: Request,
               key: str = Depends(owner), db: Session = Depends(session)):
    with request.app.state.service.write_lock:
        run = owned(db, ResearchRun, key, run_id)
        owned(db, ScholarlyWork, key, work_id)
        paper = db.get(ResearchPaper, (run_id, work_id))
        if paper is None:
            raise Problem(404, "not_found", "找不到集合中的论文。")
        if db.get(Task, run.task_id).status in ACTIVE_TASKS:
            raise Problem(409, "research_in_progress", "请在当前调研结束后编辑集合。")
        overrides = dict(paper.overrides)
        for field, value in payload.model_dump(exclude_unset=True).items():
            if value is None:
                overrides.pop(field, None)
            else:
                overrides[field] = value
        paper.overrides = overrides
        db.commit()
        return {"data": detail(db, run)}
