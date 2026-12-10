from asyncio import get_running_loop, run
from pathlib import Path
from threading import Thread
from time import monotonic, sleep

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen.canvas import Canvas
from sqlalchemy import func, select

from doclab.main import create_app
from doclab.model_client import ModelConfig, ModelFailure, model_connection
from doclab.models import DocumentChunk, DocumentIndex, WorkspaceModel
from doclab.retrieval import CHUNK_SIZE, chunks_for_pages, summary_sample, vector
from model_fixture import model_server
from pdf_fixture import write_pdf
from test_workspace import upload


def wait_for_index(client, path):
    stop_at = monotonic() + 8
    while monotonic() < stop_at:
        state = client.get(path).json()["data"]
        if state["status"] not in ("queued", "running"):
            return state
        sleep(0.04)
    pytest.fail("Index task did not finish")


@pytest.fixture
def local_model(monkeypatch):
    with model_server() as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        destination = f"http://127.0.0.1:{server.server_port}"
        monkeypatch.setenv("DOCLAB_AI_BASE_URL", destination + "/v1")
        monkeypatch.setenv("DOCLAB_AI_MODEL", "doclab-test-model")
        monkeypatch.setenv("DOCLAB_AI_API_KEY", "doclab-test-only")
        try:
            yield destination, server.calls
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch):
    for var in ("DOCLAB_AI_BASE_URL", "DOCLAB_AI_MODEL", "DOCLAB_AI_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    pdf = tmp_path / "source.pdf"
    write_pdf(pdf, "DocLab Index Test")
    return create_app(tmp_path / "data"), pdf


def api_root(client, pdf):
    client.post("/api/workspace")
    identifier = upload(client, pdf)["id"]
    return f"/api/documents/{identifier}", identifier


def index_file(client, root):
    response = client.post(root + "/index")
    assert response.status_code == 202
    return wait_for_index(client, root + "/index")


def test_model_connection_probe_has_no_workspace_data(workspace, local_model):
    app, pdf = workspace
    destination, calls = local_model
    with TestClient(app) as client:
        api_root(client, pdf)
        assert client.post("/api/settings/model-test", json={"destination": "https://example.com"}).status_code == 409
        assert not calls
        result = client.post("/api/settings/model-test", json={"destination": destination})
        assert result.json() == {"data": {"connected": True}}
        assert calls[0]["sources"] == [{"id": "S1", "content": "DocLab connection test."}]
        assert calls[0]["previous_turns"] == []


def test_workspace_model_credentials_and_receipts_are_isolated(workspace, local_model, monkeypatch):
    app, pdf = workspace
    origin, calls = local_model
    base = origin + "/v1"
    monkeypatch.setenv("DOCLAB_AI_ALLOWED_BASE_URLS", base)
    for name in ("DOCLAB_AI_BASE_URL", "DOCLAB_AI_MODEL", "DOCLAB_AI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    draft = {"base_url": base, "model": "doclab-test-model", "api_key": "doclab-test-only"}
    with TestClient(app) as client:
        other = TestClient(app)
        root, _ = api_root(client, pdf)
        other.post("/api/workspace")
        tested = client.post("/api/settings/model/test", json=draft)
        assert tested.status_code == 200, tested.text
        receipt = tested.json()["data"]["receipt"]
        assert draft["api_key"] not in tested.text
        assert other.put("/api/settings/model", json={**draft, "receipt": receipt}).status_code == 409
        assert client.put("/api/settings/model", json={**draft, "model": "changed", "receipt": receipt}).status_code == 409
        saved = client.put("/api/settings/model", json={**draft, "receipt": receipt})
        assert saved.status_code == 200, saved.text
        assert saved.json()["data"]["model_key_saved"] is True
        assert draft["api_key"] not in saved.text
        assert other.get("/api/settings").json()["data"]["model"] is None
        assert client.put("/api/settings/model", json={**draft, "receipt": receipt}).status_code == 409
        with app.state.service.sessions() as db:
            settings = db.scalar(select(WorkspaceModel))
            assert settings and settings.encrypted_key and draft["api_key"] not in settings.encrypted_key

        assert index_file(client, root)["status"] == "succeeded"
        config = client.get("/api/assistant/config").json()["data"]
        question = {"question": "Reference notes", "page": 2, "consent_destination": base}
        assert client.post(root + "/analysis", json=question).status_code == 409
        stream = client.post(root + "/analysis", json={**question, "consent_model_revision": config["revision"]})
        assert "event: done" in stream.text
        assert "Reference notes" in calls[-1]["sources"][0]["content"]
        assert draft["api_key"] not in stream.text
        assert other.delete("/api/settings/model").status_code == 200
        assert client.get("/api/settings").json()["data"]["model_key_saved"] is True
        assert client.delete("/api/settings/model").status_code == 200
        assert client.get("/api/assistant/config").json()["data"]["available"] is False


def test_workspace_model_rejects_unapproved_private_addresses(workspace):
    app, _ = workspace
    with TestClient(app) as client:
        client.post("/api/workspace")
        for base in ("http://127.0.0.1:8000/api", "https://127.0.0.1/api", "https://[::ffff:127.0.0.1]"):
            response = client.post("/api/settings/model/test", json={"base_url": base, "model": "example"})
            assert response.status_code in (422, 502)
        assert client.get("/api/settings").json()["data"]["model"] is None


def test_public_model_resolution_pins_ip_and_preserves_tls_identity(monkeypatch):
    async def verify():
        records = [(2, 1, 6, "", ("93.184.216.34", 443))]

        async def resolve(*_args, **_kwargs):
            return records

        monkeypatch.setattr(get_running_loop(), "getaddrinfo", resolve)
        config = ModelConfig.create("https://model.example/v1", "example", "", trusted_endpoint=False)
        url, headers, extensions = await model_connection(config)
        assert str(url) == "https://93.184.216.34/v1/chat/completions"
        assert headers == {"Host": "model.example"}
        assert extensions == {"sni_hostname": "model.example"}
        records.append((2, 1, 6, "", ("127.0.0.1", 443)))
        with pytest.raises(ModelFailure, match="公网 HTTPS"):
            await model_connection(config)

    run(verify())


def test_page_scope_rebuild_and_workspace_isolation(workspace):
    app, pdf = workspace
    with TestClient(app) as client:
        root, identifier = api_root(client, pdf)
        assert client.get("/api/assistant/config").json()["data"] == {"available": False, "destination": None}
        question = {"question": "Reference notes"}
        assert client.post(root + "/evidence", json=question).status_code == 409
        listing = client.get("/api/documents?include_index=true").json()["data"]
        assert [(item["id"], item["index"]) for item in listing] == [(identifier, None)]
        assert index_file(client, root)["chunk_count"] == 3
        indexed = client.get("/api/tasks").json()["data"][0]
        assert indexed["result"] == {"processed_pages": 3, "index_chunks": 3}
        storage = client.get("/api/settings/storage").json()["data"]
        assert (storage["indexed_documents"], storage["index_chunks"]) == (1, 3)
        listing = client.get("/api/documents?include_index=true").json()["data"]
        assert listing[0]["index"] == {"status": "succeeded", "chunk_count": 3, "method": "index"}
        assert "index" not in client.get("/api/documents").json()["data"][0]
        sources = client.post(root + "/evidence", json=question).json()["data"]["sources"]
        assert len(sources) == 1
        assert sources[0]["page_number"] == 2 and "Reference notes" in sources[0]["content"]
        empty = client.post(root + "/evidence", json={**question, "page": 1})
        assert empty.json()["data"]["sources"] == []
        assert client.post(root + "/evidence", json={**question, "page": 4}).status_code == 422
        assert client.post(root + "/analysis", json={**question, "consent_destination": "example"}).status_code == 503
        assert index_file(client, root)["chunk_count"] == 3
        tasks = client.get("/api/tasks").json()["data"]
        assert len(tasks) == 2 and all(task["operation"] == "index" and task["document_id"] == identifier for task in tasks)
        other = TestClient(app)
        other.post("/api/workspace")
        assert other.get("/api/documents?include_index=true").json()["data"] == []
        assert other.get(root + "/index").status_code == 404
        assert other.post(root + "/index").status_code == 404
        assert other.post(root + "/evidence", json=question).status_code == 404
        assert other.post(root + "/analysis", json={**question, "consent_destination": "example"}).status_code == 404
        assert client.delete(root).status_code == 204
        with app.state.service.sessions() as db:
            assert db.get(DocumentIndex, identifier) is None
            assert db.scalar(select(func.count()).select_from(DocumentChunk)) == 0


def test_scan_without_text(workspace):
    app, pdf = workspace
    blank = Canvas(str(pdf))
    blank.rect(50, 50, 100, 100, fill=1)
    blank.showPage()
    blank.save()
    with TestClient(app) as client:
        root, _ = api_root(client, pdf)
        state = index_file(client, root)
        assert state["status"] == "failed" and "OCR" in state["error"]


def test_stream_consent_citations_summaries_and_disconnect(workspace, local_model):
    app, pdf = workspace
    destination, calls = local_model
    with TestClient(app) as client:
        root, _ = api_root(client, pdf)
        assert index_file(client, root)["status"] == "succeeded"
        config = client.get("/api/assistant/config").json()["data"]
        assert config == {"available": True, "destination": destination}
        query = {"question": "Reference notes", "page": 2}
        assert client.post(root + "/analysis", json=query).status_code == 422
        blocked = client.post(root + "/analysis", json={**query, "consent_destination": "https://other.test"})
        assert blocked.status_code == 409 and not calls
        payload = {**query, "consent_destination": destination}
        stream = client.post(root + "/analysis", json=payload)
        assert stream.headers["content-type"].startswith("text/event-stream")
        assert "event: delta" in stream.text and "event: done" in stream.text
        assert 'event: citation\ndata: {"id": "S1"' in stream.text
        assert '"page_number": 2' in stream.text and "S99" not in stream.text
        assert "Reference notes" in calls[0]["sources"][0]["content"]
        assert "Methods and evidence" not in str(calls[0]["sources"])
        assert "doclab-test-only" not in stream.text
        empty = client.post(root + "/analysis", json={**payload, "page": 1})
        assert "event: empty" in empty.text and len(calls) == 1
        summary = client.post(root + "/analysis", json={"mode": "summary", "consent_destination": destination})
        assert '"sent_chunks": 3, "total_chunks": 3' in summary.text
        assert len(calls[1]["sources"]) == 3
        failure = client.post(root + "/analysis", json={**payload, "question": "Reference notes disconnect"})
        assert "event: error" in failure.text and "event: done" not in failure.text


def test_insufficient_evidence_keeps_local_matches(workspace, local_model):
    app, pdf = workspace
    destination, calls = local_model
    with TestClient(app) as client:
        root, _ = api_root(client, pdf)
        assert index_file(client, root)["status"] == "succeeded"
        query = {"question": "What is the voltage in Reference notes?", "page": 2}
        sources = client.post(root + "/evidence", json=query).json()["data"]["sources"]
        assert [source["page_number"] for source in sources] == [2]

        stream = client.post(root + "/analysis", json={**query, "consent_destination": destination})
        assert stream.status_code == 200
        assert '"sent_chunks": 0, "total_chunks": 1' in stream.text
        assert "event: empty" in stream.text and "不足以回答" in stream.text
        assert "event: done" in stream.text and "event: delta" not in stream.text
        assert not calls
        assert client.get(root + "/conversations").json()["data"] == []


def test_partial_question_keeps_evidence_available(workspace, local_model):
    app, pdf = workspace
    destination, calls = local_model
    source = Canvas(str(pdf))
    source.drawString(72, 720, "Inspect the filters once per year.")
    source.showPage()
    source.drawString(72, 720, "The filter service record was signed by Jordan Hale.")
    source.showPage()
    source.save()

    question = "How often should filters be inspected and who signed the filter service record?"
    with TestClient(app) as client:
        root, _ = api_root(client, pdf)
        assert index_file(client, root)["status"] == "succeeded"
        query = {"question": question, "page": 1}
        sources = client.post(root + "/evidence", json=query).json()["data"]["sources"]
        assert [source["page_number"] for source in sources] == [1]

        request = {**query, "consent_destination": destination}
        partial = client.post(root + "/analysis", json=request)
        assert partial.status_code == 200
        assert '"sent_chunks": 0' in partial.text
        assert "event: empty" in partial.text and "只能回答部分问题" in partial.text
        assert "请缩小问题范围" in partial.text and "event: done" in partial.text
        assert not calls

        evidence = client.post(root + "/evidence", json={**query, "page": None}).json()["data"]["sources"]
        assert {item["page_number"] for item in evidence} == {1, 2}
        assert len({item["chunk_id"] for item in evidence}) == len(evidence) <= 8
        complete = client.post(root + "/analysis", json={**request, "page": None})
        assert complete.status_code == 200
        assert "event: citation" in complete.text and "event: done" in complete.text
        assert f'"page_number": {evidence[0]["page_number"]}' in complete.text
        assert len(calls) == 1 and len(calls[0]["sources"]) == 2


def test_alias_retrieval_keeps_page_scope_and_original_citation(workspace, local_model):
    app, pdf = workspace
    destination, calls = local_model
    source = Canvas(str(pdf))
    source.drawString(72, 720, "Humidity varies. A sensor handbook is available.")
    source.showPage()
    passage = "The humidity sensor records a reading every ten minutes."
    source.drawString(72, 720, passage)
    source.showPage()
    source.save()

    question = "How often does the moisture monitor sample?"
    with TestClient(app) as client:
        root, _ = api_root(client, pdf)
        assert index_file(client, root)["status"] == "succeeded"
        query = {"question": question, "page": 1}
        assert client.post(root + "/evidence", json=query).json()["data"]["sources"] == []
        query["page"] = 2
        matches = client.post(root + "/evidence", json=query).json()["data"]["sources"]
        assert [(item["page_number"], item["content"]) for item in matches] == [(2, passage)]

        result = client.post(root + "/analysis", json={**query, "consent_destination": destination})
        assert result.status_code == 200
        assert "event: citation" in result.text and '"page_number": 2' in result.text
        assert calls[0]["question"] == question
        assert calls[0]["sources"] == [{"id": "S1", "content": passage}]


def test_reranking_promotes_supporting_detail_without_changing_scope(workspace, local_model):
    app, pdf = workspace
    destination, calls = local_model
    source = Canvas(str(pdf))
    source.drawString(72, 720, "Backup battery voltage check. The battery voltage label belongs on the front panel.")
    source.showPage()
    passage = "The backup battery voltage is 24 V. Replacement batteries must fit in the original bay."
    source.drawString(72, 720, passage)
    source.showPage()
    source.save()

    question = {"question": "What is the backup battery voltage?"}
    with TestClient(app) as client:
        root, _ = api_root(client, pdf)
        assert index_file(client, root)["status"] == "succeeded"
        scoped = client.post(root + "/evidence", json={**question, "page": 1}).json()["data"]["sources"]
        assert [item["page_number"] for item in scoped] == [1]
        ranked = client.post(root + "/evidence", json=question).json()["data"]["sources"]
        assert [item["page_number"] for item in ranked] == [2, 1]

        stream = client.post(root + "/analysis", json={**question, "consent_destination": destination})
        assert stream.status_code == 200
        assert "event: citation" in stream.text and '"page_number": 2' in stream.text
        assert calls[0]["sources"][0] == {"id": "S1", "content": passage}


def test_chunk_boundaries_and_chinese_terms():
    text = "实验123包含中文正文。" * 100
    chunks = list(chunks_for_pages("doc", [{"page_number": 3, "content": text}]))
    assert len(chunks) > 1 and all(len(item.content) <= CHUNK_SIZE for item in chunks)
    assert chunks[1].page_number == 3 and chunks[0].content[-110:] == chunks[1].content[:110]
    assert vector("中文实验 ABC123中文")["中文"] == 2
    large = chunks * 15
    sampled = summary_sample(large)
    assert len(sampled) == 12 and sampled[0] is large[0] and sampled[-1] is large[-1]


def test_history_context_selection_and_note_survive_reindex(workspace, local_model):
    import json

    app, pdf = workspace
    destination, calls = local_model
    with TestClient(app) as client:
        root, document_id = api_root(client, pdf)
        assert index_file(client, root)["status"] == "succeeded"
        base = {"question": "Reference notes", "page": 2, "consent_destination": destination}

        def completion(payload):
            response = client.post(root + "/analysis", json=payload)
            assert response.status_code == 200, response.text
            terminal = response.text.split("event: done\ndata: ")[1].splitlines()[0]
            return json.loads(terminal)

        first = completion(base)
        conversation = first["conversation_id"]
        follow = completion({**base, "conversation_id": conversation})
        assert follow["conversation_id"] == conversation
        assert calls[1]["previous_turns"][0]["question"] == "Reference notes"
        recent = completion({**base, "page": 3, "question": "Final conclusion", "conversation_id": conversation})
        assert "previous_turns" in calls[2] and calls[2]["previous_turns"] == []
        forged = client.post(root + "/analysis", json={**base, "mode": "translate",
                             "selected_text": "Final conclusion", "target_language": "中文"})
        assert forged.status_code == 422 and len(calls) == 3
        translated = completion({**base, "mode": "translate", "selected_text": "Reference notes",
                                 "target_language": "中文", "conversation_id": conversation})
        assert translated["answer_id"] not in (first["answer_id"], recent["answer_id"])
        assert calls[-1]["question"] == "将选中文字翻译为 中文"
        assert calls[-1]["sources"] == [{"id": "S1", "content": "Reference notes"}]

        assert index_file(client, root)["chunk_count"] == 3
        saved = client.get(f"{root}/conversations/{conversation}").json()["data"]["answers"]
        first_restored = next(item for item in saved if item["id"] == first["answer_id"])
        assert first_restored["parts"][1]["page_number"] == 2
        assert "Reference notes" in first_restored["parts"][1]["content"]
        assert client.get(root + "/conversations").json()["data"][0]["id"] == conversation
        source_path = "/api/notes/from-answer/" + first["answer_id"]
        note = client.post(source_path).json()["data"]
        assert client.post(source_path).json()["data"]["id"] == note["id"]
        assert note["origin"] == "assistant" and "文档助手生成" in note["body"]
        assert note["sources"][0]["document_id"] == document_id
        assert note["sources"][0]["page"] == 2
        edit = client.patch(f"/api/notes/{note['id']}", json={"title": "My note", "body": "# Edited",
                                       "document_id": document_id})
        assert edit.json()["data"]["body"] == "# Edited"
        assert client.get("/api/notes", params={"document_id": document_id}).json()["data"][0]["title"] == "My note"

        other = TestClient(app)
        other.post("/api/workspace")
        assert other.get(f"{root}/conversations/{conversation}").status_code == 404
        assert other.get(f"/api/notes/{note['id']}").status_code == 404
        assert other.post(source_path).status_code == 404
        cookies = dict(client.cookies)

    with TestClient(app, cookies=cookies) as client:
        history = client.get(f"{root}/conversations/{conversation}").json()["data"]
        assert len(history["answers"]) == 4
        assert client.delete(root).status_code == 204
        retained = client.get(f"/api/notes/{note['id']}").json()["data"]
        assert retained["document_id"] is None and retained["answer_id"] is None
        assert retained["body"] == "# Edited"
        assert retained["origin"] == "assistant" and retained["sources"] == note["sources"]
        assert client.delete(f"/api/notes/{note['id']}").status_code == 204
