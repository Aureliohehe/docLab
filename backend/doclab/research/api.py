"""Workspace-owned research discovery endpoints."""

import json
import time
from datetime import datetime, timezone
from hashlib import sha256
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..dependencies import owned, owner, session
from ..models import (Document, Note, ResearchMembership, ResearchPaper, ResearchProject,
                      ResearchProjectNote, ResearchRun, ScholarlyWork, Task, timestamp)
from ..service import ACTIVE_TASKS, Problem, check_queue
from .acquisition import DownloadError, MAX_FILE
from .assessment import RULE_VERSION, query_plan
from .providers import normalize
from .projects import memberships, project_notes
from .workflow import (MAX_ATTEMPTS, STAGES, import_location, limits, open_locations,
                       paper_order, paper_rows, save_guide)

router = APIRouter(prefix="/research")
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Year = Annotated[int, Field(ge=1500, le=2100)]
Identifier = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]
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
    project_id: Identifier | None = None
    request_id: Identifier | None = None
    strategy: Literal["discovery", "new", "directions", "citations", "refresh"] = "discovery"
    seed_id: Identifier | None = None
    remember_scope: bool = False


class PaperAcquisition(BaseModel):
    consent: Literal[True]


class PaperEdit(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    category: Annotated[str, StringConstraints(min_length=1, max_length=80)] | None = None
    priority: Literal["优先阅读", "随后阅读", "按需阅读"] | None = None
    position: int | None = Field(default=None, ge=1, le=36)
    tags: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]] | None = Field(
        default=None, max_length=8)


class MembershipEdit(PaperEdit):
    position: int | None = Field(default=None, ge=1, le=1000000)
    reading_state: Literal["unread", "reading", "read"] | None = None


def summary(run, task):
    return {"id": run.id, "field": run.scope["field"], "status": task.status, "error": task.error,
            "task_id": task.id, "created_at": run.created_at, "finished_at": task.finished_at, "attempts": run.attempts,
            "completed": run.checkpoint["completed"], "warning_count": len(run.checkpoint["warnings"]),
            "folder_id": run.folder_id, "note_id": run.note_id, "project_id": run.project_id,
            "strategy": run.checkpoint.get("strategy", "discovery")}


def paper_view(paper, work, completed, overrides):
    status = paper.acquisition
    if not work.document_id and status.get("status") in {"reused", "imported"}:
        status = {**status, "status": "unavailable", "reason": "已从资料库移除"}
    elif work.document_id and status.get("status") not in {"reused", "imported"}:
        status = {**status, "status": "reused", "reason": "已关联工作区中的 PDF"}
    return {"id": work.id, "work": paper.snapshot, "position": paper.position, "run_id": paper.run_id,
            "evaluation": paper.assessment, "overrides": overrides, "acquisition": status,
            "document_id": work.document_id, "can_download": bool(open_locations(paper)) and completed >= 9}


