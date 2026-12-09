import subprocess

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen.canvas import Canvas

from doclab.main import create_app
from doclab.settings import OCR_MAX_PAGES
from pdf_fixture import write_pdf
from test_assistant import api_root, wait_for_index
from test_workspace import task


@pytest.fixture
def library(tmp_path):
    pdf = tmp_path / "source.pdf"
    write_pdf(pdf, "DocLab Format Tests")
    with TestClient(create_app(tmp_path / "data")) as client:
        yield client, pdf


@pytest.mark.parametrize("operation,extension,header", [
    ("text", ".txt", "text/plain"), ("markdown", ".md", "text/markdown"), ("png", ".png", "image/png"),
])
def test_export_formats(library, operation, extension, header):
    client, pdf = library
    settings = client.post("/api/workspace")
    assert settings.status_code == 200
    if operation == "png" and not client.get("/api/settings").json()["data"]["png"]:
        pytest.skip("Poppler is unavailable")
    _, identifier = api_root(client, pdf)
    result = task(client, operation, [identifier], "2")
    output = result["artifacts"][0]
    assert output["name"].endswith(extension)
    data = client.get(f"/api/artifacts/{output['id']}/file")
    assert data.headers["content-type"].startswith(header)
    if operation == "png":
        assert data.content.startswith(b"\x89PNG\r\n\x1a\n")
    else:
        assert "Reference notes" in data.text and "Methods and evidence" not in data.text
        assert data.text.startswith("## 第 2 页" if operation == "markdown" else "第 2 页")


def test_ocr_recognizes_raster_and_builds_index(library):
    client, pdf = library
    client.post("/api/workspace")
    settings = client.get("/api/settings").json()["data"]
    if "eng" not in settings["ocr_languages"]:
        pytest.skip("Poppler and English Tesseract data are required")
    assert client.patch("/api/settings", json={"ocr_language": "eng"}).json()["data"]["ocr_language"] == "eng"
    image = pdf.with_name("scan")
    subprocess.run(["pdftoppm", "-f", "2", "-l", "2", "-singlefile", "-png", "-r", "150", str(pdf), str(image)],
                   check=True)
    scan = pdf.with_name("raster.pdf")
    document = Canvas(str(scan))
    width, height = document._pagesize
    document.drawImage(str(image.with_suffix(".png")), 0, 0, width=width, height=height)
    document.showPage()
    document.save()
    root, _ = api_root(client, scan)
    assert client.post(f"{root}/index?method=ocr").status_code == 202
    result = wait_for_index(client, f"{root}/index")
    assert result["status"] == "succeeded" and result["method"] == "ocr", result
    seeds = client.post(f"{root}/evidence", json={"question": "Reference notes", "page": 1}).json()["data"]["sources"]
    assert seeds[0]["page_number"] == 1 and "Reference notes" in seeds[0]["content"]
    job = client.get("/api/tasks").json()["data"][0]
    assert job["operation"] == "ocr"
    artifact = client.get(f"/api/artifacts/{job['artifacts'][0]['id']}/file")
    assert "Reference notes" in artifact.text


def test_ocr_page_limit(library, monkeypatch):
    client, source = library
    monkeypatch.setitem(client.app.state.capabilities, "ocr_languages", ["eng"])
    write_pdf(source, "OCR page limit", pages=OCR_MAX_PAGES)
    root, _ = api_root(client, source)
    assert client.post(f"{root}/index?method=ocr").status_code == 202
    assert wait_for_index(client, f"{root}/index")["status"] == "succeeded"

    oversized = source.with_name("oversized.pdf")
    write_pdf(oversized, "OCR page limit", pages=OCR_MAX_PAGES + 1)
    root, _ = api_root(client, oversized)
    response = client.post(f"{root}/index?method=ocr")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "ocr_too_large"
