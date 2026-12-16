from contextlib import contextmanager
from dataclasses import asdict
from threading import Event
from time import monotonic, sleep

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from doclab.main import create_app
from doclab.models import Document, DocumentIndex
from doclab.research import acquisition, workflow
from doclab.research.assessment import assess, merge, query_plan
from doclab.research.providers import Arxiv, Crossref, OpenAlex, Page, ProviderError, ScholarlyProvider, Work
from pdf_fixture import write_pdf


class FixtureProvider(ScholarlyProvider):
    supports_recent = True

    def __init__(self, name, works=(), error=None, wait=None):
        super().__init__()
        self.name = name
        self.works = list(works)
        self.error = error
        self.wait = wait
        self.calls = []

    def search(self, query, size, years, guard, charge, *, page=1, mode="relevance"):
        guard()
        charge()
        self.calls.append((query, mode, page))
        if self.wait:
            self.wait.wait(3)
            guard()
        if self.error:
            raise ProviderError(self.error)
        return Page(self.works)


def work(name="Fixture", key="10.1234/kv", title="KV Cache Management with Paging", **kwargs):
    return Work(name, key, title, "https://doi.org/" + key, doi=key,
                authors=["Q. Example"], abstract="Paged KV cache management for model serving.", date="2023-09-12", **kwargs)


def create(client, **kwargs):
    payload = {"field": "KV Cache Management", "depth": "quick", "consent": True} | kwargs
    response = client.post("/api/research", json=payload)
    assert response.status_code == 202, response.text
    return response.json()["data"]


def finished(client, run):
    stop = monotonic() + 12
    while monotonic() < stop:
        response = client.get(f'/api/research/{run["id"]}')
        assert response.status_code == 200, response.text
        result = response.json()["data"]
        if result["status"] not in {"running", "queued"}:
            return result
        sleep(.04)
    pytest.fail(f"task did not end: {result}")


@contextmanager
def research_workspace(tmp_path, monkeypatch):
    pdf = tmp_path / "sample.pdf"
    write_pdf(pdf, "Original generated research test sample")
    pdf_bytes = pdf.read_bytes()
    fail = {"current": False}

    def download(url, output, guard, remaining, consume):
        guard()
        if fail["current"]:
            raise acquisition.DownloadError("临时连接失败")
        assert remaining >= len(pdf_bytes)
        output.write(pdf_bytes)
        consume(len(pdf_bytes))
        return url

    monkeypatch.setattr(workflow, "fetch_pdf", download)
    app = create_app(tmp_path / "data")
    with TestClient(app) as client:
        assert client.post("/api/workspace").status_code == 200
        example = work(pdfs=[{"url": "https://arxiv.org/pdf/2309.06180v2", "version": "submittedVersion",
                              "license": "", "source": "Fixture"}], topics=["Memory Management"], citations=70)
        missing = work(key="10.1234/unavailable", title="A Survey of KV Cache Management",
                       kind="review", topics=["Memory Management"])
        wrong = work(key="10.1234/other", title="Citrate Uptake in Bacteria")
        wrong.abstract = "An empirical measurement of bacterial metabolism and nutrient uptake."
        provider = FixtureProvider("Fixture", [example, missing, wrong])
        duplicate = work("FixtureAlt", citations=5)
        app.state.service.discovery.providers = [FixtureProvider("Limited", error="请求受限（429）"),
                                                  provider, FixtureProvider("FixtureAlt", [duplicate])]
        yield client, app, provider, fail


@pytest.fixture
def local(tmp_path, monkeypatch):
    with research_workspace(tmp_path, monkeypatch) as workspace:
        yield workspace


