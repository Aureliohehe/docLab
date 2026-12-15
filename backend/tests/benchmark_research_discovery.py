"""Opt-in end-to-end measurement against live scholarly services."""

import argparse
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from doclab.main import create_app

KV_CACHE = {
    "pagedattention": "Efficient Memory Management for Large Language Model Serving with PagedAttention",
    "h2o": "H2O: Heavy-Hitter Oracle for Efficient Generative Inference of Large Language Models",
    "kivi": "KIVI: A Tuning-Free Asymmetric 2bit Quantization for KV Cache",
    "streamingllm": "Efficient Streaming Language Models with Attention Sinks",
    "snapkv": "SnapKV: LLM Knows What You Are Looking for Before Generation",
    "squeezedattention": "SqueezeAttention: 2D Management of KV-Cache in LLM Inference via Layer-wise Optimal Budget",
}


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
    with TemporaryDirectory(prefix="noema-live-") as temp, TestClient(create_app(Path(temp))) as client:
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
        hits = {key: next((i for i, paper in enumerate(run["papers"], 1)
                           if (title.casefold() in paper["work"]["title"].casefold()
                               or (key == "h2o" and "heavy-hitter oracle" in paper["work"]["title"].casefold()))), None)
                for key, title in KV_CACHE.items()} if args.field == "KV Cache Management" else {}
        result = {"field": args.field, "focus": args.focus, "depth": args.depth, "elapsed_seconds": elapsed,
                  "status": run["status"], "error": run["error"], "warnings": run["warnings"], "usage": run["usage"],
                  "normalized": run["normalized"], "relevant": run["relevant"], "guide_verified": bool(note and "推荐阅读路线" in note["body"]),
                  "verified_pdfs": len(verified), "holdout_rank": hits,
                  "papers": [{"title": p["work"]["title"], "url": p["work"]["url"],
                              "category": p["evaluation"]["category"], "priority": p["evaluation"]["priority"],
                              "reason": p["evaluation"]["reason"], "sources": p["work"]["records"],
                              "acquisition": p["acquisition"].get("status"), "acquisition_reason": p["acquisition"].get("reason")} for p in run["papers"]]}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if run["status"] == "succeeded" and result["guide_verified"] and result["papers"] else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--field", default="KV Cache Management")
    parser.add_argument("--focus", default="")
    parser.add_argument("--depth", choices=("quick", "standard", "deep"), default="standard")
    parser.add_argument("--metadata-only", action="store_true")
    raise SystemExit(measure(parser.parse_args()))
