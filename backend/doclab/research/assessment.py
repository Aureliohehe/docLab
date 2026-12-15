"""Deterministic planning, identity reconciliation, and collection ranking."""

import math
import re
from collections import Counter
from datetime import datetime, timezone

from .providers import normalize

RULE_VERSION = "noema-discovery-4"
STOP = set("a an and are as at by for from how in into is of on or the to using what with research overview survey".split())
KINDS = ("奠基性论文", "领域核心论文", "重要技术路线论文", "综述论文", "前沿论文", "扩展阅读论文")
PRIORITIES = ("优先阅读", "随后阅读", "按需阅读")
# A small collection of transparent terminology expansions, independent of paper identities.
VOCABULARY = (
    (("kv cache", "key value cache", "键值缓存", "kv 缓存"), "KV cache",
     ("KV cache quantization", "KV cache eviction", "key value cache compression", "KV cache memory management")),
    (("llm inference", "llm serving", "大模型推理", "大语言模型推理"), "large language model inference",
     ("LLM serving scheduling", "continuous batching", "prefill decode disaggregation")),
    (("retrieval augmented generation", "rag", "检索增强生成"), "retrieval augmented generation",
     ("retrieval augmented language model", "dense retrieval generation", "retrieval augmented generation evaluation")),
    (("gpu architecture", "gpu computer architecture", "图形处理器架构", "gpu 架构"), "GPU architecture",
     ("GPU memory hierarchy", "GPU warp scheduling", "GPU cache architecture")),
    (("operating system scheduling", "os scheduling", "操作系统调度"), "operating system scheduling",
     ("CPU scheduling operating systems", "multicore scheduler", "real time scheduling operating system")),
)


def vocabulary(field):
    value = " " + normalize(field) + " "
    return next(((core, directions) for aliases, core, directions in VOCABULARY
                 if any(f" {alias} " in value for alias in aliases)), ("", ()))


def terms(value):
    words = set()
    for token in normalize(value).split():
        if token in STOP:
            continue
        if re.fullmatch(r"[\u3400-\u9fff]+", token) and len(token) > 2:
            words.update(token[i:i + 2] for i in range(len(token) - 1))
        else:
            words.add(token.removesuffix("s") if len(token) > 4 else token)
    return words


def query_plan(scope):
    field = scope["field"]
    pieces = [x.strip() for x in re.split(r"[,;、；，/]|\band\b|\bversus\b", field, flags=re.I) if x.strip()]
    focus = [x.strip() for x in re.split(r"[,;、；，]", scope.get("focus", "")) if x.strip()]
    words = [word for word in normalize(field).split() if word not in STOP]
    core, directions = vocabulary(field)
    variants = [field, *[field + " " + entry for entry in focus[:2]]]
    if core:
        variants.extend([core, *directions])
    if len(pieces) > 1:
        variants.extend(pieces[:2])
    if len(words) >= 3 and all(word.isascii() for word in words):
        variants.append(" ".join(words[:2]))
        variants.append(" ".join(words[-2:]))
    variants.append(field + " survey")
    queries = []
    seen = set()
    for variant in variants:
        key = normalize(variant)
        if key and key not in seen:
            seen.add(key)
            queries.append(variant[:200])
    queries = scope.get("queries") or queries[:6]
    authorized = {normalize(query): query for query in queries}
    representative = authorized.get(normalize(core), queries[0])
    history = [authorized[normalize(value)] for value in [*directions[1:2], *directions[-1:]]
               if normalize(value) in authorized]
    history = list(dict.fromkeys([representative, *history, *queries[1:2]]))
    return {"concepts": list(dict.fromkeys([*pieces, *focus, *directions]))[:8], "queries": queries,
            "representative": representative, "historical": history[:4]}


def identity(work):
    preprint = work["kind"] in {"preprint", "posted-content"} or work["doi"].startswith("10.48550/arxiv.")
    if preprint and work["arxiv"]:
        return "arxiv:" + re.sub(r"v\d+$", "", work["arxiv"])
    if work["doi"]:
        return "doi:" + work["doi"]
    if work["openalex"]:
        return "openalex:" + work["openalex"]
    return f'{work["source"]}:{work["source_id"]}'


