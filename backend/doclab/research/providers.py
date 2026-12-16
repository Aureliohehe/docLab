"""Bounded adapters for public scholarly metadata APIs."""

import asyncio
import html
import json
import os
import re
import time
import unicodedata
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import quote, urlsplit
from xml.etree import ElementTree

import httpx

MAX_RESPONSE = 4 * 1024 * 1024
DOI = re.compile(r"10\.\d{4,9}/[^\s<>]{1,220}", re.I)
ARXIV = re.compile(r"(?:\d{4}\.\d{4,5}|[a-z.-]+/\d{7})(?:v\d+)?", re.I)
OPENALEX = re.compile(r"W\d{1,20}")


class ProviderError(Exception):
    pass


class BudgetExhausted(Exception):
    pass


def plain(value, limit=300):
    if not isinstance(value, str):
        return ""
    value = re.sub(r"<[^>]{1,120}>", " ", value[:limit * 3])
    return " ".join(html.unescape(value).split())[:limit]


def doi_id(value):
    raw = plain(value).lower().removeprefix("https://doi.org/")
    return raw if DOI.fullmatch(raw) else ""


def arxiv_id(value):
    raw = plain(value).lower().removeprefix("arxiv:")
    return raw if ARXIV.fullmatch(raw) else ""


def alex_id(value):
    raw = plain(value).removeprefix("https://openalex.org/")
    return raw if OPENALEX.fullmatch(raw) else ""


def normalize(value):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", value).casefold()))


def https_url(value):
    if not isinstance(value, str) or len(value) > 1500 or re.search(r"[\s\\<>\x00-\x1f\x7f]", value):
        return ""
    try:
        url = urlsplit(value)
        if url.scheme == "https" and url.hostname and not url.username and not url.password and url.port in (None, 443):
            return value
    except ValueError:
        pass
    return ""


@dataclass
class Work:
    source: str
    source_id: str
    title: str
    url: str
    doi: str = ""
    arxiv: str = ""
    openalex: str = ""
    authors: list[str] = field(default_factory=list)
    abstract: str = ""
    date: str = ""
    venue: str = ""
    kind: str = ""
    citations: int | None = None
    topics: list[str] = field(default_factory=list)
    references: list[str] = field(default_factory=list)
    related: list[str] = field(default_factory=list)
    access: str = ""
    pdfs: list[dict] = field(default_factory=list)
    updated: str = ""


@dataclass
class Page:
    works: list[Work]
    next_page: int | None = None


def number(value):
    return value if type(value) is int and 0 <= value <= 10**9 else None


