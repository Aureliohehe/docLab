"""Compare local reranking methods on a fixed candidate window."""

import json
import re
import unicodedata
from itertools import pairwise
from pathlib import Path

from fastapi.testclient import TestClient
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.pdfmetrics import registerFont

from benchmark_retrieval import evaluate_variant, index_pdf, summarize
from doclab import assistant, retrieval
from doclab.evidence_ranking import RERANK_WINDOW
from doclab.main import create_app
from test_assistant import local_model


def proximity_rerank(question, chunks):
    terms = [term for term in retrieval.vector(question) if len(term) > 1]
    patterns = {term: re.compile(r"\b" + re.escape(term) + r"\b" if term.isascii() else re.escape(term))
                for term in terms}

    def closest_gap(chunk):
        text = unicodedata.normalize("NFKC", chunk.content).casefold()
        matches = sorted((match.start(), match.end(), term)
                         for term, pattern in patterns.items() for match in pattern.finditer(text))
        return min((right[0] - left[1] for left, right in pairwise(matches)
                    if left[2] != right[2] and right[0] >= left[1]), default=float("inf"))

    return sorted(chunks[:RERANK_WINDOW], key=closest_gap) + chunks[RERANK_WINDOW:]


def ranking_variants(client, root, case, destination, calls, monkeypatch, *, review=False):
    query = {"question": case["question"], "page": case.get("page")}
    gold = {int(page): text for page, text in case["gold"].items()}
    variants = {}
    for name, reranker in (("baseline", lambda question, chunks: chunks), ("proximity", proximity_rerank)):
        with monkeypatch.context() as patch:
            patch.setattr(assistant, "rerank_candidates", reranker)
            patch.setattr(assistant, "cover_question_parts", lambda question, chunks, ranked: ranked)
            variants[name] = evaluate_variant(client, root, query, gold, destination, calls, monkeypatch,
                                              case["id"], review=review)
    return variants


def ranking_summary(rows):
    summary = summarize(rows)
    single = [row for row in rows if len(row["gold_pages"]) == 1]
    cross = [row for row in rows if len(row["gold_pages"]) > 1]
    summary["single_page_first"] = {"hits": sum(row["first_hit_rank"] == 1 for row in single), "total": len(single)}
    summary["cross_page_complete_at_3"] = {"hits": sum(row["recall"][3] == 1 for row in cross), "total": len(cross)}
    return summary


def test_ranking_holdout(tmp_path, local_model, monkeypatch):
    monkeypatch.setattr(assistant, "cover_question_parts", lambda question, chunks, ranked: ranked)
    dataset = json.loads(Path(__file__).with_name("ranking_holdout.json").read_text(encoding="utf-8"))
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
            assert all(text in dataset["documents"][case["document"]][page - 1] for page, text in gold.items())
            variants = ranking_variants(client, root, case, destination, calls, monkeypatch)
            variants["details"] = evaluate_variant(client, root, query, gold, destination, calls, monkeypatch, case["id"])
            rows.append({"id": case["id"], **variants})

    summaries = {name: ranking_summary([row[name] for row in rows]) for name in ("baseline", "proximity", "details")}
    print(json.dumps({"metrics": summaries, "cases": rows}, ensure_ascii=False, indent=2))
    assert summaries["details"]["single_page_first"]["hits"] > summaries["baseline"]["single_page_first"]["hits"]
    assert summaries["details"]["cross_page_complete_at_3"] == summaries["baseline"]["cross_page_complete_at_3"]