def detail(db, run):
    task = db.get(Task, run.task_id)
    checkpoint = run.checkpoint
    papers = []
    for paper, work in sorted(paper_rows(db, run), key=paper_order):
        papers.append(paper_view(paper, work, checkpoint["completed"], paper.overrides))
    retriable = any(paper["acquisition"].get("status") == "failed" and not paper["document_id"] for paper in papers)
    return {**summary(run, task), "scope": run.scope, "plan": checkpoint["plan"], "stages": STAGES,
            "rule": checkpoint.get("rule", RULE_VERSION), "budgets": limits(run.scope), "usage": checkpoint["usage"],
            "totals": checkpoint["totals"], "stage_error": checkpoint.get("stage_error"),
            "warnings": checkpoint["warnings"], "normalized": checkpoint.get("normalized"),
            "relevant": checkpoint.get("relevant"), "papers": papers, "changes": run.changes,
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
        digest = sha256(json.dumps(payload.model_dump(), sort_keys=True).encode()).hexdigest() if payload.request_id else None
        if payload.request_id:
            previous = db.scalar(select(ResearchRun).where(
                ResearchRun.workspace_id == key, ResearchRun.request_id == payload.request_id))
            if previous:
                if previous.checkpoint.get("request_digest") != digest:
                    raise Problem(409, "research_request_conflict", "此请求编号已用于不同的调研设置。")
                return {"data": detail(db, previous)}
        check_queue(db)
        if db.scalar(select(Task.id).where(Task.workspace_id == key, Task.operation == "research",
                                          Task.status.in_(ACTIVE_TASKS)).limit(1)):
            raise Problem(409, "research_in_progress", "当前工作区已有领域调研任务。")
        scope = payload.model_dump(exclude={"consent", "project_id", "request_id", "strategy", "seed_id", "remember_scope"})
        project = owned(db, ResearchProject, key, payload.project_id) if payload.project_id else None
        if not project and payload.strategy != "discovery":
            raise Problem(422, "research_project_required", "请先选择要继续调研的项目。")
        if payload.strategy == "citations":
            seed = db.get(ResearchMembership, (project.id, payload.seed_id)) if payload.seed_id else None
            if seed is None:
                raise Problem(422, "research_seed_required", "请选择本项目中的一篇核心论文。")
        since = None
        if project is None:
            project = ResearchProject(workspace_id=key, scope=dict(scope))
            db.add(project)
            db.flush()
        else:
            if scope["field"] != project.scope["field"]:
                raise Problem(422, "research_field_mismatch", "继续调研时请沿用项目的研究领域。")
            if payload.remember_scope:
                project.scope = dict(scope)
            if payload.strategy == "new":
                since = db.scalar(select(ResearchRun.created_at).join(Task, Task.id == ResearchRun.task_id).where(
                    ResearchRun.project_id == project.id, ResearchRun.workspace_id == key, Task.workspace_id == key,
                    Task.status == "succeeded", ResearchRun.checkpoint["strategy"].as_string().is_(None)
                    | ResearchRun.checkpoint["strategy"].as_string().in_(("discovery", "new")),
                ).order_by(ResearchRun.created_at.desc()).limit(1))
                if since:
                    scope["year_from"] = max(scope["year_from"] or 1500, int(since[:4]))
                    if scope["year_to"] and scope["year_to"] < scope["year_from"]:
                        raise Problem(422, "research_new_year_range", "结束年份早于上次调研，请调整年份范围。")
        project.updated_at = timestamp()
        task = Task(workspace_id=key, operation="research", parameters={"documents": [], "field": scope["field"]})
        db.add(task)
        db.flush()
        checkpoint = {"completed": 0, "plan": query_plan(scope), "actions": [], "records": {},
                      "warnings": {}, "usage": dict(USAGE), "totals": dict(USAGE),
                      "evaluation_year": datetime.now(timezone.utc).year, "rule": RULE_VERSION,
                      "authorized_at": timestamp(), "strategy": payload.strategy, "seed_id": payload.seed_id,
                      "since": since, "request_digest": digest}
        run = ResearchRun(workspace_id=key, task_id=task.id, scope=scope, checkpoint=checkpoint,
                          project_id=project.id, folder_id=project.folder_id, request_id=payload.request_id)
        db.add(run)
        db.flush()
        task.result = {"research_id": run.id, "research_stage": 0, "research_current": STAGES[0]}
        db.commit()
        response = detail(db, run)
        service.discovery.submit(run.id, task.id)
    return {"data": response}


def project_view(project):
    return {"id": project.id, "scope": project.scope, "folder_id": project.folder_id, "guide_id": project.guide_id,
            "created_at": project.created_at, "updated_at": project.updated_at}


@router.get("/projects")
def list_projects(key: str = Depends(owner), db: Session = Depends(session)):
    projects = db.scalars(select(ResearchProject).where(ResearchProject.workspace_id == key)
                          .order_by(ResearchProject.updated_at.desc(), ResearchProject.id))
    return {"data": [project_view(project) for project in projects]}


@router.get("/projects/{project_id}")
def get_project(project_id: str, key: str = Depends(owner), db: Session = Depends(session)):
    project = owned(db, ResearchProject, key, project_id)
    runs = list(db.execute(select(ResearchRun, Task).join(Task, Task.id == ResearchRun.task_id)
                          .where(ResearchRun.project_id == project.id, ResearchRun.workspace_id == key,
                                 Task.workspace_id == key)
                          .order_by(ResearchRun.created_at.desc(), ResearchRun.id)))
    completed = {run.id: run.checkpoint["completed"] for run, _ in runs}
    papers = [{**paper_view(paper, work, completed[paper.run_id], member.overrides),
               "reading_state": member.reading_state, "first_run_id": member.first_run_id}
              for member, paper, work in memberships(db, project)]
    papers.sort(key=lambda paper: (("优先阅读", "随后阅读", "按需阅读").index(
        paper["overrides"].get("priority", paper["evaluation"]["priority"])),
        paper["overrides"].get("position", paper["position"]), paper["work"]["title"], paper["id"]))
    return {"data": {**project_view(project), "papers": papers,
                     "runs": [summary(run, task) for run, task in runs],
                     "last_change_run_id": next((run.id for run, _ in runs if run.changes is not None), None),
                     "notes": [{"id": note.id, "title": note.title} for note in project_notes(db, project)]}}


@router.patch("/projects/{project_id}/papers/{work_id}")
def edit_member(project_id: str, work_id: str, payload: MembershipEdit, request: Request,
                key: str = Depends(owner), db: Session = Depends(session)):
    with request.app.state.service.write_lock:
        project = owned(db, ResearchProject, key, project_id)
        owned(db, ScholarlyWork, key, work_id)
        member = db.get(ResearchMembership, (project.id, work_id))
        if member is None:
            raise Problem(404, "not_found", "找不到项目中的论文。")
        overrides = dict(member.overrides)
        for field, value in payload.model_dump(exclude_unset=True).items():
            if field == "reading_state":
                member.reading_state = value or "unread"
            elif value is None:
                overrides.pop(field, None)
            else:
                overrides[field] = value
        member.overrides = overrides
        project.updated_at = timestamp()
        db.commit()
    return {"data": {"id": member.work_id, "reading_state": member.reading_state, "overrides": member.overrides}}


@router.put("/projects/{project_id}/notes/{note_id}")
def link_note(project_id: str, note_id: str, request: Request,
              key: str = Depends(owner), db: Session = Depends(session)):
    with request.app.state.service.write_lock:
        project = owned(db, ResearchProject, key, project_id)
        note = owned(db, Note, key, note_id)
        if db.get(ResearchProjectNote, (project.id, note.id)) is None:
            db.add(ResearchProjectNote(project_id=project.id, note_id=note.id))
            project.updated_at = timestamp()
            db.commit()
    return {"data": {"id": note.id, "title": note.title}}


@router.delete("/projects/{project_id}/notes/{note_id}", status_code=204)
def unlink_note(project_id: str, note_id: str, request: Request,
                key: str = Depends(owner), db: Session = Depends(session)):
    with request.app.state.service.write_lock:
        project = owned(db, ResearchProject, key, project_id)
        owned(db, Note, key, note_id)
        link = db.get(ResearchProjectNote, (project.id, note_id))
        if link is not None:
            db.delete(link)
            project.updated_at = timestamp()
            db.commit()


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
                document = import_location(service, key, paper, location, guard, remaining, consume, deadline)
            except (DownloadError, Problem) as error:
                reason = error.message if isinstance(error, Problem) else str(error)
                continue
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
        if run.project_id:
            member = db.get(ResearchMembership, (run.project_id, work_id))
            if member is not None:
                project = owned(db, ResearchProject, key, run.project_id)
                changes = dict(member.overrides)
                for field, value in payload.model_dump(exclude_unset=True).items():
                    if value is None:
                        changes.pop(field, None)
                    else:
                        changes[field] = value
                member.overrides = changes
                project.updated_at = timestamp()
        db.commit()
        return {"data": detail(db, run)}