class ScholarlyProvider:
    name: str
    base: str
    interval = 1.05
    supports_graph = False
    supports_recent = False
    supports_history = False
    supports_enrichment = False

    def __init__(self):
        self.cache = OrderedDict()
        self.next_request = 0.0
        self.cooldowns = {}
        self.headers = {}
        self.params = {}

    def get(self, path, params, guard, charge, *, xml=False):
        key = path, tuple(sorted(params.items()))
        cached = self.cache.get(key)
        if cached and cached[0] > time.monotonic():
            self.cache.move_to_end(key)
            return cached[1]
        bucket = "singleton" if self.supports_enrichment and re.fullmatch(r"/works/[^/]+", path) else "search"
        if self.cooldowns.get(bucket, 0) > time.monotonic():
            raise ProviderError("请求受限（429）")
        for attempt in range(2):
            seconds = guard()
            delay = max(0, self.next_request - time.monotonic())
            if delay >= seconds:
                raise BudgetExhausted
            if delay:
                time.sleep(delay)
            seconds = guard()
            charge()
            self.next_request = time.monotonic() + self.interval
            try:
                headers = {"User-Agent": "NoemaResearch/0.1 (personal scholarly discovery)",
                           "Accept-Encoding": "identity", **self.headers}
                status, retry_after, raw = asyncio.run(self.request(path, params, headers, guard, min(seconds, 8)))
                if status == 429:
                    self.cooldowns[bucket] = time.monotonic() + (max(self.interval, int(retry_after))
                                                                if retry_after.isdecimal() else 60)
                    raise ProviderError("请求受限（429）")
                if status >= 500 and attempt == 0:
                    continue
                if status != 200:
                    raise ProviderError(f"服务返回 HTTP {status}")
                if xml and re.search(rb"<!\s*(?:DOCTYPE|ENTITY)", raw, re.I):
                    raise ProviderError("不支持带实体声明的响应")
                value = ElementTree.fromstring(raw.decode("utf-8")) if xml else json.loads(raw)
                self.cache[key] = (time.monotonic() + 900, value)
                self.cache.move_to_end(key)
                if len(self.cache) > 32:
                    self.cache.popitem(last=False)
                return value
            except (TimeoutError, httpx.TimeoutException, httpx.NetworkError):
                if attempt:
                    raise ProviderError("无法连接数据源或请求超时") from None
            except (httpx.HTTPError, ValueError, ElementTree.ParseError, RecursionError):
                raise ProviderError("无法读取数据源响应") from None
        raise ProviderError("数据源暂不可用")

    async def request(self, path, params, headers, guard, seconds):
        async with asyncio.timeout(seconds):
            async with httpx.AsyncClient(timeout=min(seconds, 6), follow_redirects=False, trust_env=False,
                                         headers=headers) as client:
                async with client.stream("GET", self.base + path, params={**self.params, **params}) as response:
                    raw = bytearray()
                    if response.status_code == 200:
                        if response.headers.get("content-encoding", "identity").lower() != "identity":
                            raise ProviderError("响应编码不受支持")
                        async for block in response.aiter_raw():
                            guard()
                            raw.extend(block)
                            if len(raw) > MAX_RESPONSE:
                                raise ProviderError("响应超过大小限制")
                    return response.status_code, response.headers.get("retry-after", ""), raw

    def search(self, query, size, years, guard, charge, *, page=1, mode="relevance") -> Page:
        raise NotImplementedError

    def detail(self, source_id, guard, charge) -> Work | None:
        raise NotImplementedError

    def expand(self, work, size, guard, charge, *, mode) -> list[Work]:
        return []

    def enrich(self, work, guard, charge) -> Work | None:
        return None


def mapped(values, mapper):
    works = []
    for value in values:
        try:
            work = mapper(value)
            if work and work.title and work.url:
                works.append(work)
        except (TypeError, ValueError, AttributeError, KeyError, IndexError):
            continue
    return works


def abstract_text(index):
    words = {}
    if isinstance(index, dict):
        for word, positions in list(index.items())[:1500]:
            if isinstance(positions, list):
                for pos in positions[:1500]:
                    if type(pos) is int and 0 <= pos < 1500:
                        words[pos] = word[:80]
    return plain(" ".join(words[pos] for pos in sorted(words)), 4000)


