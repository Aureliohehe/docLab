"""Opt-in end-to-end measurement against live scholarly services."""

import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest.mock import patch

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from doclab.main import create_app
from doclab.research import workflow
from doclab.research.assessment import assess
from doclab.research.providers import normalize

REFERENCE = Path(__file__).with_name("research_quality_cases.json")


def bibliographic_view(work):
    return {**{key: work[key] for key in ("title", "url", "doi", "arxiv")}, "sources": work["records"]}


def score(result, reference):
    annotations = reference["cases"].get(result["field"], [])
    ranks = {}
    reverse = {}
    for rank, paper in enumerate(result["papers"], 1):
        stable = [paper["url"], paper.get("doi", ""), paper.get("arxiv", "")]
        stable.extend(value for record in paper["sources"] for value in (record["id"], record["url"]))
        for expected in annotations:
            identifiers = [expected["id"], *expected.get("aliases", [])]
            if any(re.search(r"(?<![a-z0-9])" + re.escape(identifier.casefold()) + r"(?:v\d+)?$", value.casefold())
                   for identifier in identifiers for value in stable) or (
                normalize(paper["title"]) == normalize(expected["title"])
            ):
                ranks.setdefault(expected["id"], rank)
                reverse.setdefault(rank, expected)
                break
    core = [entry for entry in annotations if entry["tier"] in {"core", "foundational"}]
    frontier = [entry for entry in annotations if entry["tier"] == "frontier"]
    expected_routes = {route for entry in core for route in entry["categories"]}
    matched = [(result["papers"][ranks[entry["id"]] - 1], entry) for entry in annotations if entry["id"] in ranks]
    classified = [(paper, entry) for paper, entry in matched if entry["categories"]]
    routes = {paper["category"] for paper, entry in classified if paper["category"] in entry["categories"]}
    foundational = [entry for entry in core if entry["tier"] == "foundational"]
    top = [reverse.get(rank) for rank in range(1, min(5, len(result["papers"])) + 1)]
    precedence = [(earlier, later) for earlier in foundational for later in frontier
                  if earlier["id"] in ranks and later["id"] in ranks]
    edge_cases = reference.get("edges", {}).get(result["field"], [])
    verified_edges = 0
    for edge in edge_cases:
        endpoints = [ranks.get(edge[key]) for key in ("citing", "cited")]
        if not all(endpoints):
            continue
        citing, cited = (result["papers"][rank - 1]["url"] for rank in endpoints)
        verified_edges += any(item["citing"] == citing and item["cited"] == cited
                              for item in result.get("audit", {}).get("provider_backed_edges", []))
    return {
        "reference_version": reference["version"], "reference_ranks": {entry["id"]: ranks.get(entry["id"]) for entry in annotations},
        "core_recall": [sum(entry["id"] in ranks for entry in core), len(core)],
        "top5_judged": {"relevant": sum(bool(entry and entry["tier"] not in {"off_topic", "adjacent"}) for entry in top),
                        "off_topic": sum(bool(entry and entry["tier"] == "off_topic") for entry in top),
                        "adjacent": sum(bool(entry and entry["tier"] == "adjacent") for entry in top),
                        "unjudged": top.count(None)},
        "reference_routes": [len(routes & expected_routes), len(expected_routes)],
        "frontier_recall": [sum(entry["id"] in ranks for entry in frontier), len(frontier)],
        "foundational_label_recall": [sum(
            entry["id"] in ranks and result["papers"][ranks[entry["id"]] - 1].get("kind") == "奠基性论文"
            for entry in foundational), len(foundational)],
        "classification_on_matched": [sum(paper["category"] in entry["categories"] for paper, entry in classified), len(classified)],
        "foundations_before_frontier": [sum(ranks[a["id"]] < ranks[b["id"]] for a, b in precedence), len(precedence)],
        "externally_verified_edges_recalled": [verified_edges, len(edge_cases)] if "audit" in result else None,
        "acquisition": dict(Counter(paper.get("acquisition") or "none" for paper in result["papers"])),
    }


def audit_run(run):
    works = [paper["work"] for paper in run["papers"]]
    with_oa = assess(works, run["scope"], run["plan"])
    without_oa = assess([{**work, "pdfs": [], "access": ""} for work in works], run["scope"], run["plan"])
    edges = []
    for citing in works:
        for cited in works:
            keys = {cited["doi"], cited["openalex"]} - {""}
            if citing is not cited and keys.intersection(citing["references"]):
                edges.append({"citing": citing["url"], "cited": cited["url"],
                              "matched_identifiers": sorted(keys.intersection(citing["references"]))})
    reasons = []
    citation_claim = re.compile(r"([A-Za-z]+) 记录 (\d+) 次引用")
    for paper in run["papers"]:
        for provider, count in citation_claim.findall(paper["evaluation"]["reason"]):
            reasons.append(paper["work"]["citation_counts"].get(provider) == int(count))
    return {"rank_and_score_independent_of_oa_on_selected": bool(with_oa) and [
        (work["identity"], evaluation) for work, evaluation in with_oa
    ] == [(work["identity"], evaluation) for work, evaluation in without_oa],
        "provider_backed_edges": edges, "citation_count_claims_consistent": [sum(reasons), len(reasons)]}


