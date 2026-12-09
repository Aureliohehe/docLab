"""Compare subquestion coverage against the existing evidence ranking."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.pdfmetrics import registerFont

from benchmark_evidence_ranking import ranking_summary
from benchmark_retrieval import evaluate_variant, index_pdf
from doclab import assistant
from doclab.main import create_app
from test_assistant import local_model


def without_coverage(client, root, case, destination, calls, monkeypatch):
    query = {"question": case["question"], "page": case.get("page")}
    gold = {int(page): text for page, text in case["gold"].items()}
    with monkeypatch.context() as patch:
        patch.setattr(assistant, "cover_question_parts", lambda question, chunks, ranked: ranked)
        return evaluate_variant(client, root, query, gold, destination, calls, monkeypatch, case["id"])


@pytest.mark.parametrize("fixture_name", ["ranking_holdout.json", "cross_page_holdout.json"])
def test_cross_page_coverage(tmp_path, local_model, monkeypatch, fixture_name):
    dataset = json.loads(Path(__file__).with_name(fixture_name).read_text(encoding="utf-8"))
    registerFont(UnicodeCIDFont("STSong-Light"))
    fonts = {"en": "Helvetica", "zh": "STSong-Light"}
    destination, calls = local_model
    rows = []
    with TestClient(create_app(tmp_path / "data")) as client:
        roots = {lang: index_pdf(client, tmp_path / f"{lang}.pdf", pages, fonts[lang])
                 for lang, pages in dataset["documents"].items()}
        for case in dataset["cases"]:
            root = roots[case["document"]]
            query = {"question": case["question"], "page": case.get("page")}
            gold = {int(page): text for page, text in case["gold"].items()}
            before = without_coverage(client, root, case, destination, calls, monkeypatch)
            after = evaluate_variant(client, root, query, gold, destination, calls, monkeypatch, case["id"])
            rows.append({"id": case["id"], "baseline": before, "coverage": after})

    summary = {variant: ranking_summary([row[variant] for row in rows]) for variant in ("baseline", "coverage")}
    print(json.dumps({"dataset": fixture_name, "metrics": summary, "cases": rows}, ensure_ascii=False, indent=2))
    assert summary["coverage"]["cross_page_complete_at_3"]["hits"] > summary["baseline"]["cross_page_complete_at_3"]["hits"]
    assert summary["coverage"]["single_page_first"] == summary["baseline"]["single_page_first"]
    assert all(row["coverage"]["model_calls"] == 0 for row in rows if not row["coverage"]["gold_pages"])
