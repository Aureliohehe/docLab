"""The checkpointed discovery job and its workspace integrations."""

import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime, timezone
from hashlib import sha256
from tempfile import TemporaryFile
from threading import Event, Lock

from sqlalchemy import select

from ..assistant import prepare_document_index
from ..dependencies import owned
from ..documents import clean_name, pdf_name, store_pdf
from ..models import (Document, DocumentIndex, Folder, Note, ResearchMembership, ResearchPaper,
                      ResearchProject, ResearchRun, ScholarlyWork, Task, timestamp)
from ..service import ACTIVE_TASKS, Problem, check_queue
from .acquisition import DownloadError, MAX_FILE, MIB, fetch_pdf, safe_location
from .assessment import PRIORITIES, RULE_VERSION, assess, is_review, merge, relevance, year_of
from .providers import Arxiv, BudgetExhausted, Crossref, OpenAlex, ProviderError, arxiv_id, doi_id
from .projects import add_full_text, finish_project, memberships

logger = logging.getLogger(__name__)
STAGES = ("确定范围", "生成检索计划", "发现论文", "规范化与去重", "筛选相关论文",
          "分析引用与代表性", "编排阅读集合", "检查开放获取位置", "下载、校验与导入", "生成领域导读")
LIMITS = {
    "quick": (14, 160, 0, 90),
    "standard": (24, 300, 1, 150),
    "deep": (36, 420, 1, 210),
}
MAX_ATTEMPTS = 3


class Cancelled(Exception):
    pass


def limits(scope):
    requests, candidates, depth, seconds = LIMITS[scope["depth"]]
    return {"requests": min(requests, scope.get("request_limit") or requests), "candidates": candidates,
            "graph_depth": depth, "seconds": seconds, "downloads": scope["download_limit"],
            "download_bytes": scope["download_mb"] * MIB, "file_bytes": MAX_FILE,
            "model_calls": 0, "model_tokens": 0, "concurrency": 1, "attempts": MAX_ATTEMPTS}


def paper_rows(db, run):
    return list(db.execute(select(ResearchPaper, ScholarlyWork).join(
        ScholarlyWork, ScholarlyWork.id == ResearchPaper.work_id,
    ).where(ResearchPaper.run_id == run.id, ScholarlyWork.workspace_id == run.workspace_id)
      .order_by(ResearchPaper.position, ResearchPaper.work_id)))


def paper_order(pair):
    paper, _ = pair
    assessment = paper.assessment | paper.overrides
    return PRIORITIES.index(assessment["priority"]), assessment.get("position", paper.position), paper.position


def markdown_text(value):
    return re.sub(r"([\\`*_{}\[\]<>#+.!|()~&:-])", r"\\\1", " ".join(value.split()))


def open_locations(paper):
    return [item for item in paper.snapshot["pdfs"] if safe_location(item["url"])]


def import_location(service, key, paper, location, guard, remaining, consume, deadline):
    with TemporaryFile(dir=service.staging) as stream:
        url = fetch_pdf(location["url"], stream, guard, remaining, consume)
        guard()
        stream.seek(0)
        name = pdf_name(clean_name(paper.snapshot["title"], 165) + ".pdf")
        def record_import(db, document):
            run = owned(db, ResearchRun, key, paper.run_id)
            work = owned(db, ScholarlyWork, key, paper.work_id)
            record = db.get(ResearchPaper, (run.id, work.id))
            if record is None:
                raise Problem(404, "not_found", "找不到集合中的论文。")
            work.document_id = document.id
            record.acquisition = {
                **record.acquisition, "status": "imported", "reason": "开放 PDF 已关联到资料库",
                "url": url, "source": location["source"], "version": location["version"],
                "license": location["license"], "sha256": document.sha256, "acquired_at": timestamp(),
            }
            add_full_text(run, work, record)
            if run.note_id and run.checkpoint["completed"] == len(STAGES):
                checkpoint = dict(run.checkpoint)
                save_guide(db, run, checkpoint, paper_rows(db, run))
                run.checkpoint = checkpoint

        with service.sessions() as db:
            run = owned(db, ResearchRun, key, paper.run_id)
            record = db.get(ResearchPaper, (run.id, paper.work_id))
            if record is None:
                raise Problem(404, "not_found", "找不到集合中的论文。")
            evaluation = record.assessment | record.overrides
            labels = tuple(dict.fromkeys(label[:32] for label in (evaluation["category"], *evaluation["tags"])))
            folder_id = run.folder_id
        with service.sessions() as db:
            return store_pdf(service, db, key, name, stream, reuse_content=True, folder_id=folder_id,
                             deadline=deadline, labels=labels, on_store=record_import)


