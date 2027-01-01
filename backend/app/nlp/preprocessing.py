"""Single-pass spaCy preprocessing creating reusable Doc and SourceIndex objects."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.nlp.source_index import (
    ClauseSpan,
    SentenceSpan,
    SourceIndex,
    normalize_for_matching,
)
from app.nlp.spacy_loader import DEFAULT_SPACY_MODEL, get_model_metadata, get_spacy_model
from app.schemas import SourceRecord

ParserFn = Callable[[str], Any]

_NEWLINE_SPLIT_RE = re.compile(r"\r?\n+")
_SEMICOLON_SPLIT_RE = re.compile(r";")

_NEGATION_RE = re.compile(
    r"\b(?:not|no|never|none|nothing|neither|nor|without|don't|dont|doesn't|doesnt|"
    r"didn't|didnt|won't|wont|can't|cant|cannot|isn't|isnt|aren't|arent|exclude|"
    r"excluded|leave\s+\w+\s+out|omit)\b",
    re.IGNORECASE,
)
_EXCEPTION_RE = re.compile(r"\b(?:except|unless|other\s+than|apart\s+from|beside|besides)\b", re.I)
_CONDITION_RE = re.compile(
    r"\b(?:if|when|once|until|before|after|provided\s+that|depending\s+on|subject\s+to)\b",
    re.IGNORECASE,
)
_PRONOUN_RE = re.compile(
    r"\b(?:it|its|they|them|their|theirs|this|that|these|those|he|she|we|our|us)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class TokenInfo:
    """Lightweight immutable snapshot of a parsed spaCy token."""

    index: int
    text: str
    lemma: str
    pos: str
    tag: str
    dep: str
    head_index: int
    start_char: int
    end_char: int
    is_stop: bool
    is_punct: bool


@dataclass(frozen=True)
class PreprocessedDocument:
    """Shared single-parse output reused by all downstream NLP and rule services."""

    source_id: str
    revision_id: str
    original_text: str
    doc: Any
    source_index: SourceIndex
    tokens: tuple[TokenInfo, ...]
    model_name: str
    model_version: str
    parse_count: int = 1


def _trim_span(text: str, start: int, end: int) -> tuple[int, int] | None:
    """Shift [start, end) inward to exclude leading/trailing whitespace."""
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    if start >= end:
        return None
    return start, end


def _split_range_on_pattern(
    text: str, start: int, end: int, pattern: re.Pattern[str]
) -> list[tuple[int, int]]:
    """Split [start, end) on non-semantic separators without altering offsets."""
    segments: list[tuple[int, int]] = []
    cursor = start
    for match in pattern.finditer(text, start, end):
        trimmed = _trim_span(text, cursor, match.start())
        if trimmed is not None:
            segments.append(trimmed)
        cursor = match.end()
    tail = _trim_span(text, cursor, end)
    if tail is not None:
        segments.append(tail)
    return segments


def _extract_sentence_ranges(text: str, doc: Any) -> list[tuple[int, int]]:
    """Combine spaCy sentence boundaries with explicit line breaks for chat/list inputs."""
    raw_ranges: list[tuple[int, int]] = []
    sents = list(getattr(doc, "sents", ()))
    if sents:
        for sent in sents:
            raw_ranges.append((sent.start_char, sent.end_char))
    else:
        raw_ranges.append((0, len(text)))

    sentence_ranges: list[tuple[int, int]] = []
    for start, end in raw_ranges:
        for line_start, line_end in _split_range_on_pattern(text, start, end, _NEWLINE_SPLIT_RE):
            sentence_ranges.append((line_start, line_end))
    return sentence_ranges


def _build_sentences_and_clauses(
    text: str, sentence_ranges: list[tuple[int, int]]
) -> tuple[tuple[SentenceSpan, ...], tuple[ClauseSpan, ...]]:
    """Create immutable sentence and conservative clause spans with context links."""
    sentences: list[SentenceSpan] = []
    raw_clauses: list[tuple[str, int, int]] = []

    for sent_idx, (start, end) in enumerate(sentence_ranges):
        sentence_id = f"sent-{sent_idx}"
        quote = text[start:end]
        sentences.append(
            SentenceSpan(
                sentence_id=sentence_id,
                index=sent_idx,
                start_char=start,
                end_char=end,
                exact_quote=quote,
                normalized_text=normalize_for_matching(quote),
            )
        )
        # Split clauses conservatively ONLY on semicolons (and already-split newlines).
        # Never split away negation, exception ("except", "unless"), or condition words.
        for clause_start, clause_end in _split_range_on_pattern(
            text, start, end, _SEMICOLON_SPLIT_RE
        ):
            raw_clauses.append((sentence_id, clause_start, clause_end))

    total_clauses = len(raw_clauses)
    clauses: list[ClauseSpan] = []
    for idx, (sentence_id, start, end) in enumerate(raw_clauses):
        quote = text[start:end]
        neighbors: list[str] = []
        if idx > 0:
            neighbors.append(f"clause-{idx - 1}")
        if idx + 1 < total_clauses:
            neighbors.append(f"clause-{idx + 1}")

        clauses.append(
            ClauseSpan(
                clause_id=f"clause-{idx}",
                sentence_id=sentence_id,
                index=idx,
                start_char=start,
                end_char=end,
                exact_quote=quote,
                normalized_text=normalize_for_matching(quote),
                has_negation_marker=bool(_NEGATION_RE.search(quote)),
                has_exception_marker=bool(_EXCEPTION_RE.search(quote)),
                has_condition_marker=bool(_CONDITION_RE.search(quote)),
                has_pronoun=bool(_PRONOUN_RE.search(quote)),
                context_clause_ids=tuple(neighbors),
            )
        )

    return tuple(sentences), tuple(clauses)


def _extract_tokens(doc: Any) -> tuple[TokenInfo, ...]:
    tokens: list[TokenInfo] = []
    for token in doc:
        tokens.append(
            TokenInfo(
                index=token.i,
                text=token.text,
                lemma=token.lemma_,
                pos=token.pos_,
                tag=token.tag_,
                dep=token.dep_,
                head_index=token.head.i,
                start_char=token.idx,
                end_char=token.idx + len(token.text),
                is_stop=bool(token.is_stop),
                is_punct=bool(token.is_punct),
            )
        )
    return tuple(tokens)


def preprocess_text(
    *,
    source_id: str,
    revision_id: str,
    text: str,
    parser: ParserFn | None = None,
    model_name: str = DEFAULT_SPACY_MODEL,
) -> PreprocessedDocument:
    """Parse approved text once and construct the shared SourceIndex and token metadata."""
    if not text or not text.strip():
        raise ValueError("Cannot preprocess empty or whitespace-only text.")

    if parser is not None:
        doc = parser(text)
        loaded_name, loaded_version = "injected_parser", "test"
    else:
        nlp = get_spacy_model(model_name)
        loaded_name, loaded_version = get_model_metadata(nlp)
        doc = nlp(text)

    sentence_ranges = _extract_sentence_ranges(text, doc)
    sentences, clauses = _build_sentences_and_clauses(text, sentence_ranges)
    source_index = SourceIndex(
        source_id=source_id,
        revision_id=revision_id,
        original_text=text,
        sentences=sentences,
        clauses=clauses,
    )
    tokens = _extract_tokens(doc)

    return PreprocessedDocument(
        source_id=source_id,
        revision_id=revision_id,
        original_text=text,
        doc=doc,
        source_index=source_index,
        tokens=tokens,
        model_name=loaded_name,
        model_version=loaded_version,
        parse_count=1,
    )


def preprocess_source(
    source: SourceRecord,
    *,
    parser: ParserFn | None = None,
    model_name: str = DEFAULT_SPACY_MODEL,
) -> PreprocessedDocument:
    """Convenience wrapper preprocessing an immutable Stage 03 SourceRecord."""
    return preprocess_text(
        source_id=source.source_id,
        revision_id=source.revision_id,
        text=source.approved_text,
        parser=parser,
        model_name=model_name,
    )
