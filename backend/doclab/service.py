import json
import logging
import os
import re
import signal
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from threading import BoundedSemaphore, Lock

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import sessionmaker

from .models import Artifact, DocumentChunk, DocumentIndex, Task, identifier, timestamp
from .pdf_worker import MAX_PAGES
from .retrieval import chunks_for_pages

logger = logging.getLogger(__name__)
STAGING_ID = re.compile(r"[0-9a-f]{32}")


class Problem(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status = status
        self.code = code
        self.message = message


ACTIVE_TASKS = ("queued", "running")


def check_queue(db):
    count = db.scalar(select(func.count()).select_from(Task).where(Task.status.in_(ACTIVE_TASKS)))
    if count >= 8:
        raise Problem(429, "queue_full", "处理队列已满，请稍后再试。")


def task_sources(documents):
    return [{"id": doc.id, "name": doc.name, "pages": doc.pages, "size": doc.size} for doc in documents]


def page_groups(ranges: str, pages: int):
    groups: list[list[int]] = []
    if len(ranges) > 256:
        raise Problem(422, "invalid_pages", "页码范围过长。")
    for part in ranges.split(","):
        match = re.fullmatch(r"\s*([0-9]{1,3})(?:\s*-\s*([0-9]{1,3}))?\s*", part)
        if not match:
            raise Problem(422, "invalid_pages", "请输入页码或范围，例如 1-3,5。")
        first = int(match[1])
        last = int(match[2] or match[1])
        if not 1 <= first <= last <= pages:
            raise Problem(422, "invalid_pages", f"页码必须在 1 至 {pages} 之间，且范围应从小到大。")
        groups.append(list(range(first - 1, last)))
    if len(groups) > 20 or sum(map(len, groups)) > MAX_PAGES:
        raise Problem(422, "invalid_pages", "一次最多提交 20 个范围、共 500 页。")
    return groups


class WorkspaceService:
    def __init__(self, root: Path, sessions: sessionmaker):
        self.sessions = sessions
        self.originals = root / "originals"
        self.artifacts = root / "artifacts"
        self.staging = root / "staging"
        for folder in (self.originals, self.artifacts, self.staging):
            folder.mkdir(parents=True, exist_ok=True)
        # The app holds the data directory lock during recovery.
        with sessions.begin() as db:
            db.execute(update(Task).where(Task.status.in_(ACTIVE_TASKS)).values(
                status="failed", error="服务已重启，请重新提交任务。", finished_at=timestamp()
            ))
        self.clean_staging()
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.slots = BoundedSemaphore(2)
        self.write_lock = Lock()

    def clean_staging(self):
        if self.staging.is_symlink():
            return
        for entry in self.staging.iterdir():
            if entry.is_symlink():
                continue
            try:
                if entry.suffix == ".upload" and STAGING_ID.fullmatch(entry.stem) and entry.is_file():
                    entry.unlink(missing_ok=True)
                elif STAGING_ID.fullmatch(entry.name) and entry.is_dir():
                    shutil.rmtree(entry)
            except OSError:
                logger.warning("Could not remove a stale DocLab staging entry", exc_info=True)

    def pdf(self, payload: dict, *, deadline=None):
        wait = min(2, max(0, deadline - time.monotonic())) if deadline is not None else 2
        if not self.slots.acquire(timeout=wait):
            raise Problem(503, "busy", "PDF 处理繁忙，请稍后重试。")
        try:
            timeout = 140 if payload["operation"] == "ocr" else 24
            if deadline is not None:
                timeout = min(timeout, deadline - time.monotonic())
                if timeout <= 0:
                    raise Problem(422, "pdf_timeout", "PDF 校验已达到本次时间预算。")
            with subprocess.Popen(
                [sys.executable, str(Path(__file__).with_name("pdf_worker.py"))],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, start_new_session=True,
            ) as process:
                try:
                    output, _ = process.communicate(input=json.dumps(payload), timeout=timeout)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    process.communicate()
                    raise
                if process.returncode:
                    raise subprocess.CalledProcessError(process.returncode, process.args)
            report = json.loads(output)
        except subprocess.TimeoutExpired as error:
            raise Problem(422, "pdf_timeout", "处理超时，请尝试更小的文件。") from error
        except (subprocess.CalledProcessError, ValueError) as error:
            raise Problem(422, "invalid_pdf", "PDF 文件损坏或超出处理限制。") from error
        finally:
            self.slots.release()
        if "error" in report:
            raise Problem(422, "invalid_pdf", report["error"])
        return report["result"]

    def run_task(self, task_id: str):
        work = self.staging / task_id
        try:
            with self.write_lock, self.sessions.begin() as db:
                task = db.get(Task, task_id)
                if not task or task.status != "queued":
                    return
                task.status = "running"
                task.started_at = timestamp()
                operation = task.operation
                parameters = task.parameters
            sources = [str(self.originals / doc_id) for doc_id in parameters["documents"]]
            work.mkdir()
            result = self.pdf({**parameters, "operation": operation, "sources": sources, "output": str(work)})
            outputs = {
                "ocr": ["ocr.txt"], "text": ["text.txt"], "markdown": ["markdown.md"], "png": ["page.png"],
            }.get(operation)
            if outputs is None:
                if operation == "split":
                    outputs = [f"split-{pos + 1}.pdf" for pos in range(len(parameters["groups"]))]
                else:
                    outputs = [] if operation == "index" else [parameters.get("output_name", f"{operation}.pdf")]
            with ExitStack() as cleanup, self.sessions() as db:
                with db.begin():
                    for position, name in enumerate(outputs):
                        source = work / f"{position}{Path(name).suffix}"
                        artifact_id = identifier()
                        target = self.artifacts / artifact_id
                        size = source.stat().st_size
                        source.replace(target)
                        cleanup.callback(target.unlink, missing_ok=True)
                        db.add(Artifact(id=artifact_id, task_id=task_id, position=position, name=name, size=size))
                    if operation in ("index", "ocr"):
                        result["index_chunks"] = self.replace_index(db, parameters["documents"][0],
                                                                   result.pop("pages"), operation)
                    task = db.get(Task, task_id)
                    task.result = result
                    task.status = "succeeded"
                    task.finished_at = timestamp()
                cleanup.pop_all()
        except Exception as error:
            with self.sessions.begin() as db:
                task = db.get(Task, task_id)
                task.status = "failed"
                task.error = error.message if isinstance(error, Problem) else "处理失败，请重新提交。"
                task.finished_at = timestamp()
        finally:
            shutil.rmtree(work, ignore_errors=True)

    @staticmethod
    def replace_index(db, document_id, pages, operation):
        chunks = list(chunks_for_pages(document_id, pages))
        index = db.get(DocumentIndex, document_id)
        db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))
        db.add_all(chunks)
        index.chunk_count = len(chunks)
        index.indexed_at = timestamp()
        index.method = operation
        return len(chunks)

    def task_progress(self, task):
        if task.operation == "research" and task.status == "running":
            result = task.result or {}
            return {"completed": result.get("research_stage", 0), "total": 10}
        if task.status != "running" or task.operation not in ("index", "ocr"):
            return None
        try:
            with (self.staging / task.id / ".progress").open("rb") as stream:
                data = json.loads(stream.read(128))
            if 1 <= data["completed"] <= data["total"] <= MAX_PAGES:
                return data
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return None
