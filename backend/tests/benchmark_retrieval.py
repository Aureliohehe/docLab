"""Run with pytest -q -s tests/benchmark_retrieval.py from backend/."""

import json
from hashlib import sha256
from pathlib import Path
from statistics import mean

from fastapi.testclient import TestClient
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.pdfmetrics import registerFont
from reportlab.pdfgen.canvas import Canvas

from doclab.main import create_app
from test_assistant import api_root, index_file, local_model

K_VALUES = (1, 3, 5, 8)


def index_pdf(client, path, pages, font):
    pdf = Canvas(str(path))
    for text in pages:
        pdf.setFont(font, 12)
        pdf.drawString(72, 720, text)
        pdf.showPage()
    pdf.save()
    root, _ = api_root(client, path)
    assert index_file(client, root)["status"] == "succeeded"

    # Check extraction for every labelled or distractor page before evaluating ranking.
    for page, text in enumerate(pages, 1):
        response = client.post(root + "/evidence", json={"mode": "summary", "page": page})
        samples = response.raise_for_status().json()["data"]["sources"]
        assert any(text in item["content"] for item in samples), (path.name, page, samples)
    return root


def evaluate_case(client, root, case, document, destination, calls):
    scope = case.get("page")
    gold = {int(page): text for page, text in case["gold"].items()}
    for page, text in gold.items():
        assert 1 <= page <= len(document) and text in document[page - 1], case["id"]
        assert scope is None or page == scope, case["id"]

    query = {"question": case["question"], "page": scope}
    response = client.post(root + "/evidence", json=query)
    sources = response.raise_for_status().json()["data"]["sources"]
    pages = [item["page_number"] for item in sources]
    assert scope is None or all(page == scope for page in pages), case["id"]
    hits = []
    for item in sources:
        page = item["page_number"]
        passage = gold.get(page)
        hits.append(page if passage and passage in item["content"] else None)

    call_count = len(calls)
    response = client.post(root + "/analysis", json={**query, "consent_destination": destination})
    events = [line.removeprefix("event: ") for line in response.raise_for_status().text.splitlines()
              if line.startswith("event: ")]
    assert events and events[-1] == "done", (case["id"], response.text)
    recall = None
    if gold:
        recall = {k: len({page for page in hits[:k] if page is not None}) / len(gold) for k in K_VALUES}
    return {
        "id": case["id"], "group": case["group"], "question": case["question"],
        "scope": scope, "gold_pages": list(gold), "retrieved_pages": pages,
        "first_hit_rank": next((rank for rank, hit in enumerate(hits, 1) if hit is not None), None),
        "recall": recall,
        "model_calls": len(calls) - call_count,
    }


def summarize(results):
    answerable = [row for row in results if row["gold_pages"]]
    unanswerable = [row for row in results if not row["gold_pages"]]
    summary = {"cases": len(results)}
    if answerable:
        summary["recall"] = {k: mean(row["recall"][k] for row in answerable) for k in K_VALUES}
        summary["mrr"] = mean(1 / row["first_hit_rank"] if row["first_hit_rank"] else 0 for row in answerable)
    if unanswerable:
        summary["false_retrieval_rate"] = mean(bool(row["retrieved_pages"]) for row in unanswerable)
        summary["false_model_call_rate"] = mean(row["model_calls"] > 0 for row in unanswerable)
    return summary


def test_single_document_retrieval_benchmark(tmp_path, local_model):
    fixture = Path(__file__).with_name("retrieval_cases.json").read_bytes()
    dataset = json.loads(fixture)
    documents, cases = dataset["documents"], dataset["cases"]
    assert cases and len({case["id"] for case in cases}) == len(cases)
    registerFont(UnicodeCIDFont("STSong-Light"))
    fonts = {"en": "Helvetica", "zh": "STSong-Light"}
    destination, calls = local_model
    with TestClient(create_app(tmp_path / "data")) as client:
        roots = {lang: index_pdf(client, tmp_path / f"{lang}.pdf", pages, fonts[lang])
                 for lang, pages in documents.items()}
        results = []
        for case in cases:
            document = case["document"]
            results.append(evaluate_case(client, roots[document], case, documents[document], destination, calls))

    groups = sorted({row["group"] for row in results})
    report = {
        "dataset_sha256": sha256(fixture).hexdigest(),
        "answerable": summarize([row for row in results if row["gold_pages"]]),
        "unanswerable": summarize([row for row in results if not row["gold_pages"]]),
        "groups": {group: summarize([row for row in results if row["group"] == group]) for group in groups},
        "cases": results,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
