from io import BytesIO
from time import monotonic, sleep

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader
from sqlalchemy import select

from doclab.main import create_app
from doclab.models import Task, Workspace, identifier
from doclab.service import Problem, page_groups

from pdf_fixture import write_pdf


@pytest.fixture
def setup(tmp_path):
    pdf = tmp_path / "research.pdf"
    write_pdf(pdf, "Course Research")
    app = create_app(tmp_path / "data")
    with TestClient(app) as client:
        assert client.post("/api/workspace").status_code == 200
        yield client, pdf, app


def upload(client, pdf, name="research.pdf"):
    response = client.post("/api/documents", files={"file": (name, pdf.read_bytes(), "application/pdf")})
    assert response.status_code == 201, response.text
    return response.json()["data"]


def task(client, operation, documents, ranges="", angle=90, **options):
    response = client.post("/api/tasks", json={"operation": operation, "documents": documents,
                                               "ranges": ranges, "angle": angle, **options})
    assert response.status_code == 202, response.text
    identifier = response.json()["data"]["id"]
    deadline = monotonic() + 10
    while monotonic() < deadline:
        result = client.get(f"/api/tasks/{identifier}").json()["data"]
        if result["status"] not in ("queued", "running"):
            assert result["status"] == "succeeded", result
            return result
        sleep(0.04)
    pytest.fail("Task did not finish")


def artifact_pdf(client, artifact_id):
    response = client.get(f"/api/artifacts/{artifact_id}/file")
    assert response.status_code == 200
    assert "attachment" in response.headers["content-disposition"]
    return PdfReader(BytesIO(response.content))


def test_metadata_and_download(setup):
    client, pdf, _ = setup
    record = upload(client, pdf, "文献.pdf")
    assert (record["pages"], record["name"]) == (3, "文献.pdf")
    folder = client.post("/api/folders", json={"name": "课程设计"}).json()["data"]["id"]
    document = f"/api/documents/{record['id']}"
    updated = client.patch(document, json={"tags": ["课堂", "课堂", "综述"], "favorite": True,
                                           "folder_id": folder, "name": "说明.pdf"})
    assert updated.json()["data"]["tags"] == ["综述", "课堂"]
    data = client.get("/api/documents", params={"q": "课堂", "folder": folder, "favorite": "true"})
    assert [doc["name"] for doc in data.json()["data"]] == ["说明.pdf"]
    assert client.get(document + "/file?download=true").content == pdf.read_bytes()
    partial = client.get(document + "/file", headers={"Range": "bytes=0-4"})
    assert partial.status_code == 206 and partial.content == b"%PDF-"
    assert client.delete(document).status_code == 204
    assert client.get(document + "/file").status_code == 404


@pytest.mark.parametrize(("operation", "ranges", "expected"), [
    ("merge", "", [6]), ("split", "1-2,3", [2, 1]), ("rotate", "2", [3]), ("extract", "3,1", [2]),
])
def test_pdf_operations(setup, operation, ranges, expected):
    client, pdf, _ = setup
    ids = [upload(client, pdf)["id"]]
    if operation == "merge":
        alternate = pdf.with_name("alternate.pdf")
        write_pdf(alternate, "Alternate Research")
        ids.insert(0, upload(client, alternate, "alternate.pdf")["id"])
    result = task(client, operation, ids, ranges, 180)
    outputs = [artifact_pdf(client, item["id"]) for item in result["artifacts"]]
    assert [len(output.pages) for output in outputs] == expected
    if operation == "rotate":
        assert [page.rotation for page in outputs[0].pages] == [0, 180, 0]
    if operation == "extract":
        assert "Final conclusion" in outputs[0].pages[0].extract_text()
        assert "Methods and evidence" in outputs[0].pages[1].extract_text()
    if operation == "merge":
        assert "Alternate Research" in outputs[0].pages[0].extract_text()
        assert "Course Research" in outputs[0].pages[3].extract_text()
    persisted = client.get("/api/tasks").json()["data"]
    assert persisted[0] == result


