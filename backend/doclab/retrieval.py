"""Page-aware sparse retrieval that runs locally without a model or network."""
import math
import re
import unicodedata
from collections import Counter

from .models import DocumentChunk

CHUNK_SIZE = 850
CHUNK_OVERLAP = 110
MAX_EVIDENCE = 8
MAX_SUMMARY = 12
HAN = r"[\u3400-\u9fff\U00020000-\U000323af]"
TERMS = re.compile(rf"{HAN}+|(?:(?!{HAN})[^\W_]){{2,}}", re.UNICODE)
STOP_WORDS = set("a an and are could did does for from how in is it of on or please that the this to was were what when where which who why with would you".split())
STOP_HAN = set("的了吗呢啊是有和与也在为")
ALIAS_WEIGHT = 0.65

# Keep phrase variants together so a shared word alone cannot match an alias.
ENGLISH_ALIASES = (
    ("timetable", "schedule"),
    ("moisture monitor", "humidity sensor"),
    ("service interval", "maintenance interval"),
    ("spare parts", "replacement parts"),
    ("sign-off sheet", "approval form"),
    ("vent fan", "exhaust fan"),
)
ALIAS_PATTERNS = tuple(
    tuple(re.compile(r"\b" + r"[\s-]+".join(map(re.escape, re.split(r"[\s-]+", phrase))) + r"\b")
          for phrase in group)
    for group in ENGLISH_ALIASES
)


def vector(text: str) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for match in TERMS.finditer(unicodedata.normalize("NFKC", text).casefold()):
        word = match[0]
        if re.fullmatch(HAN, word[0]):
            han = word
            counts.update(character for character in han if character not in STOP_HAN)
            counts.update(han[index:index + 2] for index in range(len(han) - 1)
                          if all(character not in STOP_HAN for character in han[index:index + 2]))
            continue
        if len(word) > 1 and word not in STOP_WORDS:
            counts[word] += 1
    return dict(counts)


def chunks_for_pages(document_id: str, pages: list[dict]):
    for page in pages:
        text = page["content"]
        for position, start in enumerate(range(0, len(text), CHUNK_SIZE - CHUNK_OVERLAP)):
            sample = text[start:start + CHUNK_SIZE].strip()
            if sample:
                yield DocumentChunk(document_id=document_id, page_number=page["page_number"],
                                    position=position, content=sample, vector=vector(sample))
            if start + CHUNK_SIZE >= len(text):
                break


def query_aliases(question: str):
    text = unicodedata.normalize("NFKC", question).casefold()
    expansions = []
    for group in ALIAS_PATTERNS:
        missing = tuple(phrase for phrase in group if not phrase.search(text))
        if missing and len(missing) < len(group):
            expansions.append(missing)
    return expansions


def relevant(chunks: list[DocumentChunk], question: str) -> list[DocumentChunk]:
    query = vector(question)
    if not query:
        return []
    frequency: Counter[str] = Counter()
    for chunk in chunks:
        frequency.update(term for term in query if term in chunk.vector)

    expansions = query_aliases(question)
    alias_matches = {}
    alias_frequency: Counter[int] = Counter()
    if expansions:
        for position, chunk in enumerate(chunks):
            text = unicodedata.normalize("NFKC", chunk.content).casefold()
            matches = [i for i, group in enumerate(expansions) if any(phrase.search(text) for phrase in group)]
            if matches:
                alias_matches[position] = matches
                alias_frequency.update(matches)
    alias_scores = {i: ALIAS_WEIGHT * math.log(2) * (1 + math.log((len(chunks) + 1) / (count + 1)))
                    for i, count in alias_frequency.items()}

    def score(position: int, chunk: DocumentChunk):
        overlap = sum(
            math.log1p(chunk.vector[term]) * (1 + math.log((len(chunks) + 1) / (frequency[term] + 1)))
            * (1.5 if re.fullmatch(HAN + "{2}", term) else 1)
            for term in query if term in chunk.vector
        )
        overlap += sum(alias_scores[i] for i in alias_matches.get(position, ()))
        magnitude = math.sqrt(sum(math.log1p(value) ** 2 for value in chunk.vector.values()))
        return overlap / magnitude if magnitude else 0

    ranked = [(score(position, chunk), chunk) for position, chunk in enumerate(chunks)]
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    return [chunk for value, chunk in ranked[:MAX_EVIDENCE] if value > 0]


def summary_sample(chunks: list[DocumentChunk]) -> list[DocumentChunk]:
    if len(chunks) <= MAX_SUMMARY:
        return chunks
    return [chunks[round(index * (len(chunks) - 1) / (MAX_SUMMARY - 1))] for index in range(MAX_SUMMARY)]


def evidence(chunks: list[DocumentChunk]):
    return [{"id": f"S{index}", "chunk_id": item.id, "page_number": item.page_number,
             "content": item.content} for index, item in enumerate(chunks, 1)]
