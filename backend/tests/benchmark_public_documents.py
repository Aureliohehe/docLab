"""Opt-in evaluation with public PDFs supplied in a local directory."""

import json
import os
from hashlib import file_digest, sha256
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from benchmark_cross_page import without_coverage
from benchmark_evidence_ranking import ranking_summary, ranking_variants
from benchmark_retrieval import evaluate_case, summarize
from doclab.main import create_app
from test_assistant import api_root, index_file, local_model


def test_public_document_benchmark(tmp_path, local_model, monkeypatch):
    source_dir = os.environ.get("DOCLAB_BENCHMARK_PDF_DIR")
    if not source_dir:
        pytest.skip("Set DOCLAB_BENCHMARK_PDF_DIR to the directory containing the pinned public PDFs")
    fixture = Path(__file__).with_name("public_document_cases.json").read_bytes()
    dataset = json.loads(fixture)
    cases = dataset["cases"]
    assert cases and len({case["id"] for case in cases}) == len(cases)
    review = os.environ.get("DOCLAB_BENCHMARK_REVIEW") == "1"
    destination, calls = local_model

    with TestClient(create_app(tmp_path / "data")) as client:
        documents = {}
        for name, metadata in dataset["documents"].items():
            path = Path(source_dir) / (name + ".pdf")
            with path.open("rb") as pdf:
                assert file_digest(pdf, "sha256").hexdigest() == metadata["sha256"], name
                pdf.seek(0)
                pages = [" ".join((page.extract_text() or "").split()) for page in PdfReader(pdf).pages]
            root, _ = api_root(client, path)
            status = index_file(client, root)
            assert status["status"] == "succeeded", (name, status)
            documents[name] = (root, pages)

        results = []
        for case in cases:
            root, pages = documents[case["document"]]
            row = evaluate_case(client, root, case, pages, destination, calls, monkeypatch, review=review)
            comparisons = ranking_variants(client, root, case, destination, calls, monkeypatch, review=review)
            coverage_baseline = without_coverage(client, root, case, destination, calls, monkeypatch)
            results.append({"document": case["document"], **row, "ranking_comparison": comparisons,
                            "without_coverage": coverage_baseline})

    comparison = [row["without_expansion"] for row in results]
    ranked = ranking_summary(results)
    print(json.dumps({
        "dataset_sha256": sha256(fixture).hexdigest(),
        "without_expansion": summarize(comparison),
        "with_expansion": summarize(results),
        "ranking": {
            "details": ranked,
            **{name: ranking_summary([row["ranking_comparison"][name] for row in results])
               for name in ("baseline", "proximity")},
        },
        "without_coverage": ranking_summary([row["without_coverage"] for row in results]),
        "by_document": {name: {
            "without_expansion": summarize([row["without_expansion"] for row in results if row["document"] == name]),
            "with_expansion": summarize([row for row in results if row["document"] == name]),
        } for name in documents},
        "cases": results,
    }, ensure_ascii=False, indent=2))
    assert ranked["recall"][3] == 1
    assert ranked["single_page_first"] == {"hits": 16, "total": 16}
    assert ranked["cross_page_complete_at_3"] == {"hits": 4, "total": 4}
    assert ranked["blocked_with_all_gold"] == 0
    assert sum(not row["gold_pages"] and row["model_calls"] > 0 for row in results) <= 4
    recovered = {"epa-05", "fema-03"}
    for row in results:
        if row["id"] in recovered:
            assert row["model_calls"] == 1, row["id"]
            assert row["without_expansion"]["model_calls"] == 1, row["id"]
        if row["group"] == "partial" or row["id"] == "fema-07":
            assert row["model_calls"] == 0, row["id"]
            assert row["without_expansion"]["model_calls"] == 0, row["id"]