def test_workflow_reuses_documents_indexes_and_exposes_evidence(local):
    client, app, provider, _ = local
    assert client.post("/api/research", json={"field": "KV Cache Management"}).status_code == 422
    assert client.post("/api/research/plan", json={"field": "KV Cache Management"}).json()["data"]["queries"][0] == "KV Cache Management"
    assert not provider.calls
    result = finished(client, create(client, download_policy="open_access", index=True, download_limit=2))
    assert result["status"] == "succeeded", result
    assert result["finished_at"] > result["created_at"]
    assert result["completed"] == 10 and len(result["papers"]) == 2
    assert result["warnings"]["Limited"] == "请求受限（429）"
    assert len(set(provider.calls)) > 1
    assert result["usage"]["requests"] <= result["budgets"]["requests"]
    paper = next(p for p in result["papers"] if p["document_id"])
    assert {entry["source"] for entry in paper["work"]["records"]} == {"Fixture", "FixtureAlt"}
    assert paper["acquisition"]["sha256"]
    assert result["note_id"] and result["folder_id"]
    assert "题录与摘要" in client.get(f'/api/notes/{result["note_id"]}').json()["data"]["body"]
    assert client.get(f'/api/tasks/{result["task_id"]}').json()["data"]["result"]["research_id"] == result["id"]
    found = client.get("/api/documents", params={"folder": result["folder_id"]}).json()["data"]
    assert found[0]["id"] == paper["document_id"] and "Memory Management" in found[0]["tags"]
    assert paper["evaluation"]["category"] in found[0]["tags"]
    stop = monotonic() + 6
    while monotonic() < stop:
        index = client.get(f'/api/documents/{paper["document_id"]}/index').json()["data"]
        if index and index["status"] == "succeeded":
            break
        sleep(.05)
    assert index["status"] == "succeeded" and index["chunk_count"] > 0
    again = finished(client, create(client, download_policy="open_access", download_limit=2))
    assert again["status"] == "succeeded", again
    assert [p["evaluation"] for p in again["papers"]] == [p["evaluation"] for p in result["papers"]]
    reused = next(p for p in again["papers"] if p["document_id"])
    assert reused["document_id"] == paper["document_id"] and reused["acquisition"]["status"] == "reused"
    with app.state.service.sessions() as db:
        assert len(list(db.scalars(select(Document)))) == 1
        assert len(list(db.scalars(select(DocumentIndex)))) == 1
    path = f'/api/research/{result["id"]}/papers/{paper["id"]}'
    updated = client.patch(path, json={"category": "我的分类", "priority": "按需阅读", "position": 3, "tags": ["自选"]})
    updated.raise_for_status()
    edited = next(p for p in updated.json()["data"]["papers"] if p["id"] == paper["id"])
    assert edited["overrides"]["category"] == "我的分类" and edited["evaluation"] == paper["evaluation"]
    client.cookies.clear()
    client.post("/api/workspace").raise_for_status()
    assert client.get(f'/api/research/{result["id"]}').status_code == 404
    assert client.patch(path, json={"category": "别的工作区"}).status_code == 404
    assert client.post(f'/api/tasks/{result["task_id"]}/retry').status_code == 404


@pytest.mark.parametrize("edited", [False, True])
def test_download_retry_keeps_checkpoint_and_note(local, edited):
    client, _, provider, fail = local
    fail["current"] = True
    run = finished(client, create(client, download_policy="open_access"))
    assert run["status"] == "succeeded", run
    assert run["can_retry"] and not any(p["document_id"] for p in run["papers"])
    calls = list(provider.calls)
    note_url = f'/api/notes/{run["note_id"]}'
    if edited:
        client.patch(note_url, json={"title": "领域导读", "body": "用户的阅读记录"}).raise_for_status()
    fail["current"] = False
    response = client.post(f'/api/tasks/{run["task_id"]}/retry')
    assert response.status_code == 202, response.text
    recovered = finished(client, run)
    assert recovered["status"] == "succeeded" and recovered["note_id"] == run["note_id"]
    assert recovered["attempts"] == 2 and provider.calls == calls
    assert any(p["document_id"] for p in recovered["papers"])
    body = client.get(note_url).json()["data"]["body"]
    if edited:
        assert body == "用户的阅读记录"
    else:
        assert "资料库 PDF" in body