def make_guide(run, checkpoint, rows):
    scope, plan = run.scope, checkpoint["plan"]
    categories = {}
    for paper, _ in sorted(rows, key=paper_order):
        category = (paper.assessment | paper.overrides)["category"]
        categories.setdefault(category, []).append(paper)
    lines = [f'# {markdown_text(scope["field"])} · 领域导读', "", "## 研究范围", "",
             f'- 研究目标：{markdown_text(scope["goal"] or "建立领域阅读起点")}',
             f'- 研究重点：{markdown_text(scope["focus"] or scope["field"])}',
             f'- 发表年份：{scope["year_from"] or "不限"} 至 {scope["year_to"] or "不限"}',
             '- 核心概念：' + "、".join(map(markdown_text, plan["concepts"])),
             '- 检索词：' + "、".join(map(markdown_text, plan["queries"])),
             f'- 调研时间：{timestamp()[:10]}', f'- 评分规则：{checkpoint.get("rule", RULE_VERSION)}', "", "## 方向与关联", ""]
    if not categories:
        lines.append("在当前范围和预算内没有筛选出有足够主题证据的论文。")
    for category, papers in categories.items():
        lines.append(f'- {markdown_text(category)}（{len(papers)} 篇）')
    # Only report cross-category connections when the providers supplied a direct reference.
    source_categories = {p.work_id: (p.assessment | p.overrides)["category"] for p, _ in rows}
    source_ids = {key: p for p, _ in rows for key in (p.snapshot["openalex"], p.snapshot["doi"]) if key}
    connections = set()
    for paper, _ in rows:
        own = source_categories[paper.work_id]
        for key in paper.snapshot["references"]:
            cited = source_ids.get(key)
            if cited and source_categories[cited.work_id] != own:
                connections.add((own, source_categories[cited.work_id], paper.snapshot["url"], cited.snapshot["url"]))
    for left, right, source, target in sorted(connections)[:8]:
        lines.append(f'- {markdown_text(left)} → {markdown_text(right)}（[施引论文](<{source}>) · [被引论文](<{target}>)）')
    lines.extend(["", "## 推荐阅读路线", ""])
    for position, (paper, work) in enumerate(sorted(rows, key=paper_order), 1):
        item = paper.snapshot
        evaluation = paper.assessment | paper.overrides
        links = f'[学术记录](<{item["url"]}>)'
        if work.document_id:
            links += f' · [资料库 PDF](/reader/{work.document_id})'
        lines.extend([f'{position}. **{markdown_text(item["title"])}** · {markdown_text(evaluation["kind"])} · '
                      f'{markdown_text(evaluation["priority"])} · {links}',
                      f'   {markdown_text(evaluation["reason"])}。依据：{"题录与摘要" if item["abstract"] else "题录"}。'])
    lines.extend(["", "## 全文获取情况", ""])
    missing = [(paper, work) for paper, work in rows if not work.document_id]
    for paper, _ in missing:
        lines.append(f'- [{markdown_text(paper.snapshot["title"])}](<{paper.snapshot["url"]}>)'
                     f' · {markdown_text(paper.acquisition.get("reason", "未导入全文"))}')
    if not missing:
        lines.append("集合中没有待获取的全文。")
    sources = sorted({record["source"] for p, _ in rows for record in p.snapshot["records"]})
    lines.extend(["", "## 数据来源与覆盖范围", "", "- 数据来源：" + ("、".join(sources) or "没有入选记录"),
                  "- 评价依据为学术题录、可用摘要和候选集引用关系。全文导入供后续阅读，导读未基于全文作学术判断。",
                  "- 检索受关键词、数据源覆盖、时间范围和资源预算限制。分类与阅读顺序属于本次调研的建议。"])
    for name, details in sorted(checkpoint["warnings"].items()):
        lines.append(f"- {markdown_text(name)}：{markdown_text(details)}")
    return "\n".join(lines)