def poll(client, run_id):
    start = monotonic()
    previous = None
    while monotonic() - start < 245:
        run = client.get(f"/api/research/{run_id}").json()["data"]
        progress = (run["status"], run["completed"])
        if progress != previous:
            print(f"status={progress[0]} completed={progress[1]}", file=sys.stderr, flush=True)
            previous = progress
        if run["status"] not in {"queued", "running"}:
            return run, round(monotonic() - start, 1)
        sleep(.7)
    raise RuntimeError("The live discovery exceeded the benchmark wait deadline")


def measure(args):
    capture = {}

    def record_candidates(works, scope, plan, evaluation_year=None):
        capture.update(works=works, scope=scope, plan=plan, evaluation_year=evaluation_year)
        return assess(works, scope, plan, evaluation_year)

    with (TemporaryDirectory(prefix="noema-live-") as temp, TestClient(create_app(Path(temp))) as client,
          patch.object(workflow, "assess", record_candidates)):
        client.post("/api/workspace").raise_for_status()
        response = client.post("/api/research", json={
            "field": args.field, "focus": args.focus, "depth": args.depth, "paper_limit": 20, "download_limit": 5,
            "download_policy": "metadata" if args.metadata_only else "open_access", "consent": True,
        })
        response.raise_for_status()
        run, elapsed = poll(client, response.json()["data"]["id"])
        note = client.get(f'/api/notes/{run["note_id"]}').json().get("data") if run["note_id"] else None
        verified = []
        for paper in run["papers"]:
            if paper["document_id"]:
                check = client.get(f'/api/documents/{paper["document_id"]}/file', headers={"Range": "bytes=0-4"})
                if check.status_code == 206 and check.content == b"%PDF-":
                    verified.append(paper["document_id"])
        result = {"field": args.field, "focus": args.focus, "depth": args.depth, "elapsed_seconds": elapsed,
                  "run_at_utc": datetime.now(timezone.utc).isoformat(), "rule": run["rule"], "plan": run["plan"],
                  "budget": run["budgets"], "configured_sources": ["OpenAlex", "Crossref", "arXiv"],
                  "status": run["status"], "error": run["error"], "warnings": run["warnings"], "usage": run["usage"],
                  "normalized": run["normalized"], "relevant": run["relevant"], "guide_verified": bool(note and "推荐阅读路线" in note["body"]),
                  "verified_pdfs": len(verified), "audit": audit_run(run),
                  "papers": [{"title": p["work"]["title"], "url": p["work"]["url"],
                              "category": p["evaluation"]["category"], "priority": p["evaluation"]["priority"],
                              "doi": p["work"]["doi"], "arxiv": p["work"]["arxiv"], "kind": p["evaluation"]["kind"],
                              "reason": p["evaluation"]["reason"], "sources": p["work"]["records"],
                              "acquisition": p["acquisition"].get("status"), "acquisition_reason": p["acquisition"].get("reason")} for p in run["papers"]]}
        result["quality"] = score(result, json.loads(args.reference.read_text()))
        if args.capture_candidates and capture:
            args.capture_candidates.write_text(json.dumps(capture, ensure_ascii=False, indent=2) + "\n")
        if capture:
            candidate_view = {"field": args.field, "papers": [
                dict(bibliographic_view(work), category="") for work in capture["works"]]}
            result["candidate_core_recall"] = score(candidate_view, json.loads(args.reference.read_text()))["core_recall"]
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if run["status"] == "succeeded" and result["guide_verified"] and result["papers"] else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--field", default="KV Cache Management")
    parser.add_argument("--focus", default="")
    parser.add_argument("--depth", choices=("quick", "standard", "deep"), default="standard")
    parser.add_argument("--metadata-only", action="store_true")
    parser.add_argument("--reference", type=Path, default=REFERENCE, help="Replaceable, independently judged reference collection")
    parser.add_argument("--snapshot", type=Path, help="Re-score a recorded JSON result without external requests")
    parser.add_argument("--capture-candidates", type=Path, help="Save normalized candidates before the ranking rules")
    parser.add_argument("--replay-candidates", type=Path, help="Apply current ranking rules to a frozen candidate set")
    args = parser.parse_args()
    if args.replay_candidates:
        capture = json.loads(args.replay_candidates.read_text())
        ranked = assess(capture["works"], capture["scope"], capture["plan"], capture["evaluation_year"])
        result = {"field": capture["scope"]["field"], "rule": workflow.RULE_VERSION,
                  "candidate_count": len(capture["works"]), "plan": capture["plan"],
                  "papers": [{**bibliographic_view(work), **evaluation} for work, evaluation in ranked]}
        result["quality"] = score(result, json.loads(args.reference.read_text()))
        candidate_view = {"field": result["field"], "papers": [
            dict(bibliographic_view(work), category="") for work in capture["works"]]}
        result["candidate_core_recall"] = score(candidate_view, json.loads(args.reference.read_text()))["core_recall"]
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.snapshot:
        result = json.loads(args.snapshot.read_text())
        result["quality"] = score(result, json.loads(args.reference.read_text()))
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        raise SystemExit(measure(args))