def test_research_cancel_then_resume(local):
    client, app, provider, _ = local
    gate = Event()
    provider.wait = gate
    app.state.service.discovery.providers = [provider]
    run = create(client, download_policy="metadata")
    stop = monotonic() + 5
    while not provider.calls and monotonic() < stop:
        sleep(.04)
    assert provider.calls
    assert client.post(f'/api/tasks/{run["task_id"]}/cancel').status_code == 200
    gate.set()
    assert finished(client, run)["status"] == "cancelled"
    assert client.post(f'/api/tasks/{run["task_id"]}/retry').status_code == 202
    result = finished(client, run)
    assert result["status"] == "succeeded", result
    assert result["budgets"]["downloads"] == 0
    assert not result["can_retry"]


def test_conservative_identity_and_rule_signals():
    primary = work(citations=10, references=["W25"], openalex="W24", topics=["Memory Management"])
    alternate = work("Alternate", citations=99, references=["10.1234/other"])
    formal = work("Crossref", "10.1234/formal", "KV Cache Management for Edge Serving")
    preprint = work("arXiv", "10.1234/formal", "KV Cache Management for Edge Serving", kind="preprint", arxiv="2309.06180v2")
    newer_preprint = work("arXiv", "10.1234/formal", "KV Cache Management for Edge Serving", kind="preprint", arxiv="2309.06180v3")
    distinct = work("OpenAlex", "10.1234/other", "KV Cache Management by Compression", openalex="W25")
    works = merge([asdict(w) | {"discoveries": [w.source]} for w in
                   [primary, alternate, formal, preprint, newer_preprint, distinct]])
    assert len(works) == 4
    merged = next(w for w in works if w["doi"] == primary.doi)
    assert merged["citation_counts"] == {"Fixture": 10, "Alternate": 99}
    assert merged["references"] == ["10.1234/other", "W25"]
    scope = {"field": "KV Cache Management", "focus": "Compression", "goal": "",
             "paper_limit": 10, "year_from": 2020, "year_to": 2025}
    ranked = assess(works, scope, query_plan(scope), 2026)
    assert len(ranked) == 3
    assert any(item["alternate_records"] for _, item in ranked)
    assert next(item for w, item in ranked if w["openalex"] == "W25")["inbound"] == 1
    assert ranked == assess(works, scope, query_plan(scope), 2026)


def test_provider_mapping_and_download_policy():
    primary = OpenAlex.map({"id": "https://openalex.org/W10", "display_name": "Sample", "referenced_works": ["https://openalex.org/W99"],
                            "best_oa_location": {"is_oa": True, "pdf_url": "https://arxiv.org/pdf/2309.06180"},
                            "locations": [{"is_oa": False, "pdf_url": "https://jmlr.org/test.pdf"}],
                            "abstract_inverted_index": {"Test": [1], "A": [0]}})
    assert primary.openalex == "W10" and primary.references == ["W99"] and primary.abstract == "A Test"
    assert len(primary.pdfs) == 1
    assert Crossref.map({"DOI": "10.1234/example", "title": ["Sample"], "link": [{"URL": primary.pdfs[0]["url"]}]}).pdfs == []
    assert Arxiv.interval >= 3
    assert acquisition.safe_location("https://arxiv.org/pdf/cs/9901001v2")
    for url in ("https://127.0.0.1/internal", "http://arxiv.org/pdf/2309.06180", "https://arxiv.org@127.0.0.1/pdf/2309.06180",
                "https://arxiv.org:444/pdf/2309.06180", "https://arxiv.org/abs/2309.06180",
                "https://arxiv.org.evil.test/pdf/2309.06180", "https://arxiv.org/pdf/2309.06180?q=tracking"):
        assert not acquisition.safe_location(url)