def reading_identity(work):
    author = next(iter(work["authors"]), "")
    surname = normalize(author).split()[-1:] if author else []
    return (normalize(work["title"]), tuple(surname)) if surname else (work["identity"], ())


def merge(records):
    groups = {}
    for record in records:
        key = identity(record)
        groups.setdefault(key, []).append(record)
    # Title-only matches need matching first author, year, and compatible publication type.
    # Preserve separate strongly identified records even when the titles match.
    def fingerprint(work):
        year = work["date"][:4]
        author = normalize(next(iter(work["authors"]), ""))
        title = normalize(work["title"])
        if year.isdecimal() and author and len(title.split()) >= 4:
            return title, author, year, work["kind"] in {"preprint", "posted-content"}
        return None

    matches = {}
    for key, entries in groups.items():
        signature = fingerprint(entries[0])
        if signature is not None:
            matches.setdefault(signature, []).append(key)
    for keys in matches.values():
        strong = [key for key in keys if key.startswith(("doi:", "arxiv:"))]
        weak = [key for key in keys if key.startswith("openalex:")]
        if len(strong) == len(weak) == 1:
            groups[strong[0]].extend(groups.pop(weak[0]))

    result = []
    for key, entries in groups.items():
        entries.sort(key=lambda w: (bool(w["abstract"]), bool(w["venue"]), w["updated"], w["source_id"]), reverse=True)
        work = dict(entries[0], identity=key)
        work["records"] = [dict(source=r["source"], id=r["source_id"], url=r["url"], updated=r["updated"],
                                version=r["kind"], arxiv=r["arxiv"]) for r in entries]
        work["discoveries"] = sorted({item for r in entries for item in r["discoveries"]})
        work["discovery_ranks"] = {query: min(r["discovery_ranks"][query] for r in entries
                                              if query in r.get("discovery_ranks", {}))
                                    for query in work["discoveries"] if any(query in r.get("discovery_ranks", {}) for r in entries)}
        work["citation_counts"] = {r["source"]: r["citations"] for r in entries if r["citations"] is not None}
        work["references"] = sorted({ref for r in entries for ref in r["references"]})
        work["related"] = sorted({ref for r in entries for ref in r["related"]})
        work["topics"] = list(dict.fromkeys(t for r in entries for t in r["topics"] if t))[:12]
        work["pdfs"] = list({p["url"]: p for r in reversed(entries) for p in r["pdfs"]}.values())[:10]
        for attr in ("openalex", "doi", "arxiv", "access"):
            work[attr] = next((r[attr] for r in entries if r[attr]), "")
        result.append(work)
    return result


def relevance(work, scope, plan):
    title = terms(work["title"])
    body = terms(work["abstract"] + " " + " ".join(work["topics"]))
    synonym, _ = vocabulary(scope["field"])
    if synonym == "KV cache":
        # Count the canonical abbreviation and expanded spelling as the same concept.
        for values in (title, body):
            if {"key", "value"} <= values:
                values.add("kv")
    core = terms(synonym or scope["field"])
    requested = terms(scope["field"])
    goals = terms(scope["focus"] + " " + scope["goal"])
    query_terms = [terms(query) for query in plan["queries"]]
    exact = max((len(title & q) / len(q) for q in query_terms if q), default=0)
    title_match = len(core & title) / max(1, len(core))
    body_match = len(core & body) / max(1, len(core))
    evidence = sorted((core | requested) & (title | body))
    # A provider can retrieve translated matches for a query with no Latin terms.
    translated = not evidence and any(ord(ch) > 127 for ch in scope["field"]) and len(work["discoveries"]) >= 2
    score = .38 * title_match + .42 * body_match + .20 * exact
    if not (core & (title | body)):
        score = 0
    elif len(core) > 1 and len(core & (title | body)) < min(2, len(core)):
        score *= .45
    if translated:
        score = max(score, .22)
    return {"relevance": round(score, 4), "goal": round(len(goals & (title | body)) / max(1, len(goals)), 4),
            "matched": evidence, "query_coverage": round(exact, 4), "translated_signal": translated}


