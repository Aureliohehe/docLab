from threading import Event
from time import monotonic, sleep

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from sqlalchemy import func, select

from doclab.backup import snapshot
from doclab.dependencies import workspace_key
from doclab.main import create_app
from doclab.models import Task
from doclab.pdf_worker import MAX_PAGES
from doclab.workspace_models import MODEL_KEY_FILE
from pdf_fixture import write_pdf
from test_workspace import task, upload


def test_built_web_routes_and_api_are_separate(tmp_path, monkeypatch):
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<title>DocLab built app</title>")
    (web / "assets" / "bundle-v1.js").write_text("void 0")
    monkeypatch.setenv("DOCLAB_STATIC_DIR", str(web))
    with TestClient(create_app(tmp_path / "data")) as client:
        for route in ("/", "/reader/document-1", "/notes"):
            response = client.get(route)
            assert response.status_code == 200 and "DocLab built app" in response.text
            assert response.headers["cache-control"] == "no-cache"
        assert client.get("/assets/bundle-v1.js").headers["cache-control"].endswith("immutable")
        for missing in ("/assets/missing", "/pdfjs/missing", "/missing.svg", "/api/missing"):
            assert client.get(missing).status_code == 404
        assert client.get("/api/health").json()["data"]["status"] == "ok"


def test_snapshot_and_restore_documents_tasks_and_notes(tmp_path):
    original = tmp_path / "original-data"
    copy = tmp_path / "backup"
    restored = tmp_path / "restored"
    pdf = tmp_path / "demo.pdf"
    write_pdf(pdf, "Backup demonstration")
    with TestClient(create_app(original)) as client:
        client.post("/api/workspace")
        document = upload(client, pdf)
        note = client.post("/api/notes", json={"title": "Snapshot", "body": "# Saved",
                                               "document_id": document["id"]}).json()["data"]
        artifact = task(client, "extract", [document["id"]], "1")["artifacts"][0]
        cookies = dict(client.cookies)
        with pytest.raises(ValueError, match="Stop the source backend"):
            snapshot(original, copy)
        assert not copy.exists()

    snapshot(original, copy)
    with pytest.raises(FileExistsError):
        snapshot(original, copy)
    snapshot(copy, restored)
    assert (restored / MODEL_KEY_FILE).read_bytes() == (original / MODEL_KEY_FILE).read_bytes()
    assert (restored / MODEL_KEY_FILE).stat().st_mode & 0o777 == 0o600
    with TestClient(create_app(restored), cookies=cookies) as client:
        assert client.get(f"/api/documents/{document['id']}/file").content == pdf.read_bytes()
        assert client.get(f"/api/artifacts/{artifact['id']}/file").content.startswith(b"%PDF-")
        assert client.get(f"/api/notes/{note['id']}").json()["data"]["body"] == "# Saved"
        assert client.get("/api/tasks").json()["data"][0]["status"] == "succeeded"