class OpenAlex(ScholarlyProvider):
    name = "OpenAlex"
    base = "https://api.openalex.org"
    supports_graph = True
    supports_recent = True
    supports_history = True
    supports_enrichment = True

    def __init__(self):
        super().__init__()
        if key := os.environ.get("DOCLAB_OPENALEX_API_KEY", "").strip():
            self.headers["Authorization"] = "Bearer " + key

    @staticmethod
    def map(item):
        key = alex_id(item.get("id"))
        if not key or item.get("is_retracted"):
            return None
        doi = doi_id(item.get("doi"))
        primary = item.get("primary_location") or {}
        locations = [item.get("best_oa_location"), *(item.get("locations") or [])[:20]]
        pdfs = []
        arxiv = arxiv_id(doi.removeprefix("10.48550/arxiv.")) if doi.startswith("10.48550/arxiv.") else ""
        for location in locations:
            if not isinstance(location, dict) or not location.get("is_oa"):
                continue
            url = https_url(location.get("pdf_url"))
            landing = https_url(location.get("landing_page_url"))
            if landing and urlsplit(landing).hostname == "arxiv.org" and urlsplit(landing).path.startswith("/abs/"):
                arxiv = arxiv_id(urlsplit(landing).path.removeprefix("/abs/")) or arxiv
            if url and all(entry["url"] != url for entry in pdfs):
                pdfs.append({"url": url, "version": plain(location.get("version")),
                             "license": plain(location.get("license")), "source": "OpenAlex"})
        return Work("OpenAlex", key, plain(item.get("display_name"), 500),
                    ("https://doi.org/" + quote(doi, safe="/:;")) if doi else "https://openalex.org/" + key,
                    doi=doi, arxiv=arxiv, openalex=key,
                    authors=[plain((entry.get("author") or {}).get("display_name"), 100)
                             for entry in (item.get("authorships") or [])[:30]],
                    abstract=abstract_text(item.get("abstract_inverted_index")),
                    date=plain(item.get("publication_date"), 10),
                    venue=plain((primary.get("source") or {}).get("display_name")),
                    kind=plain(item.get("type")), citations=number(item.get("cited_by_count")),
                    topics=[plain(x.get("display_name"), 80) for x in (item.get("topics") or [])[:8]],
                    references=[ref for raw in (item.get("referenced_works") or [])[:120] if (ref := alex_id(raw))],
                    related=[ref for raw in (item.get("related_works") or [])[:15] if (ref := alex_id(raw))],
                    access=plain((item.get("open_access") or {}).get("oa_status")),
                    pdfs=pdfs[:8], updated=plain(item.get("updated_date"), 32))

    def search(self, query, size, years, guard, charge, *, page=1, mode="relevance"):
        first, last = years
        if mode == "historical" and not last:
            last = max(first or 0, datetime.now(timezone.utc).year - 2)
        filters = ["is_retracted:false"]
        if first:
            filters.append(f"from_publication_date:{first}-01-01")
        if last:
            filters.append(f"to_publication_date:{last}-12-31")
        params = {"search": query, "per_page": size, "page": page, "filter": ",".join(filters)}
        if mode == "recent":
            params["sort"] = "publication_date:desc,relevance_score:desc"
        elif mode == "representative":
            params["sort"] = "cited_by_count:desc,relevance_score:desc"
        value = self.get("/works", params, guard, charge)
        items = value.get("results", [])
        return Page(mapped(items, self.map), page + 1 if len(items) == size else None)

    def detail(self, source_id, guard, charge):
        return self.map(self.get("/works/" + quote(source_id, safe=""), {}, guard, charge))

    def enrich(self, work, guard, charge):
        if work["identity"].startswith("arxiv:"):
            identifier = "https://doi.org/10.48550/arxiv." + work["identity"].removeprefix("arxiv:")
        elif work["doi"]:
            identifier = "https://doi.org/" + work["doi"]
        else:
            return None
        return self.detail(identifier, guard, charge)

    def expand(self, work, size, guard, charge, *, mode):
        if mode == "citing":
            filter_value = "cites:" + work["openalex"] if work["openalex"] else ""
        else:
            ids = work[mode][:size]
            filter_value = "openalex:" + "|".join(ids) if ids else ""
        if not filter_value:
            return []
        value = self.get("/works", {"filter": filter_value, "per_page": size}, guard, charge)
        return mapped(value.get("results", []), self.map)


