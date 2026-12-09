"""Promote topical fragments that contain a requested detail."""

import re
import unicodedata

from . import retrieval
from .models import DocumentChunk
from .question_evidence import SENTENCES, question_detail_checks

RERANK_WINDOW = 3


def rerank_candidates(question: str, chunks: list[DocumentChunk]) -> list[DocumentChunk]:
    if len(chunks) < 2:
        return chunks
    terms = {term for term in retrieval.vector(question) if len(term) > 1}
    aliases = retrieval.query_aliases(question)
    if not terms and not aliases:
        return chunks

    def score(chunk: DocumentChunk):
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

    leading = chunks[:RERANK_WINDOW]
    return sorted(leading, key=score, reverse=True) + chunks[RERANK_WINDOW:]
