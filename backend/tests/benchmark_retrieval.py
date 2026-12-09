"""Run with pytest -q -s tests/benchmark_retrieval.py from backend/."""

import json
from hashlib import sha256
from pathlib import Path
from statistics import mean

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.pdfmetrics import registerFont
from reportlab.pdfgen.canvas import Canvas

from doclab import assistant, retrieval
from doclab.main import create_app
from doclab.question_evidence import EvidenceStatus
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


def model_attempt(client, root, query, destination, calls, case_id):
    call_count = len(calls)
    response = client.post(root + "/analysis", json={**query, "consent_destination": destination})
    events = [line.removeprefix("event: ") for line in response.raise_for_status().text.splitlines()
              if line.startswith("event: ")]
    assert events and events[-1] == "done", (case_id, response.text)
    return len(calls) - call_count


def evaluate_variant(client, root, query, gold, destination, calls, monkeypatch, case_id, *, review=False):
    response = client.post(root + "/evidence", json=query)
    sources = response.raise_for_status().json()["data"]["sources"]
    pages = [item["page_number"] for item in sources]
    assert query["page"] is None or all(page == query["page"] for page in pages), case_id
    hits = []
    for item in sources:
        page = item["page_number"]
        passage = gold.get(page)
        hits.append(page if passage and passage in item["content"] else None)

    with monkeypatch.context() as patch:
        patch.setattr(assistant, "assess_question_evidence", lambda question, passages: EvidenceStatus.SUFFICIENT)
        baseline_calls = model_attempt(client, root, query, destination, calls, case_id)
    model_calls = model_attempt(client, root, query, destination, calls, case_id)
    recall = None
    if gold:
        recall = {k: len({page for page in hits[:k] if page is not None}) / len(gold) for k in K_VALUES}
    result = {
        "gold_pages": list(gold), "retrieved_pages": pages,
        "first_hit_rank": next((rank for rank, hit in enumerate(hits, 1) if hit is not None), None),
        "recall": recall,
        "baseline_model_calls": baseline_calls, "model_calls": model_calls,
    }
    if review:
        result["top_fragments"] = [{"page": item["page_number"], "content": item["content"]} for item in sources[:3]]
    return result


def evaluate_case(client, root, case, document, destination, calls, monkeypatch, *, review=False):
    scope = case.get("page")
    gold = {int(page): text for page, text in case["gold"].items()}
    for page, text in gold.items():
        assert 1 <= page <= len(document) and text in document[page - 1], case["id"]
        assert scope is None or page == scope, case["id"]

    query = {"question": case["question"], "page": scope}
    args = (client, root, query, gold, destination, calls, monkeypatch, case["id"])
    with monkeypatch.context() as patch:
        patch.setattr(retrieval, "query_aliases", lambda question: [])
        literal = evaluate_variant(*args, review=review)
    return {
        "id": case["id"], "group": case["group"], "question": case["question"], "scope": scope,
        **evaluate_variant(*args, review=review), "without_expansion": literal,
    }


def summarize(results):
    answerable = [row for row in results if row["gold_pages"]]
    unanswerable = [row for row in results if not row["gold_pages"]]
    summary = {"cases": len(results)}
    if answerable:
        summary["recall"] = {k: mean(row["recall"][k] for row in answerable) for k in K_VALUES}
        summary["mrr"] = mean(1 / row["first_hit_rank"] if row["first_hit_rank"] else 0 for row in answerable)
        retrieved = [row for row in answerable if row["recall"][max(K_VALUES)] == 1]
        summary["answerable_with_all_gold"] = len(retrieved)
        summary["blocked_with_all_gold"] = sum(row["baseline_model_calls"] > row["model_calls"] for row in retrieved)
    if unanswerable:
        summary["false_retrieval_rate"] = mean(bool(row["retrieved_pages"]) for row in unanswerable)
        summary["baseline_false_model_call_rate"] = mean(row["baseline_model_calls"] > 0 for row in unanswerable)
        summary["false_model_call_rate"] = mean(row["model_calls"] > 0 for row in unanswerable)
    return summary


@pytest.mark.parametrize(("fixture_name", "minimum_complete"), [
    ("retrieval_cases.json", 14), ("evidence_holdout.json", 8), ("english_retrieval_holdout.json", 8),
])
def test_single_document_retrieval_benchmark(tmp_path, local_model, monkeypatch, fixture_name, minimum_complete):
    fixture = Path(__file__).with_name(fixture_name).read_bytes()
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
            results.append(evaluate_case(client, roots[document], case, documents[document], destination, calls, monkeypatch))

    groups = sorted({row["group"] for row in results})
    comparison = [{"group": row["group"], **row["without_expansion"]} for row in results]
    report = {
        "dataset": fixture_name,
        "dataset_sha256": sha256(fixture).hexdigest(),
        "answerable": summarize([row for row in results if row["gold_pages"]]),
        "unanswerable": summarize([row for row in results if not row["gold_pages"]]),
        "groups": {group: summarize([row for row in results if row["group"] == group]) for group in groups},
        "without_expansion": {
            "answerable": summarize([row for row in comparison if row["gold_pages"]]),
            "unanswerable": summarize([row for row in comparison if not row["gold_pages"]]),
            "groups": {group: summarize([row for row in comparison if row["group"] == group]) for group in groups},
        },
        "cases": results,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    assert report["answerable"]["answerable_with_all_gold"] >= minimum_complete
    assert report["answerable"]["blocked_with_all_gold"] == 0
    assert report["unanswerable"]["false_model_call_rate"] == 0
    for row in results:
        before = row["without_expansion"]
        if before["recall"] and before["recall"][8] == 1 and before["model_calls"]:
            assert row["recall"][8] == 1 and row["model_calls"], row["id"]
    if fixture_name == "english_retrieval_holdout.json":
        assert report["groups"]["paraphrase"]["recall"][3] > report["without_expansion"]["groups"]["paraphrase"]["recall"][3]