def is_review(work):
    return work["kind"] == "review" or bool(re.search(r"\b(survey|systematic review|literature review|scoping review|tutorial)\b|综述",
                                                      work["title"], re.I))


def year_of(work):
    value = work["date"][:4]
    return int(value) if re.fullmatch(r"[0-9]{4}", value) else 0


def assess(works, scope, plan, evaluation_year=None):
    year = evaluation_year or datetime.now(timezone.utc).year
    first, last = scope["year_from"], scope["year_to"]
    eligible = []
    for work in works:
        date = year_of(work)
        if (first or last) and not (first or 1) <= date <= (last or 9999):
            continue
        signal = relevance(work, scope, plan)
        if signal["relevance"] >= .18:
            eligible.append((work, signal))
    found = {}
    for work, _ in sorted(eligible, key=lambda item: item[0]["identity"].startswith("doi:"), reverse=True):
        for key in (work["openalex"], work["doi"]):
            if key:
                found.setdefault(key, work["identity"])
    graph = Counter(target for w, _ in eligible
                    for target in {found[ref] for ref in w["references"] if ref in found}
                    if target != w["identity"])
    topic_frequency = Counter(topic for w, _ in eligible for topic in set(w["topics"]) if " " in topic)
    topic_candidates = [topic for topic, count in topic_frequency.most_common(14) if count >= 2]
    if vocabulary(scope["field"])[0] == "KV cache":
        methods = {
            "缓存量化": {"quantization", "quantized", "quantize", "2bit", "4bit"},
            "缓存压缩": {"compression", "compress", "compression-based"},
            "缓存淘汰与稀疏注意力": {"eviction", "evict", "sparsity", "sparse", "pruning", "sink"},
            "缓存分配与复用": {"paging", "pagedattention", "allocation", "sharing", "reuse", "fragmentation"},
            "缓存分层与卸载": {"offload", "offloading", "tiered", "hierarchy", "prefetching"},
        }
    else:
        methods = {}
    focus = [entry.strip() for entry in re.split(r"[,;、；，]", scope["focus"]) if entry.strip()]
    routes_for_scope = vocabulary(scope["field"])[1]
    result = []
    for work, metrics in eligible:
        text = terms(work["title"] + " " + work["abstract"])
        matches = [part for part in focus if terms(part) and terms(part) <= text]
        headline = terms(work["title"])
        routes = [(label, 3 * len(headline & signals) + len(text & signals)) for label, signals in methods.items()]
        topics = matches + [label for label, weight in sorted(routes, key=lambda item: -item[1]) if weight]
        topics += [topic for topic in work["topics"] if topic in topic_candidates]
        if not methods:
            topics += [part for part in routes_for_scope if terms(part) and terms(part) <= text]
        category = next(iter(topics), "研究范围内其他方向")
        date = year_of(work)
        age = max(1, year - date + 1) if date else 8
        counts = work["citation_counts"]
        source = next((name for name in ("OpenAlex", "Crossref") if name in counts), min(counts, default=""))
        citation_count = counts.get(source, 0)
        impact = min(1, math.log1p(citation_count / age) / 5)
        inbound = graph[work["identity"]]
        network = min(1, math.log1p(inbound) / 2)
        recency = max(0, 1 - (age - 1) / 8) if date else 0
        review = is_review(work)
        ranks = work.get("discovery_ranks", {})
        retrieval = max((1 / math.sqrt(rank) for rank in ranks.values()), default=0)
        historical_rank = min((rank for query, rank in ranks.items() if " · historical/" in query), default=0)
        historical = bool(historical_rank and date and age >= 3 and metrics["relevance"] >= .38)
        representative = min(1, .32 * bool(topics) + .28 * metrics["query_coverage"] + .22 * retrieval
                             + .18 * (len(work["discoveries"]) > 1))
        score = (.50 * metrics["relevance"] + .11 * metrics["goal"] + .16 * impact + .10 * network
                 + .08 * representative + .02 * recency + .03 * bool(review))
        kind = "扩展阅读论文"
        if review:
            kind = "综述论文"
        elif metrics["relevance"] >= .5 and age >= 3 and (inbound >= 2 or representative >= .65) and impact >= .7:
            kind = "奠基性论文"
        elif metrics["relevance"] >= .48 and (inbound or impact >= .35 or representative >= .65 or historical_rank in range(1, 6)):
            kind = "领域核心论文"
        elif metrics["relevance"] >= .38 and age <= 2 and date:
            kind = "前沿论文"
        elif metrics["relevance"] >= .35 and topics:
            kind = "重要技术路线论文"
        evidence = "主题词命中 " + "、".join(metrics["matched"]) if metrics["matched"] else "检索式或数据源主题匹配"
        if inbound:
            evidence += f"。候选集中有 {inbound} 篇论文引用该记录"
        if source:
            evidence += f"。{source} 记录 {citation_count} 次引用"
        if historical:
            evidence += f"。早期文献检索的最佳结果位置为第 {historical_rank} 条"
        if topics:
            evidence += f"。归入 {category}"
        result.append((work, dict(metrics, rule=RULE_VERSION, evaluation_year=year, category=category,
                                  tags=list(dict.fromkeys([kind, *topics[:3]])), kind=kind,
                                  score=round(score, 4), impact=round(impact, 4), inbound=inbound,
                                  recency=round(recency, 4), representative=round(representative, 4),
                                  historical=historical, historical_rank=historical_rank, reason=evidence)))
    selected = []
    coverage = Counter()
    selected_titles = set()
    historical_count = 0
    historical_goal = min(7, max(1, scope["paper_limit"] // 3))
    while result and len(selected) < scope["paper_limit"]:
        unique = [item for item in result if reading_identity(item[0]) not in selected_titles]
        historical_pool = [item for item in unique if item[1]["historical"]]
        needs_history = historical_count < historical_goal and (
            len(selected) % 3 == 1 or scope["paper_limit"] - len(selected) <= historical_goal - historical_count)
        pool = historical_pool if needs_history and historical_pool else unique
        if not pool:
            break

        def order(item):
            work, metrics = item
            bonus = .065 / (1 + coverage[metrics["category"]])
            if metrics["kind"] == "综述论文" and not any(a["kind"] == "综述论文" for _, a in selected):
                bonus += .035
            if needs_history and metrics["historical_rank"]:
                bonus += .22 / math.sqrt(metrics["historical_rank"])
            if work["pdfs"]:
                bonus += .012
            return -(metrics["score"] + bonus), work["identity"]

        work, metrics = min(pool, key=order)
        metrics["coverage_bonus"] = round(.065 / (1 + coverage[metrics["category"]]), 4)
        coverage[metrics["category"]] += 1
        historical_count += int(metrics["historical"])
        metrics["priority"] = ("优先阅读" if metrics["kind"] in {"综述论文", "领域核心论文", "奠基性论文"}
                               and metrics["relevance"] >= .43 else "随后阅读"
                               if metrics["relevance"] >= .32 else "按需阅读")
        metrics["alternate_records"] = [record for other, _ in result
                                        if other["identity"] != work["identity"] and
                                        reading_identity(other) == reading_identity(work)
                                        for record in other["records"]][:8]
        selected_titles.add(reading_identity(work))
        selected.append((work, metrics))
        result.remove((work, metrics))
    ordered = sorted(selected, key=lambda item: PRIORITIES.index(item[1]["priority"]))
    priority_limit = max(1, (scope["paper_limit"] + 2) // 3)
    for index, (_, metrics) in enumerate(ordered):
        if index >= priority_limit and metrics["priority"] == "优先阅读":
            metrics["priority"] = "随后阅读"
    return ordered