@pytest.mark.parametrize("address", ["127.0.0.1", "169.254.169.254", "::1", "::ffff:127.0.0.1", "224.1.1.1"])
def test_dns_requires_all_addresses_public(monkeypatch, address):
    monkeypatch.setattr(acquisition.socket, "getaddrinfo", lambda *args, **kwargs: [
        (0, 0, 0, "", ("8.8.8.8", 443)), (0, 0, 0, "", (address, 443)),
    ])
    with pytest.raises(acquisition.DownloadError, match="网络安全"):
        acquisition.public_addresses("arxiv.org", 1)


def test_download_revalidates_redirect(monkeypatch):
    from io import BytesIO

    class Redirect:
        status = 302

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def getheader(self, name):
            assert name == "Location"
            return "https://127.0.0.1/internal"

    class Connection:
        sock = type("Socket", (), {"settimeout": lambda self, timeout: None})()

        def request(self, method, path, headers):
            assert method == "GET" and path == "/pdf/2309.06180"

        def getresponse(self):
            return Redirect()

        def close(self):
            pass

    targets = []

    def connect(target, guard):
        targets.append(target.hostname)
        return Connection()

    monkeypatch.setattr(acquisition, "connect", connect)
    with pytest.raises(acquisition.DownloadError, match="下载安全策略"):
        acquisition.fetch_pdf("https://arxiv.org/pdf/2309.06180", BytesIO(), lambda: 10, 5000, lambda _: None)
    assert targets == ["arxiv.org"]


def test_resume_after_server_restart_keeps_completed_queries(tmp_path):
    from doclab.research.providers import BudgetExhausted

    class InterruptedProvider(FixtureProvider):
        def search(self, query, size, years, guard, charge, *, page=1, mode="relevance"):
            if self.calls:
                raise BudgetExhausted
            return super().search(query, size, years, guard, charge, page=page, mode=mode)

    sample = work()
    first = create_app(tmp_path)
    provider = InterruptedProvider("Fixture", [sample])
    with TestClient(first) as client:
        client.post("/api/workspace").raise_for_status()
        token = client.cookies.get("doclab_workspace")
        first.state.service.discovery.providers = [provider]
        run = finished(client, create(client, download_policy="metadata"))
        assert run["status"] == "failed" and run["completed"] == 2
        assert run["usage"]["candidates"] == 1
    second = create_app(tmp_path)
    replacement = FixtureProvider("Fixture", [sample])
    with TestClient(second) as client:
        client.cookies.set("doclab_workspace", token)
        second.state.service.discovery.providers = [replacement]
        client.post(f'/api/tasks/{run["task_id"]}/retry').raise_for_status()
        resumed = finished(client, run)
        assert resumed["status"] == "succeeded" and len(resumed["papers"]) == 1
        assert provider.calls[0] not in replacement.calls


