"""Immutable Unicode source index preserving exact offsets and clause context."""

import re
import unicodedata

from pydantic import Field, model_validator

from app.schemas import EvidenceSpan, SourceRecord
from app.schemas.source import MAX_REQUEST_CHARS, ContractBase, SafeId

_WHITESPACE_RE = re.compile(r"\s+")
_PUNCT_TRANSLATION = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2013": "-",
        "\u2014": "-",
        "\u00a0": " ",
    }
)


def normalize_for_matching(text: str) -> str:
    """Return a matching-only normalized string.

    NEVER calculate EvidenceSpan or UI highlight offsets against this output.
    """
    normalized = unicodedata.normalize("NFKC", text).translate(_PUNCT_TRANSLATION)
    normalized = _WHITESPACE_RE.sub(" ", normalized).strip().lower()
    return normalized


class SentenceSpan(ContractBase):
    """Exact sentence boundary anchored to original Unicode code-point offsets."""

    sentence_id: SafeId
    index: int = Field(ge=0)
    start_char: int = Field(ge=0, le=MAX_REQUEST_CHARS)
    end_char: int = Field(gt=0, le=MAX_REQUEST_CHARS)
    exact_quote: str = Field(min_length=1, max_length=MAX_REQUEST_CHARS)
    normalized_text: str = Field(max_length=MAX_REQUEST_CHARS)

    @model_validator(mode="after")
    def validate_slice_length(self) -> "SentenceSpan":
        if self.end_char <= self.start_char:
            raise ValueError("end_char must be greater than start_char.")
        if len(self.exact_quote) != self.end_char - self.start_char:
            raise ValueError("exact_quote length must match end_char - start_char.")
        return self


class ClauseSpan(ContractBase):
    """Conservative clause candidate retaining local context and linguistic markers."""

    clause_id: SafeId
    sentence_id: SafeId
    index: int = Field(ge=0)
    start_char: int = Field(ge=0, le=MAX_REQUEST_CHARS)
    end_char: int = Field(gt=0, le=MAX_REQUEST_CHARS)
    exact_quote: str = Field(min_length=1, max_length=MAX_REQUEST_CHARS)
    normalized_text: str = Field(max_length=MAX_REQUEST_CHARS)
    has_negation_marker: bool = False
    has_exception_marker: bool = False
    has_condition_marker: bool = False
    has_pronoun: bool = False
    context_clause_ids: tuple[SafeId, ...] = ()

    @model_validator(mode="after")
    def validate_slice_length(self) -> "ClauseSpan":
        if self.end_char <= self.start_char:
            raise ValueError("end_char must be greater than start_char.")
        if len(self.exact_quote) != self.end_char - self.start_char:
            raise ValueError("exact_quote length must match end_char - start_char.")
        return self


class SourceIndex:
    """Read-only lookup index over the untouched approved text of one revision."""

    def __init__(
        self,
        *,
        source_id: str,
        revision_id: str,
        original_text: str,
        sentences: tuple[SentenceSpan, ...],
        clauses: tuple[ClauseSpan, ...],
    ) -> None:
        self.source_id = source_id
        self.revision_id = revision_id
        self.original_text = original_text
        self.sentences = sentences
        self.clauses = clauses
        self._clauses_by_id = {clause.clause_id: clause for clause in clauses}

    def extract_exact_quote(self, start_char: int, end_char: int) -> str:
        """Return the untouched Unicode slice [start_char, end_char) or raise ValueError."""
        if start_char < 0 or end_char <= start_char or end_char > len(self.original_text):
            raise ValueError(
                f"Span [{start_char}, {end_char}) out of bounds for text length "
                f"{len(self.original_text)}."
            )
        return self.original_text[start_char:end_char]

    def make_evidence_span(
        self,
        *,
        span_id: str,
        start_char: int,
        end_char: int,
        clause_id: str | None = None,
    ) -> EvidenceSpan:
        """Build a validated EvidenceSpan strictly from original_text offsets."""
        quote = self.extract_exact_quote(start_char, end_char)
        if clause_id is not None and clause_id not in self._clauses_by_id:
            raise ValueError(f"Unknown clause_id: {clause_id}")
        return EvidenceSpan(
            span_id=span_id,
            source_id=self.source_id,
            revision_id=self.revision_id,
            start_char=start_char,
            end_char=end_char,
            exact_quote=quote,
            clause_id=clause_id,
        )

    def validate_span(self, span: EvidenceSpan) -> bool:
        """Check source ID, revision ID, bounds, and exact original substring match."""
        if span.source_id != self.source_id or span.revision_id != self.revision_id:
            return False
        if span.end_char > len(self.original_text):
            return False
        return self.original_text[span.start_char : span.end_char] == span.exact_quote

    def find_all_occurrences(self, substring: str) -> tuple[tuple[int, int], ...]:
        """Return every exact (start_char, end_char) occurrence in original_text order."""
        if not substring:
            return ()
        matches: list[tuple[int, int]] = []
        search_from = 0
        while True:
            idx = self.original_text.find(substring, search_from)
            if idx == -1:
                break
            matches.append((idx, idx + len(substring)))
            search_from = idx + 1
        return tuple(matches)

    def get_sentence_for_span(self, start_char: int, end_char: int) -> SentenceSpan | None:
        """Return the sentence overlapping/containing [start_char, end_char), if any."""
        for sentence in self.sentences:
            if sentence.start_char <= start_char and end_char <= sentence.end_char:
                return sentence
        for sentence in self.sentences:
            if start_char < sentence.end_char and end_char > sentence.start_char:
                return sentence
        return None

    def get_clause_for_span(self, start_char: int, end_char: int) -> ClauseSpan | None:
        """Return the clause containing (or first overlapping) [start_char, end_char)."""
        for clause in self.clauses:
            if clause.start_char <= start_char and end_char <= clause.end_char:
                return clause
        for clause in self.clauses:
            if start_char < clause.end_char and end_char > clause.start_char:
                return clause
        return None

    def get_context_window(
        self, clause_id: str, *, before: int = 1, after: int = 1
    ) -> tuple[ClauseSpan, ...]:
        """Return the clause together with neighboring clauses for context resolution."""
        target = self._clauses_by_id.get(clause_id)
        if target is None:
            raise ValueError(f"Unknown clause_id: {clause_id}")
        start_idx = max(0, target.index - max(0, before))
        end_idx = min(len(self.clauses), target.index + max(0, after) + 1)
        return self.clauses[start_idx:end_idx]

    def matches_source_record(self, source: SourceRecord) -> bool:
        """Confirm this index belongs to the exact same source revision and text."""
        return (
            self.source_id == source.source_id
            and self.revision_id == source.revision_id
            and self.original_text == source.approved_text
        )