def save_guide(db, run, checkpoint, rows):
    note = db.get(Note, run.note_id) if run.note_id else None
    if note is None:
        content = make_guide(run, checkpoint, rows)[:50_000]
        note = Note(workspace_id=run.workspace_id, title=f'{run.scope["field"][:107]} · 领域导读',
                    body=content, tags=["领域调研"], sources=[], origin="research")
        db.add(note)
        db.flush()
        run.note_id = note.id
        checkpoint["guide_digest"] = sha256(content.encode()).hexdigest()
    elif note.workspace_id == run.workspace_id and sha256(note.body.encode()).hexdigest() == checkpoint.get("guide_digest"):
        note.body = make_guide(run, checkpoint, rows)[:50_000]
        note.updated_at = timestamp()
        checkpoint["guide_digest"] = sha256(note.body.encode()).hexdigest()


class Discovery:
    def __init__(self, service, providers=None):
        self.service = service
        self.providers = providers if providers is not None else [OpenAlex(), Crossref(), Arxiv()]
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="discovery")
        self.stopping = Event()
        self.download_lock = Lock()

    def shutdown(self):
        self.stopping.set()
        self.executor.shutdown(wait=True, cancel_futures=True)

    def submit(self, run_id, task_id):
        self.executor.submit(self.run, run_id, task_id)

    def run(self, run_id, task_id):
        service = self.service
        with service.write_lock, service.sessions.begin() as db:
            run = db.get(ResearchRun, run_id)
            task = db.get(Task, task_id)
            if not run or not task or run.task_id != task_id or task.status != "queued":
                return
            task.status = "running"
            task.started_at = timestamp()

        try:
            Job(self, run, task_id).execute()
        except Cancelled:
            return
        except (BudgetExhausted, Problem) as error:
            reason = "达到本次执行预算，可从检查点继续。" if isinstance(error, BudgetExhausted) else error.message
            self.fail(run_id, task_id, reason)
        except Exception:
            logger.exception("Research discovery failed for run %s", run_id)
            self.fail(run_id, task_id, "调研暂时中断，可从检查点继续。")

    def fail(self, run_id, task_id, reason):
        with self.service.write_lock, self.service.sessions.begin() as db:
            run = db.get(ResearchRun, run_id)
            task = db.get(Task, task_id)
            if run.task_id == task_id and task.status == "running":
                task.status = "failed"
                task.finished_at = timestamp()
                task.error = reason
                state = dict(run.checkpoint)
                state["stage_error"] = {"stage": min(len(STAGES), state["completed"] + 1), "message": reason}
                run.checkpoint = state