def test_default_metadata_and_opt_in_single_pdf_download(local):
    client, _, _, fail = local
    fail["current"] = True
    run = finished(client, create(client))
    assert run["status"] == "succeeded"
    assert run["scope"]["download_policy"] == "metadata" and run["usage"]["download_attempts"] == 0
    assert not any(paper["document_id"] for paper in run["papers"])
    available = next(paper for paper in run["papers"] if paper["can_download"])
    unavailable = next(paper for paper in run["papers"] if not paper["can_download"])
    assert available["acquisition"]["status"] == "skipped"
    assert unavailable["acquisition"]["status"] == "unavailable"
    path = f'/api/research/{run["id"]}/papers/'
    action = path + available["id"] + "/acquire"
    assert client.post(action, json={"consent": False}).status_code == 422
    assert client.post(path + unavailable["id"] + "/acquire", json={"consent": True}).status_code == 422
    assert client.post(action, json={"consent": True}).status_code == 502
    assert client.get("/api/documents").json()["data"] == []
    fail["current"] = False
    client.patch(path + available["id"], json={"category": "系统设计", "tags": ["开放获取"]}).raise_for_status()
    response = client.post(action, json={"consent": True})
    assert response.status_code == 200, response.text
    document_id = response.json()["data"]["document_id"]
    attachment = client.get(f"/api/documents/{document_id}/file?download=true")
    assert attachment.status_code == 200 and attachment.content.startswith(b"%PDF-")
    assert attachment.headers["content-disposition"].startswith("attachment;")
    matching = client.get("/api/documents", params={"folder": run["folder_id"], "tag": "系统设计"}).json()["data"]
    assert [doc["id"] for doc in matching] == [document_id]
    assert set(matching[0]["tags"]) == {"系统设计", "开放获取"}
    repeated = client.post(action, json={"consent": True})
    assert repeated.json()["data"]["document_id"] == document_id
    current = client.get(f'/api/research/{run["id"]}').json()["data"]
    assert current["scope"]["download_policy"] == "metadata" and current["usage"]["download_attempts"] == 0
    assert "资料库 PDF" in client.get(f'/api/notes/{current["note_id"]}').json()["data"]["body"]
    assert [paper["document_id"] for paper in current["papers"] if paper["document_id"]] == [document_id]
    client.cookies.clear()
    client.post("/api/workspace").raise_for_status()
    assert client.post(action, json={"consent": True}).status_code == 404
    assert client.get(f"/api/documents/{document_id}/file?download=true").status_code == 404


def test_pdf_import_rolls_back_then_survives_restart(tmp_path, monkeypatch):
    from doclab.service import Problem

    def fail_guide(*args):
        raise Problem(500, "guide_unavailable", "无法更新导读。")

    with research_workspace(tmp_path, monkeypatch) as (client, app, _, _):
        run = finished(client, create(client))
        paper = next(p for p in run["papers"] if p["can_download"])
        run_path = f'/api/research/{run["id"]}'
        action = f'{run_path}/papers/{paper["id"]}/acquire'
        with monkeypatch.context() as patch:
            patch.setattr(workflow, "save_guide", fail_guide)
            assert client.post(action, json={"consent": True}).status_code == 502
        assert client.get("/api/documents").json()["data"] == []
        assert not list(app.state.service.originals.iterdir())
        assert all(p["document_id"] is None for p in client.get(run_path).json()["data"]["papers"])
        document_id = client.post(action, json={"consent": True}).json()["data"]["document_id"]
        token = client.cookies.get("doclab_workspace")

    with TestClient(create_app(tmp_path / "data"), cookies={"doclab_workspace": token}) as restarted:
        assert restarted.post("/api/workspace").status_code == 200
        assert restarted.post(action, json={"consent": True}).json()["data"]["document_id"] == document_id
        assert restarted.get(f"/api/documents/{document_id}/file").content.startswith(b"%PDF-")
        docs = restarted.get("/api/documents", params={"folder": run["folder_id"],
                                                      "tag": paper["evaluation"]["category"]}).json()["data"]
        assert [doc["id"] for doc in docs] == [document_id]


