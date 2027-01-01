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
# Split causal doubt/context from an explicit exclusion clause ("not sure..., so don't include...").
_CAUSAL_EXCLUSION_SPLIT_RE = re.compile(
    r",\s+(?=so\s+(?:please\s+)?(?:don['\u2019]?t|do\s+not|exclude|skip|leave|omit)\b)",
    re.IGNORECASE,
)

# Standalone greeting / salutation (with optional recipient name) and sign-off / thanks patterns.
_GREETING_PREFIX_RE = re.compile(
    r"^\s*(?:hi|hello|hey|dear|good\s+(?:morning|afternoon|evening)|greetings)"
    r"(?:\s+(?:there|all|everyone|team|sir|madam|folks|[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?))?"
    r"\s*[,!:.]+\s*",
    re.IGNORECASE,
)
_GREETING_ONLY_RE = re.compile(
    r"^\s*(?:hi|hello|hey|good\s+(?:morning|afternoon|evening)|greetings)"
    r"(?:\s+(?:there|all|everyone|team|sir|madam|folks|[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?))?"
    r"\s*[,!:.]*\s*$",
    re.IGNORECASE,
)
_DEAR_ONLY_RE = re.compile(
    r"^\s*dear\s+(?:team|sir|madam|all|everyone|[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s*[,!:.]*\s*$",
    re.IGNORECASE,
)
_SIGNOFF_ONLY_RE = re.compile(
    r"^\s*(?:(?:many\s+|warm\s+|kind\s+|best\s+|with\s+)?(?:thanks|thank\s+you)"
    r"(?:\s+(?:so\s+much|a\s+lot|in\s+advance))?"
    r"(?:\s*(?:&|and)\s*(?:best\s+|kind\s+|warm\s+)?regards)?"
    r"|(?:best|kind|warm|with)?\s*regards|best|cheers|sincerely|yours(?:\s+truly|\s+sincerely)?|"
    r"warmly|take\s+care|talk\s+soon|looking\s+forward(?:\s+to\s+hearing\s+from\s+you)?)"
    r"(?:\s*[,!:.—\u2013-]\s*(?:[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\s*[.!]*)?)?\s*$",
    re.IGNORECASE,
)
_SIGNOFF_SUFFIX_RE = re.compile(
    r"(?:^|[.!?]\s+|\s+)(?:(?:many\s+|warm\s+|kind\s+|best\s+)?(?:thanks|thank\s+you)"
    r"(?:\s+(?:so\s+much|a\s+lot|in\s+advance))?"
    r"(?:\s*(?:&|and)\s*(?:best\s+|kind\s+|warm\s+)?regards)?"
    r"|(?:best|kind|warm)?\s*regards|cheers|sincerely|yours(?:\s+truly|\s+sincerely)?)"
    r"(?:\s*[,!:.—\u2013-]\s*(?:[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\s*[.!]*)?|\s*[!.]*)\s*$",
    re.IGNORECASE,
)
_SIGNOFF_OPEN_COMMA_RE = re.compile(
    r"^\s*(?:(?:best|kind|warm)?\s*regards|best|cheers|sincerely|thanks|thank\s+you|yours)\s*,\s*$",
    re.IGNORECASE,
)
_STANDALONE_NAME_RE = re.compile(r"^\s*[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}\s*[.!]?\s*$")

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


def _is_greeting_or_signoff_line(snippet: str) -> bool:
    """Return True if a whole line/sentence is purely a greeting, thanks, or sign-off."""
    stripped = snippet.strip()
    if not stripped:
        return True
    return bool(
        _GREETING_ONLY_RE.match(stripped)
        or _DEAR_ONLY_RE.match(stripped)
        or _SIGNOFF_ONLY_RE.match(stripped)
    )


def _strip_edge_greeting_and_signoff(text: str, start: int, end: int) -> tuple[int, int] | None:
    """Trim leading greeting or trailing sign-off on the same line without dropping content."""
    trimmed = _trim_span(text, start, end)
    if trimmed is None:
        return None
    s, e = trimmed
    snippet = text[s:e]

    if _is_greeting_or_signoff_line(snippet):
        return None

    # Strip leading greeting when followed by real content on the same line (e.g. "Hello! We...").
    greet_match = _GREETING_PREFIX_RE.match(snippet)
    if greet_match is not None:
        after = snippet[greet_match.end() :]
        if after and any(ch.isalnum() for ch in after):
            s = s + greet_match.end()
            snippet = text[s:e]

    # Strip trailing sign-off after sentence-ending punctuation (e.g. "... Friday. Regards, Meera").
    signoff_match = _SIGNOFF_SUFFIX_RE.search(snippet)
    if signoff_match is not None:
        prefix = snippet[: signoff_match.start()]
        matched_text = signoff_match.group(0)
        # Only strip if it starts at sentence boundary (or after whitespace following . ! ?).
        if (
            matched_text[:1] in {".", "!", "?"}
            or signoff_match.start() == 0
            or prefix.rstrip().endswith((".", "!", "?"))
        ):
            cut = signoff_match.start()
            if matched_text[:1] in {".", "!", "?"}:
                cut += 1
            if prefix.strip():
                e = s + cut

    return _trim_span(text, s, e)


def _extract_sentence_ranges(text: str, doc: Any) -> list[tuple[int, int]]:
    """Combine spaCy sentence boundaries with line breaks, dropping greetings/sign-offs."""
    raw_ranges: list[tuple[int, int]] = []
    sents = list(getattr(doc, "sents", ()))
    if sents:
        for sent in sents:
            raw_ranges.append((sent.start_char, sent.end_char))
    else:
        raw_ranges.append((0, len(text)))

    sentence_ranges: list[tuple[int, int]] = []
    prev_was_open_signoff = False
    for start, end in raw_ranges:
        for line_start, line_end in _split_range_on_pattern(text, start, end, _NEWLINE_SPLIT_RE):
            snippet = text[line_start:line_end]
            if prev_was_open_signoff and _STANDALONE_NAME_RE.match(snippet):
                prev_was_open_signoff = False
                continue
            prev_was_open_signoff = bool(_SIGNOFF_OPEN_COMMA_RE.match(snippet))
            cleaned = _strip_edge_greeting_and_signoff(text, line_start, line_end)
            if cleaned is not None:
                sentence_ranges.append(cleaned)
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
        # Split clauses conservatively on semicolons, newlines, and causal doubt+exclusion joins.
        # Never split away exception ("except", "unless") or condition words.
        for semi_start, semi_end in _split_range_on_pattern(text, start, end, _SEMICOLON_SPLIT_RE):
            for clause_start, clause_end in _split_range_on_pattern(
                text, semi_start, semi_end, _CAUSAL_EXCLUSION_SPLIT_RE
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