class Job:
    def __init__(self, discovery, run, task_id):
        self.discovery = discovery
        self.service = discovery.service
        self.id, self.owner, self.task_id = run.id, run.workspace_id, task_id
        self.project_id = run.project_id
        self.scope = run.scope
        self.budget = limits(self.scope)
        self.until = time.monotonic() + self.budget["seconds"]
        self.state = run.checkpoint
        self.state["stage_error"] = None
        self.records = self.state["records"]

    def guard(self):
        if self.discovery.stopping.is_set():
            raise Problem(503, "discovery_interrupted", "服务正在停止，可在启动后从检查点继续。")
        with self.service.sessions() as db:
            status = db.scalar(select(Task.status).where(Task.id == self.task_id, Task.workspace_id == self.owner))
        if status != "running":
            raise Cancelled
        remaining = self.until - time.monotonic()
        if remaining <= 0:
            raise BudgetExhausted
        return remaining

    def save(self, completed=None):
        if completed is not None:
            self.state["completed"] = max(self.state["completed"], completed)
        with self.service.write_lock, self.service.sessions.begin() as db:
            run = db.get(ResearchRun, self.id)
            task = db.get(Task, self.task_id)
            if run.task_id != self.task_id or task.status != "running":
                raise Cancelled
            run.checkpoint = self.state
            task.result = {"research_id": self.id, "research_stage": self.state["completed"],
                           "research_current": STAGES[min(self.state["completed"], len(STAGES) - 1)]}

    def charge(self):
        if self.state["usage"]["requests"] >= self.budget["requests"]:
            raise BudgetExhausted
        self.state["usage"]["requests"] += 1
        self.state["totals"]["requests"] += 1
        self.save()

    def collect(self, name, action, found):
        done = self.state["actions"]
        token = f"{name} · {action}"
        if token in done:
            return
        self.guard()
        try:
            works = found()
        except ProviderError as error:
            self.state["warnings"][name] = str(error)
            self.save()
            return
        except (ValueError, AttributeError, KeyError, TypeError):
            self.state["warnings"][name] = "数据源返回的题录结构无效"
            self.save()
            return
        for rank, work in enumerate(works, 1):
            since = self.state.get("since")
            if since and len(work.date) >= 10 and work.date[:10] < since[:10]:
                continue
            key = f"{name}:{work.source_id}"
            entry = asdict(work)
            previous = self.records.get(key)
            if previous is None and len(self.records) == self.budget["candidates"]:
                continue
            entry["discoveries"] = list(dict.fromkeys([*(previous or {}).get("discoveries", []), token]))
            entry["discovery_ranks"] = {**(previous or {}).get("discovery_ranks", {}), token: rank}
            self.records[key] = entry
        done.append(token)
        self.state["usage"]["candidates"] = len(self.records)
        self.state["totals"]["candidates"] = len(self.records)
        self.save()

    def discover(self, plan):
        queries = self.lookup_queries(plan["queries"])
        years = self.scope["year_from"], self.scope["year_to"]
        size = {"quick": 12, "standard": 18, "deep": 24}[self.scope["depth"]]
        disabled = set()
        strategy = self.state.get("strategy")
        if strategy in {"citations", "refresh"}:
            self.discover_from_project(strategy)
        # Rotate providers for each search so first-page discovery still works if a source fails.
        if not queries:
            if not self.records and self.state["warnings"]:
                raise Problem(503, "discovery_unavailable", "暂时无法核对论文标识，可从检查点继续。")
            self.save(3)
            return
        representative_query = plan.get("representative")
        if representative_query not in queries:
            representative_query = queries[0]
        searches = [(queries[0], "relevance", 1), (representative_query, "representative", 1)]
        historical = [query for query in plan.get("historical", [representative_query]) if query in queries]
        if self.scope["depth"] != "quick":
            searches += [(query, "historical", 1) for query in historical[:2]]
        searches.append((representative_query, "recent", 1))
        searches += [(query, "relevance", 1) for query in queries[1:]]
        if self.scope["depth"] != "quick":
            searches += [(query, "historical", 1) for query in historical[2:]]
        if strategy == "new":
            searches = [(query, "recent", 1) for query in queries] + [
                (query, "relevance", 1) for query in queries]
        elif strategy == "directions":
            searches = [(query, "relevance", 1) for query in queries[1:3]] + searches
        if self.scope["depth"] == "deep":
            searches.append((queries[0], "relevance", 2))
        for index, (query, mode, page) in enumerate(searches):
            if len(self.records) >= self.budget["candidates"]:
                break
            # Hold space for bounded graph expansion.
            reserve = min(6, max(0, self.budget["requests"] - 12)) if self.budget["graph_depth"] else 0
            if index > 0 and self.state["usage"]["requests"] >= self.budget["requests"] - reserve:
                break
            for provider in self.discovery.providers:
                if provider.name in disabled or self.state["usage"]["requests"] >= self.budget["requests"]:
                    continue
                if mode != "relevance" and not provider.supports_recent:
                    continue
                if mode == "historical" and not provider.supports_history:
                    continue
                action = f"{mode}/{page} · {query}"
                token = f"{provider.name} · {action}"
                failures_before = self.state["warnings"].get(provider.name)
                def find():
                    return provider.search(query, size, years, self.guard, self.charge, page=page, mode=mode).works
                self.collect(provider.name, action, find)
                warning = self.state["warnings"].get(provider.name, "")
                if token not in self.state["actions"] and "429" in warning and warning != failures_before:
                    disabled.add(provider.name)
        if not self.records and self.state["warnings"]:
            raise Problem(503, "discovery_unavailable", "数据源暂未返回可用记录，可从检查点继续。")
        self.save(3)

    def lookup_queries(self, queries):
        providers = {provider.name: provider for provider in self.discovery.providers}
        textual = []
        for query in queries:
            doi = doi_id(query)
            preprint = arxiv_id(query.removeprefix("https://arxiv.org/abs/"))
            if doi.startswith("10.48550/arxiv."):
                preprint = arxiv_id(doi.removeprefix("10.48550/arxiv."))
            if not preprint and not doi:
                textual.append(query)
                continue
            provider = providers.get("arXiv" if preprint else "Crossref")
            identifier = preprint or doi
            if provider and self.state["usage"]["requests"] < self.budget["requests"]:
                self.collect(provider.name, f"identifier · {identifier}",
                             lambda: [item] if (item := provider.detail(identifier, self.guard, self.charge)) else [])
        return textual

    def discover_from_project(self, strategy):
        with self.service.sessions() as db:
            project = owned(db, ResearchProject, self.owner, self.project_id)
            rows = memberships(db, project)
        if strategy == "citations":
            rows = [row for row in rows if row[2].id == self.state.get("seed_id")]
        else:
            rows.sort(key=lambda row: (bool(row[2].document_id), paper_order((row[1], row[2]))))
        providers = {provider.name: provider for provider in self.discovery.providers}
        cap = min(6, self.budget["requests"] // 2)
        supported_seed = False

        def fetch(provider, label, operation):
            if provider is not None and self.state["usage"]["requests"] < cap:
                self.collect(provider.name, label, operation)

        for _, paper, work in rows[:3]:
            snapshot = paper.snapshot
            if strategy == "citations":
                graph = providers.get("OpenAlex")
                if graph and snapshot.get("openalex"):
                    supported_seed = True
                    for mode in ("references", "citing"):
                        fetch(graph, f"project-{mode} · {work.identity}",
                              lambda: graph.expand(snapshot, 8, self.guard, self.charge, mode=mode))
                crossref = providers.get("Crossref")
                for reference in snapshot.get("references", []):
                    if crossref and reference.startswith("10."):
                        supported_seed = True
                        fetch(crossref, f"project-reference · {reference}",
                              lambda: [entry] if (entry := crossref.detail(reference, self.guard, self.charge)) else [])
            else:
                arxiv = providers.get("arXiv")
                crossref = providers.get("Crossref")
                arxiv_id = snapshot.get("arxiv")
                if arxiv and arxiv_id:
                    fetch(arxiv, f"project-refresh · {arxiv_id}",
                          lambda: [entry] if (entry := arxiv.detail(arxiv_id, self.guard, self.charge)) else [])
                refreshed_doi = next((record["doi"] for record in self.records.values()
                                      if arxiv_id and record["arxiv"] == arxiv_id and record["doi"]), "")
                doi = refreshed_doi or snapshot.get("doi", "")
                if crossref and doi and not doi.startswith("10.48550/arxiv."):
                    fetch(crossref, f"project-refresh · {doi}",
                          lambda: [entry] if (entry := crossref.detail(doi, self.guard, self.charge)) else [])
        if strategy == "citations" and not supported_seed:
            self.state["warnings"]["引文扩展"] = "所选论文的题录缺少可查询的已知引文标识，继续执行主题检索。"
            self.save()

    def organize(self, plan):
        candidates = merge(self.records.values())
        self.state["normalized"] = len(candidates)
        self.save(4)
        self.state["relevant"] = sum(relevance(work, self.scope, plan)["relevance"] >= .18 for work in candidates)
        self.save(5)
        if self.budget["graph_depth"] and self.state["completed"] < 6:
            self.enrich(candidates, plan)
            candidates = merge(self.records.values())
            self.expand(candidates, plan)
            candidates = merge(self.records.values())
            self.state["normalized"] = len(candidates)
            self.state["relevant"] = sum(relevance(work, self.scope, plan)["relevance"] >= .18 for work in candidates)
        published = {entry["doi"]: {"doi": entry["doi"], "url": entry["url"], "source": "Crossref", "kind": entry["kind"]}
                     for entry in self.records.values() if entry["source"] == "Crossref" and entry["doi"]
                     and entry["kind"] in {"journal-article", "proceedings-article", "book-chapter"}}
        for work in candidates:
            if work["arxiv"] and work["doi"] in published:
                work["publication"] = published[work["doi"]]
        ranked = assess(candidates, self.scope, plan, self.state["evaluation_year"])
        self.state["discovered"] = [{key: work[key] for key in ("identity", "title", "url")} for work in candidates]
        if self.state.get("strategy") == "refresh":
            ranked = self.keep_refreshed_works(candidates, ranked)
        if self.state["completed"] < 7:
            self.state["rule"] = RULE_VERSION
        self.save(6)
        if self.state["completed"] < 7:
            self.persist_collection(ranked)
            self.save(7)
        if self.state["completed"] < 8:
            self.check_locations()
            self.save(8)

    def keep_refreshed_works(self, candidates, ranked):
        by_identity = {work["identity"]: work for work in candidates if
                       any(" · project-refresh · " in action for action in work["discoveries"])}
        included = {work["identity"] for work, _ in ranked}
        with self.service.sessions() as db:
            project = owned(db, ResearchProject, self.owner, self.project_id)
            previous = memberships(db, project)
        refreshed = []
        for _, paper, work in previous:
            snapshot = by_identity.get(work.identity)
            if snapshot and work.identity not in included:
                refreshed.append((snapshot, paper.assessment))
        return ranked[:max(0, self.scope["paper_limit"] - len(refreshed))] + refreshed[:self.scope["paper_limit"]]

    def enrich(self, candidates, plan):
        providers = [provider for provider in self.discovery.providers if provider.supports_enrichment]
        if not providers or self.state["usage"]["requests"] >= self.budget["requests"]:
            return
        # Walk historical result lists in parallel rank order to cover several lines of work.
        by_query = {}
        for work in candidates:
            if work["openalex"] or not (work["arxiv"] or work["doi"]):
                continue
            if relevance(work, self.scope, plan)["relevance"] < .35:
                continue
            for query, rank in work["discovery_ranks"].items():
                if " · historical/" in query:
                    by_query.setdefault(query, []).append((rank, work))
        lists = [sorted(items, key=lambda item: (item[0], item[1]["identity"])) for items in by_query.values()]
        chosen = {}
        for subset in lists:
            if not subset:
                continue
            # Historical relevance results often skew late. Keep one early, relevant paper per query in the pool.
            rank, early = min(subset[:8], key=lambda item: (year_of(item[1]) or 9999, item[0]))
            if rank <= 8:
                chosen.setdefault(early["identity"], early)
        for position in range(7):
            for subset in lists:
                if position < len(subset):
                    work = subset[position][1]
                    chosen.setdefault(work["identity"], work)
        # Reserve up to two calls for graph expansion when the source can answer list queries.
        invalid = self.state["warnings"].get(providers[0].name, "")
        remaining = self.budget["requests"] - self.state["usage"]["requests"]
        cap = min(12, remaining if "429" in invalid else max(2, remaining - 2))
        for work in list(chosen.values())[:cap]:
            for provider in providers:
                if self.state["usage"]["requests"] >= self.budget["requests"]:
                    return

                def find():
                    entry = provider.enrich(work, self.guard, self.charge)
                    return [entry] if entry else []

                self.collect(provider.name, "详情 · " + work["identity"], find)

    def expand(self, candidates, plan):
        for provider in self.discovery.providers:
            if not provider.supports_graph:
                continue
            eligible = []
            for work in candidates:
                score = relevance(work, self.scope, plan)["relevance"]
                year = year_of(work)
                if work["openalex"] and score >= .25 and (self.scope["year_from"] or 0) <= year <= (self.scope["year_to"] or 9999):
                    eligible.append((work, score))
            eligible.sort(key=lambda item: (-item[1], not is_review(item[0]), item[0]["identity"]))
            for seed, _ in eligible[:1 if self.scope["depth"] == "standard" else 2]:
                for mode in ("references", "citing", "related"):
                    if (self.state["usage"]["requests"] >= self.budget["requests"]
                            or len(self.records) >= self.budget["candidates"]):
                        return
                    self.collect(provider.name, f"{mode} · {seed['openalex']}",
                                 lambda: provider.expand(seed, 8, self.guard, self.charge, mode=mode))

    def persist_collection(self, ranked):
        with self.service.write_lock, self.service.sessions.begin() as db:
            run = db.get(ResearchRun, self.id)
            project = owned(db, ResearchProject, self.owner, run.project_id) if run.project_id else None
            if project and project.folder_id:
                run.folder_id = project.folder_id
            folder = db.get(Folder, run.folder_id) if run.folder_id else None
            if ranked and folder is None:
                base = clean_name(self.scope["field"], 43) or "领域调研"
                stem = f"研究 · {base}"
                name = stem
                suffix = 1
                while db.scalar(select(Folder.id).where(Folder.workspace_id == self.owner, Folder.name == name)):
                    suffix += 1
                    name = f"{stem[:48]} · {suffix}"
                folder = Folder(workspace_id=self.owner, name=name)
                db.add(folder)
                db.flush()
                run.folder_id = folder.id
                if project:
                    project.folder_id = folder.id
            for position, (snapshot, assessment) in enumerate(ranked, 1):
                work = db.scalar(select(ScholarlyWork).where(
                    ScholarlyWork.workspace_id == self.owner, ScholarlyWork.identity == snapshot["identity"]))
                if work is None:
                    work = ScholarlyWork(workspace_id=self.owner, identity=snapshot["identity"], metadata_record=snapshot)
                    db.add(work)
                    db.flush()
                else:
                    prior_publication = work.metadata_record.get("publication")
                    if prior_publication and snapshot.get("doi") in {"", prior_publication["doi"]}:
                        snapshot.setdefault("publication", prior_publication)
                    work.metadata_record = snapshot
                paper = db.get(ResearchPaper, (self.id, work.id))
                if paper is None:
                    member = db.get(ResearchMembership, (project.id, work.id)) if project else None
                    db.add(ResearchPaper(run_id=self.id, work_id=work.id, position=position,
                                         assessment=assessment, acquisition={}, snapshot=snapshot,
                                         overrides=dict(member.overrides) if member else {}))

    def check_locations(self):
        with self.service.write_lock, self.service.sessions.begin() as db:
            run = db.get(ResearchRun, self.id)
            for paper, work in paper_rows(db, run):
                urls = open_locations(paper)
                if work.document_id:
                    status, reason = "reused", "已关联工作区中的 PDF"
                elif not urls:
                    status, reason = "unavailable", "数据源未提供受支持的开放 PDF 位置"
                elif not self.budget["downloads"]:
                    status, reason = "skipped", "本次调研仅收集题录，可按需获取开放 PDF"
                else:
                    status, reason = "pending", "待下载"
                paper.acquisition = {"status": status, "reason": reason, "locations": urls}

    def acquire(self):
        with self.service.sessions() as db:
            run = db.get(ResearchRun, self.id)
            papers = paper_rows(db, run)
        for paper, work in sorted(papers, key=paper_order):
            self.guard()
            if work.document_id or paper.acquisition.get("status") not in {"pending", "failed", "budget"}:
                continue
            state = self.state["usage"]
            if state["download_attempts"] >= self.budget["downloads"] or state["download_bytes"] >= self.budget["download_bytes"]:
                self.update_acquisition(paper, "budget", "已用完本次下载额度")
                continue
            state["download_attempts"] += 1
            self.state["totals"]["download_attempts"] += 1
            self.save()
            reason = "没有可用的开放 PDF"
            try:
                for location in paper.acquisition["locations"][:2]:
                    self.guard()
                    remaining = self.budget["download_bytes"] - state["download_bytes"]
                    if remaining <= 0:
                        self.update_acquisition(paper, "budget", "已用完本次下载字节额度")
                        break
                    try:
                        import_location(self.service, self.owner, paper, location, self.guard,
                                        remaining, self.consume, self.until)
                        break
                    except (DownloadError, Problem) as error:
                        reason = error.message if isinstance(error, Problem) else str(error)
                else:
                    self.update_acquisition(paper, "failed", reason)
            finally:
                self.save()
        self.save(9)

    def consume(self, length):
        self.state["usage"]["download_bytes"] += length
        self.state["totals"]["download_bytes"] += length

    def update_acquisition(self, paper, status, reason):
        with self.service.write_lock, self.service.sessions.begin() as db:
            record = db.get(ResearchPaper, (self.id, paper.work_id))
            record.acquisition = {**record.acquisition, "status": status, "reason": reason}

    def finish(self):
        index_tasks = []
        self.guard()
        with self.service.write_lock, self.service.sessions.begin() as db:
            run = db.get(ResearchRun, self.id)
            task = db.get(Task, self.task_id)
            if task.status != "running":
                raise Cancelled
            rows = paper_rows(db, run)
            if self.scope["index"]:
                for document_id in dict.fromkeys(work.document_id for _, work in rows if work.document_id):
                    doc = db.get(Document, document_id)
                    if not doc or doc.workspace_id != self.owner:
                        continue
                    index = db.get(DocumentIndex, doc.id)
                    if index and (index.task.status in ACTIVE_TASKS or index.indexed_at):
                        continue
                    try:
                        check_queue(db)
                    except Problem:
                        self.state["warnings"]["资料库索引"] = "索引队列已满，其余文档可在资料库中提交索引。"
                        break
                    job = prepare_document_index(db, self.owner, doc, "index", index=index)
                    db.flush()
                    index_tasks.append(job.id)
            save_guide(db, run, self.state, rows)
            finish_project(db, run, rows, self.state)
            self.state.pop("discovered", None)
            self.state["completed"] = len(STAGES)
            self.state.setdefault("rule", RULE_VERSION)
            self.state["records"] = {}
            run.checkpoint = self.state
            task.status = "succeeded"
            task.finished_at = timestamp()
            task.result = {"research_id": self.id, "research_stage": len(STAGES), "papers": len(rows),
                           "imported": sum(bool(work.document_id) for _, work in rows)}
        for task_id in index_tasks:
            self.service.executor.submit(self.service.run_task, task_id)

    def execute(self):
        if self.state["completed"] < 2:
            self.guard()
            self.save(1)
            self.save(2)
        plan = self.state["plan"]
        if self.state["completed"] < 3:
            self.discover(plan)
        if self.state["completed"] < 8:
            self.organize(plan)
        if self.state["completed"] < 9:
            if self.budget["downloads"]:
                if not self.discovery.download_lock.acquire(timeout=self.guard()):
                    raise BudgetExhausted
                try:
                    self.acquire()
                finally:
                    self.discovery.download_lock.release()
            else:
                self.save(9)
        self.finish()