def test_project_incremental_membership_history_notes_and_idempotency(local):
    client, app, provider, _ = local
    initial = finished(client, create(client, download_policy="open_access", download_limit=1))
    project_id = initial["project_id"]
    path = f"/api/research/projects/{project_id}"
    imported = next(paper for paper in initial["papers"] if paper["document_id"])
    doc_id = imported["document_id"]
    note_id = initial["note_id"]
    edit = {"category": "我的主分类", "priority": "按需阅读", "position": 12, "tags": ["精读"], "reading_state": "read"}
    client.patch(f'{path}/papers/{imported["id"]}', json=edit).raise_for_status()
    client.patch(f"/api/notes/{note_id}", json={"title": "我的领域导读", "body": "保留人工导读"}).raise_for_status()
    note = client.post("/api/notes", json={"title": "研究笔记", "body": "人工证据"}).json()["data"]
    client.put(f'{path}/notes/{note["id"]}').raise_for_status()
    client.put(f'{path}/notes/{note["id"]}').raise_for_status()
    provider.works[0].venue = "Journal of Test Systems"
    provider.works.append(work(key="10.1234/new", title="KV Cache Management with Prefetching"))
    payload = {"field": "KV Cache Management", "depth": "quick", "consent": True, "project_id": project_id,
               "focus": "prefetching", "remember_scope": True, "strategy": "directions", "request_id": "1" * 32}
    response = client.post("/api/research", json=payload)
    response.raise_for_status()
    duplicate = client.post("/api/research", json=payload).json()["data"]
    assert duplicate["id"] == response.json()["data"]["id"]
    assert client.post("/api/research", json={**payload, "focus": "其他范围"}).status_code == 409
    result = finished(client, duplicate)
    assert result["folder_id"] == initial["folder_id"]
    assert result["changes"]["new_papers"]
    assert "venue" in next(item["fields"] for item in result["changes"]["metadata"] if item["work_id"] == imported["id"])
    saved = client.get(path).json()["data"]
    assert len(saved["runs"]) == 2 and len(saved["papers"]) == 3
    assert saved["scope"]["focus"] == "prefetching" and saved["guide_id"] == initial["note_id"]
    assert saved["notes"] == [{"id": note["id"], "title": note["title"]}]
    paper = next(paper for paper in saved["papers"] if paper["id"] == imported["id"])
    assert paper["document_id"] == doc_id and paper["reading_state"] == "read"
    assert paper["overrides"] == {key: value for key, value in edit.items() if key != "reading_state"}
    assert paper["run_id"] == result["id"] and paper["first_run_id"] == initial["id"]
    assert client.get(f"/api/notes/{note_id}").json()["data"]["body"] == "保留人工导读"
    assert len(client.get("/api/documents").json()["data"]) == 1
    assert client.get(f'/api/research/{initial["id"]}').json()["data"]["papers"][0]["work"]["venue"] != provider.works[0].venue

    client.delete(f'{path}/notes/{note["id"]}').raise_for_status()
    assert client.get(f'/api/notes/{note["id"]}').status_code == 200
    other = TestClient(app)
    try:
        other.post("/api/workspace").raise_for_status()
        assert other.get(path).status_code == 404
        assert other.patch(f'{path}/papers/{imported["id"]}', json=edit).status_code == 404
        assert other.post("/api/research", json=payload).status_code == 404
    finally:
        other.close()


def test_incremental_new_uses_last_discovery_and_preserves_previous_collection(local):
    from datetime import datetime, timezone

    client, _, provider, _ = local
    first = finished(client, create(client))
    current = work(key="10.1234/current", title="KV Cache Management with Modern Paging")
    current.date = datetime.now(timezone.utc).date().isoformat()
    provider.works.append(current)
    next_run = finished(client, create(client, project_id=first["project_id"], strategy="new"))
    assert next_run["changes"]["coverage"]["since"] == first["created_at"]
    assert next_run["scope"]["year_from"] == int(first["created_at"][:4])
    assert [paper["work"]["doi"] for paper in next_run["papers"]] == [current.doi]
    project = client.get(f'/api/research/projects/{first["project_id"]}').json()["data"]
    assert len(project["papers"]) == len(first["papers"]) + 1
    assert len(project["runs"]) == 2


def test_acquisition_availability_cannot_change_recommendations(local):
    client, _, _, _ = local
    run = finished(client, create(client))
    works = [paper["work"] for paper in run["papers"]]
    baseline = assess(works, run["scope"], run["plan"], evaluation_year=2026)
    blinded = assess([{**work, "pdfs": [], "access": ""} for work in works],
                     run["scope"], run["plan"], evaluation_year=2026)
    assert [(work["identity"], evaluation) for work, evaluation in baseline] == [
        (work["identity"], evaluation) for work, evaluation in blinded]