def test_local_workspace_loads_existing_data_without_a_cookie(tmp_path, monkeypatch):
    data = tmp_path / "data"
    pdf = tmp_path / "source.pdf"
    write_pdf(pdf, "Local workspace PDF")
    with TestClient(create_app(data)) as client:
        client.post("/api/workspace").raise_for_status()
        older = upload(client, pdf)
        older_token = client.cookies.get("doclab_workspace")
        client.cookies.clear()
        client.post("/api/workspace").raise_for_status()
        recent_token = client.cookies.get("doclab_workspace")
        recent = upload(client, pdf)
        note = client.post("/api/notes", json={"title": "Saved locally", "body": "Local text"}).json()["data"]

    options = {"client": ("127.0.0.1", 50000)}
    with TestClient(create_app(data, workspace_mode="local"), base_url="http://127.0.0.1", **options) as client:
        response = client.post("/api/workspace")
        assert response.status_code == 200 and "set-cookie" not in response.headers
        draft_scope = response.json()["data"]["draft_scope"]
        client.cookies.set("doclab_workspace", recent_token)
        migrated = client.post("/api/workspace").json()["data"]
        assert migrated["draft_scope"] == draft_scope
        assert migrated["legacy_draft_scope"] == workspace_key("doclab-drafts:" + recent_token)[:32]
        assert client.get(f'/api/documents/{recent["id"]}/file').content == pdf.read_bytes()
        assert client.get(f'/api/notes/{note["id"]}').json()["data"]["body"] == "Local text"
        assert client.get(f'/api/documents/{older["id"]}/file').status_code == 404
        assert client.get("/api/documents", headers={"Host": "outside.example"}).status_code == 403
        assert client.get("/api/documents", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
        assert client.get("/api/documents", headers={"Origin": "http://localhost:5173"}).status_code == 403
        remote = TestClient(client.app, base_url="http://127.0.0.1", client=("192.0.2.1", 50000))
        try:
            assert remote.get("/api/documents").status_code == 403
        finally:
            remote.close()

    # A different browser may still have a cookie from an older installation.
    with TestClient(create_app(data, workspace_mode="local"), base_url="http://localhost",
                    cookies={"doclab_workspace": older_token}, **options) as client:
        response = client.post("/api/workspace").json()["data"]
        assert response["draft_scope"] == draft_scope and "legacy_draft_scope" not in response
        assert [doc["id"] for doc in client.get("/api/documents").json()["data"]] == [recent["id"]]

    monkeypatch.setenv("DOCLAB_LOCAL_WORKSPACE_ID", workspace_key(older_token))
    with TestClient(create_app(data, workspace_mode="local"), base_url="http://localhost", **options) as client:
        assert [doc["id"] for doc in client.get("/api/documents").json()["data"]] == [older["id"]]
    monkeypatch.delenv("DOCLAB_LOCAL_WORKSPACE_ID")

    restored = tmp_path / "restored"
    snapshot(data, restored)
    with TestClient(create_app(restored, workspace_mode="local"), base_url="http://localhost", **options) as client:
        assert [doc["id"] for doc in client.get("/api/documents").json()["data"]] == [older["id"]]


def test_fresh_local_workspace_can_save_without_a_cookie(tmp_path):
    data = tmp_path / "data"
    with TestClient(create_app(data, workspace_mode="local"), base_url="http://[::1]",
                    client=("::1", 50000)) as client:
        response = client.post("/api/notes", json={"title": "First note", "body": "Saved"})
        assert response.status_code == 201
        assert not client.cookies
    with TestClient(create_app(data, workspace_mode="local"), base_url="http://127.0.0.1",
                    client=("127.0.0.1", 50000)) as client:
        notes = client.get("/api/notes").json()["data"]
        assert [note["title"] for note in notes] == ["First note"]


def test_page_limit_rejects_without_persisting_file(tmp_path):
    invalid = tmp_path / "oversized.pdf"
    with PdfWriter() as writer:
        for _ in range(MAX_PAGES + 1):
            writer.add_blank_page(width=100, height=100)
        writer.write(invalid)
    with TestClient(create_app(tmp_path / "data")) as client:
        client.post("/api/workspace")
        result = client.post("/api/documents", files={"file": ("oversized.pdf", invalid.read_bytes(), "application/pdf")})
        assert result.status_code == 422 and "500" in result.json()["error"]["message"]
        assert client.get("/api/documents").json()["data"] == []
    assert not list((tmp_path / "data" / "originals").iterdir())
    assert not list((tmp_path / "data" / "staging").iterdir())


def test_queued_cancellation_and_retry_preserve_task_inputs(tmp_path, monkeypatch):
    pdf = tmp_path / "source.pdf"
    write_pdf(pdf, "Task centre cancellation")
    app = create_app(tmp_path / "data")
    with TestClient(app) as client:
        client.post("/api/workspace")
        source = upload(client, pdf)
        service = app.state.service
        run_pdf = service.pdf
        started, release = Event(), Event()

        def pause_first(payload):
            if payload["operation"] == "extract" and not started.is_set():
                started.set()
                assert release.wait(8)
            return run_pdf(payload)

        monkeypatch.setattr(service, "pdf", pause_first)
        params = {"operation": "extract", "documents": [source["id"]], "ranges": "3,1"}
        try:
            first = client.post("/api/tasks", json=params).json()["data"]
            assert started.wait(5)
            assert client.post(f"/api/tasks/{first['id']}/cancel").status_code == 409
            queued = client.post("/api/tasks", json=params).json()["data"]
            prefix = f"/api/tasks/{queued['id']}"
            other = TestClient(app)
            other.post("/api/workspace")
            assert other.post(prefix + "/cancel").status_code == 404
            assert other.post(prefix + "/retry").status_code == 404
            cancelled = client.post(prefix + "/cancel").json()["data"]
            assert cancelled["status"] == "cancelled"
            assert cancelled["started_at"] is None and cancelled["finished_at"]
            retry = client.post(prefix + "/retry").json()["data"]
            assert retry["id"] != queued["id"] and retry["status"] == "queued"
            assert client.post(prefix + "/retry").json()["data"]["id"] == retry["id"]
        finally:
            release.set()
        deadline = monotonic() + 8
        while monotonic() < deadline:
            result = client.get(f"/api/tasks/{retry['id']}/details").json()["data"]
            if result["status"] == "succeeded":
                break
            sleep(0.04)
        assert result["status"] == "succeeded"
        assert result["created_at"] <= result["started_at"] <= result["finished_at"]
        assert result["details"]["groups"] == [[3, 1]]
        assert result["details"]["retry_of"] == queued["id"]
        assert result["result"]["output_pages"] == [2]
        assert client.get(prefix).json()["data"]["artifacts"] == []


def test_task_queue_backpressure_then_recovers(tmp_path, monkeypatch):
    pdf = tmp_path / "source.pdf"
    write_pdf(pdf, "Queue demonstration")
    app = create_app(tmp_path / "data")
    release = Event()
    started = Event()
    with TestClient(app) as client:
        client.post("/api/workspace")
        document = upload(client, pdf)
        service = app.state.service
        original = service.run_task

        def wait_then_run(task_id):
            started.set()
            assert release.wait(10)
            original(task_id)

        monkeypatch.setattr(service, "run_task", wait_then_run)
        request = {"operation": "extract", "documents": [document["id"]], "ranges": "1"}
        try:
            assert client.post("/api/tasks", json=request).status_code == 202
            assert started.wait(3)
            assert all(client.post("/api/tasks", json=request).status_code == 202 for _ in range(7))
            overflow = client.post("/api/tasks", json=request)
            assert overflow.status_code == 429 and overflow.json()["error"]["code"] == "queue_full"
        finally:
            release.set()
    with TestClient(app), app.state.service.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Task).where(Task.status == "succeeded")) == 8
