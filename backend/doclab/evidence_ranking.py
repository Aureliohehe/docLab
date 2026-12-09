"""Promote topical fragments that contain a requested detail."""

import re
import unicodedata

from . import retrieval
from .models import DocumentChunk
from .question_evidence import CLAUSES, SENTENCES, question_detail_checks

RERANK_WINDOW = 3


def _detail_score(question, terms, aliases, chunk):
    best = 0
    for sentence in SENTENCES.split(unicodedata.normalize("NFKC", chunk.content)):
        matches = sum(term in terms for term in retrieval.vector(sentence))
        if not matches:
            continue
        checks = question_detail_checks(question, [sentence])
        if checks and all(checks):
            return 2
        normalized = sentence.casefold()
        if matches >= 2 and any(pattern.search(normalized) for group in aliases for pattern in group):
            best = 1
    return best


def rerank_candidates(question: str, chunks: list[DocumentChunk]) -> list[DocumentChunk]:
    if len(chunks) < 2:
        return chunks
    terms = {term for term in retrieval.vector(question) if len(term) > 1}
    aliases = retrieval.query_aliases(question)
    if not terms and not aliases:
        return chunks

    leading = chunks[:RERANK_WINDOW]
    return sorted(leading, key=lambda chunk: _detail_score(question, terms, aliases, chunk), reverse=True) + chunks[RERANK_WINDOW:]


def cover_question_parts(question: str, chunks: list[DocumentChunk], ranked: list[DocumentChunk]) -> list[DocumentChunk]:
    """Promote one supported fragment per recognized part when the leading results omit it."""
    parts = [part.strip() for part in CLAUSES.split(unicodedata.normalize("NFKC", question)) if part.strip()]
    if not ranked or not 2 <= len(parts) <= RERANK_WINDOW or any(not question_detail_checks(part, []) for part in parts):
        return ranked

    leading = ranked[:RERANK_WINDOW]
    picked = {}
    promote = False
    for part in parts:
        terms = {term for term in retrieval.vector(part) if len(term) > 1}

        def supports(chunk):
            return _detail_score(part, terms, (), chunk) == 2

        match = next((chunk for chunk in picked.values() if supports(chunk)), None)
        if match is None:
            match = next((chunk for chunk in leading if supports(chunk)), None)
        if match is None:
            match = next((chunk for chunk in retrieval.relevant(chunks, part) if supports(chunk)), None)
            if match is None:
                return ranked
            promote = True
        picked[match.id] = match

    if not promote:
        return ranked
    for chunk in ranked:
        picked.setdefault(chunk.id, chunk)
    return list(picked.values())[:retrieval.MAX_EVIDENCE]