def test_project_seed_refresh_and_legacy_migration(tmp_path, monkeypatch):
    from alembic import command
    from alembic.config import Config
    from doclab.db import make_engine
    from doclab.main import PROJECT
    from doclab.models import ResearchDiscovery

    class GraphProvider(FixtureProvider):
        supports_graph = True

        def expand(self, work, size, guard, charge, *, mode):
            guard()
            charge()
            self.calls.append(("graph", work["openalex"], mode))
            return [related]

    class ArxivProvider(FixtureProvider):
        def detail(self, source_id, guard, charge):
            guard()
            charge()
            self.calls.append(("version", source_id))
            return replacement

    class CrossrefProvider(FixtureProvider):
        def detail(self, source_id, guard, charge):
            guard()
            charge()
            if source_id == replacement.doi:
                return work("Crossref", replacement.doi, seed.title, kind="proceedings-article")
            return None

    related = work("OpenAlex", "10.1234/related", "KV Cache Transfer and Paging", openalex="W42")
    seed = work("arXiv", "10.48550/arxiv.2402.02750", "KV Cache Management through Paging",
                arxiv="2402.02750", kind="preprint", openalex="W41")
    replacement = work("arXiv", "10.1234/formal-version", seed.title,
                       arxiv=seed.arxiv, kind="preprint", openalex=seed.openalex)
    graph = GraphProvider("OpenAlex", [])
    arxiv = ArxivProvider("arXiv", [seed])
    crossref = CrossrefProvider("Crossref", [])

    with research_workspace(tmp_path, monkeypatch) as (client, app, _, _):
        app.state.service.discovery.providers = [graph, arxiv, crossref]
        first = finished(client, create(client))
        project = first["project_id"]
        member = first["papers"][0]["id"]
        client.patch(f'/api/research/{first["id"]}/papers/{member}', json={"category": "迁移前手动标签"}).raise_for_status()
        cookie = client.cookies.get("doclab_workspace")

    engine = make_engine(tmp_path / "data" / "doclab.sqlite3")
    try:
        config = Config(PROJECT / "alembic.ini")
        # Recreate the old database shape while retaining the actual generated run and snapshots.
        with engine.begin() as connection:
            config.attributes["connection"] = connection
            command.downgrade(config, "0008")
    finally:
        engine.dispose()
    app = create_app(tmp_path / "data")
    with TestClient(app, cookies={"doclab_workspace": cookie}) as client:
        app.state.service.discovery.providers = [graph, arxiv, crossref]
        path = f'/api/research/projects/{first["id"]}'
        migrated = client.get(path).json()["data"]
        assert migrated["guide_id"] == first["note_id"] and migrated["folder_id"] == first["folder_id"]
        assert migrated["papers"][0]["overrides"]["category"] == "迁移前手动标签"
        with app.state.service.sessions() as db:
            assert db.get(ResearchDiscovery, (first["id"], "arxiv:2402.02750")) is not None

        on_project = {"project_id": first["id"]}
        citations = finished(client, create(client, **on_project, strategy="citations", seed_id=member))
        assert ("graph", "W41", "references") in graph.calls and ("graph", "W41", "citing") in graph.calls
        assert any(entry["title"] == related.title for entry in citations["changes"]["new_papers"])
        refreshed = finished(client, create(client, **on_project, strategy="refresh"))
        assert ("version", "2402.02750") in arxiv.calls
        assert refreshed["changes"]["versions"] == [{"work_id": member, "title": seed.title, "doi": replacement.doi}]
        assert len(client.get(path).json()["data"]["runs"]) == 3
        direct = finished(client, create(client, **on_project, queries=["arXiv:2402.02750"]))
        assert [paper["id"] for paper in direct["papers"]] == [member]
        assert "按提供的论文标识查询" in direct["papers"][0]["evaluation"]["reason"]
        assert direct["changes"]["new_discoveries"] == []
        assert direct["changes"]["new_papers"] == []