class Crossref(ScholarlyProvider):
    name = "Crossref"
    supports_recent = True
    supports_history = True
    base = "https://api.crossref.org"

    def __init__(self):
        super().__init__()
        if contact := os.environ.get("DOCLAB_SCHOLARLY_CONTACT", "").strip():
            self.params["mailto"] = contact

    @staticmethod
    def map(item):
        doi = doi_id(item.get("DOI"))
        if not doi or item.get("type") in {"component", "peer-review", "reference-entry", "dataset"}:
            return None
        if any(x.get("type") in {"retraction", "withdrawal"} for x in item.get("update-to", [])):
            return None
        dates = (item.get("published") or item.get("issued") or {}).get("date-parts", [[]])[0]
        date = "-".join(str(part).zfill(4 if index == 0 else 2) for index, part in enumerate(dates[:3]))
        arxiv = arxiv_id(doi.removeprefix("10.48550/arxiv.")) if doi.startswith("10.48550/arxiv.") else ""
        return Work("Crossref", doi, plain((item.get("title") or [""])[0], 500),
                    "https://doi.org/" + quote(doi, safe="/:;"), doi=doi, arxiv=arxiv,
                    authors=[plain(" ".join(filter(None, (entry.get("given"), entry.get("family"), entry.get("name")))), 100)
                             for entry in (item.get("author") or [])[:30]],
                    abstract=plain(item.get("abstract"), 4000), date=date,
                    venue=plain((item.get("container-title") or [""])[0]),
                    kind=plain(item.get("type")), citations=number(item.get("is-referenced-by-count")),
                    topics=[plain(x, 80) for x in (item.get("subject") or [])[:8]],
                    references=[key for raw in (item.get("reference") or [])[:120] if (key := doi_id(raw.get("DOI")))],
                    updated=plain((item.get("indexed") or {}).get("date-time"), 32))

    def search(self, query, size, years, guard, charge, *, page=1, mode="relevance"):
        first, last = years
        if mode == "historical" and not last:
            last = max(first or 0, datetime.now(timezone.utc).year - 2)
        dates = []
        if first:
            dates.append(f"from-pub-date:{first}-01-01")
        if last:
            dates.append(f"until-pub-date:{last}-12-31")
        params = {"query.bibliographic": query, "rows": size, "offset": (page - 1) * size}
        if mode == "historical":
            params["query.title"] = params.pop("query.bibliographic")
        if dates:
            params["filter"] = ",".join(dates)
        if mode == "recent":
            params.update(sort="published", order="desc")
        elif mode == "representative":
            params.update(sort="is-referenced-by-count", order="desc")
        items = self.get("/works", params, guard, charge).get("message", {}).get("items", [])
        return Page(mapped(items, self.map), page + 1 if len(items) == size else None)

    def detail(self, source_id, guard, charge):
        return self.map(self.get("/works/" + quote(source_id, safe="/"), {}, guard, charge)["message"])


ATOM = "{http://www.w3.org/2005/Atom}"
ARXIV_NS = "{http://arxiv.org/schemas/atom}"


class Arxiv(ScholarlyProvider):
    name = "arXiv"
    base = "https://export.arxiv.org"
    interval = 3.1
    supports_recent = True
    supports_history = True

    @staticmethod
    def map(item):
        entry_id = item.findtext(ATOM + "id", "").split("/abs/")[-1]
        key = arxiv_id(entry_id)
        if not key:
            return None
        return Work("arXiv", key, plain(item.findtext(ATOM + "title"), 500),
                    "https://arxiv.org/abs/" + key, arxiv=key,
                    doi=doi_id(item.findtext(ARXIV_NS + "doi")),
                    authors=[plain(entry.findtext(ATOM + "name"), 100) for entry in item.findall(ATOM + "author")[:30]],
                    abstract=plain(item.findtext(ATOM + "summary"), 4000),
                    date=plain(item.findtext(ATOM + "published"), 10),
                    venue=plain(item.findtext(ARXIV_NS + "journal_ref")),
                    kind="preprint", topics=[plain(entry.get("term"), 80) for entry in item.findall(ATOM + "category")[:8]],
                    access="公开预印本", pdfs=[{"url": "https://arxiv.org/pdf/" + (base := re.sub(r"v\d+$", "", key)), "version": base + " (latest)",
                                                 "license": "", "source": "arXiv"}],
                    updated=plain(item.findtext(ATOM + "updated"), 32))

    def search(self, query, size, years, guard, charge, *, page=1, mode="relevance"):
        words = normalize(query).split()[:12]
        if not words:
            return Page([])
        expression = 'all:"' + " ".join(words) + '"' if mode in ("representative", "historical") and len(words) <= 3 else (
            "(" + " AND ".join("all:" + word for word in words) + ")")
        first, last = years
        if mode in ("historical", "representative") and not last:
            last = max(first or 0, datetime.now(timezone.utc).year - 2)
        if first or last:
            expression += f" AND submittedDate:[{first or 1991}01010000 TO {last or datetime.now(timezone.utc).year}12312359]"
        feed = self.get("/api/query", {"search_query": expression, "start": (page - 1) * size, "max_results": size,
                                      "sortBy": "submittedDate" if mode == "recent" else "relevance",
                                      "sortOrder": "descending"}, guard, charge, xml=True)
        entries = feed.findall(ATOM + "entry")
        return Page(mapped(entries, self.map), page + 1 if len(entries) == size else None)

    def detail(self, source_id, guard, charge):
        feed = self.get("/api/query", {"id_list": source_id}, guard, charge, xml=True)
        return next(iter(mapped(feed.findall(ATOM + "entry"), self.map)), None)