def test_isolation_and_validation(setup):
    client, pdf, app = setup
    document_id = upload(client, pdf)["id"]
    result = task(client, "extract", [document_id], "1")
    other = TestClient(app)
    document = f"/api/documents/{document_id}"
    assert other.get(document).status_code == 401
    assert other.post("/api/workspace").status_code == 200
    assert other.get(document + "/file").status_code == 404
    assert other.delete(document).status_code == 404
    assert other.get(f"/api/artifacts/{result['artifacts'][0]['id']}/file").status_code == 404
    assert other.post(f"/api/artifacts/{result['artifacts'][0]['id']}/document").status_code == 404
    assert other.post("/api/tasks", json={"operation": "extract", "documents": [document_id], "ranges": "1"}).status_code == 404
    assert client.post("/api/folders", json={"name": "Bad origin"},
                       headers={"Origin": "https://other.test"}).status_code == 403
    fake = client.post("/api/documents", files={"file": ("fake.pdf", b"not a pdf", "application/pdf")})
    assert fake.status_code == 422
    oversized = client.post("/api/documents", headers={"Content-Length": str(41 * 1024 ** 2)})
    assert oversized.status_code == 413


def test_named_output_can_be_reused_without_duplicate_import(setup):
    client, pdf, _ = setup
    original = upload(client, pdf)
    second = upload(client, pdf, "second.pdf")
    merged = task(client, "merge", [original["id"], second["id"]], output_name="整理稿.pdf")
    artifact = merged["artifacts"][0]
    assert artifact["name"] == "整理稿.pdf"
    import_url = f"/api/artifacts/{artifact['id']}/document"
    inline = client.get(f"/api/artifacts/{artifact['id']}/file?download=false")
    assert inline.headers["content-disposition"].startswith("inline")
    imported = client.post(import_url)
    assert imported.status_code == 201
    document = imported.json()["data"]
    assert (document["name"], document["pages"]) == ("整理稿.pdf", 6)
    assert client.post(import_url).json()["data"]["id"] == document["id"]
    assert len(client.get("/api/documents").json()["data"]) == 3
    extracted = task(client, "extract", [document["id"]], page_numbers=[3, 1])
    result = artifact_pdf(client, extracted["artifacts"][0]["id"])
    assert ["Final conclusion" in page.extract_text() for page in result.pages] == [True, False]
    assert client.get(f"/api/documents/{original['id']}/file").content == pdf.read_bytes()

    invalid = client.post("/api/tasks", json={"operation": "extract", "documents": [document["id"]],
                                              "ranges": "1", "page_numbers": [2]})
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "invalid_pages"


def test_restart_recovers_tasks_and_retains_documents(tmp_path):
    path = tmp_path / "data"
    app = create_app(path)
    pdf = tmp_path / "source.pdf"
    write_pdf(pdf, "Recovery")
    with TestClient(app) as client:
        client.post("/api/workspace")
        document_id = upload(client, pdf)["id"]
        artifact_id = task(client, "extract", [document_id], "1")["artifacts"][0]["id"]
        cookies = dict(client.cookies)
        with app.state.service.sessions.begin() as db:
            key = db.scalar(select(Workspace.id))
            stalled = Task(workspace_id=key, operation="extract", status="running",
                           parameters={"documents": [document_id]})
            db.add(stalled)
            db.flush()
            task_id = stalled.id
    staging = path / "staging"
    partial_upload = staging / f"{identifier()}.upload"
    partial_upload.write_bytes(b"partial upload")
    task_dir = staging / task_id
    task_dir.mkdir()
    (task_dir / "0.pdf").write_bytes(b"partial output")
    other_file = staging / "keep.txt"
    other_file.write_text("unrelated file")
    linked_dir = staging / identifier()
    linked_dir.symlink_to(path / "originals", target_is_directory=True)

    with TestClient(create_app(path), cookies=cookies) as client:
        assert client.get(f"/api/documents/{document_id}/file").content == pdf.read_bytes()
        assert client.get(f"/api/tasks/{task_id}").json()["data"]["status"] == "failed"
        assert len(artifact_pdf(client, artifact_id).pages) == 1
        assert not partial_upload.exists()
        assert not task_dir.exists()
        assert other_file.read_text() == "unrelated file"
        assert linked_dir.is_symlink()


@pytest.mark.parametrize("value", ["", "0", "4", "3-1", "1,,3", "1-3," * 20 + "1"])
def test_invalid_page_ranges(value):
    with pytest.raises(Problem):
        page_groups(value, 3)
