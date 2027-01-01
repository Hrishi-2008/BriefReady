"""Tests for immutable Unicode SourceIndex and matching-only normalization."""

from datetime import UTC, datetime

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.nlp.source_index import (
    ClauseSpan,
    SentenceSpan,
    SourceIndex,
    normalize_for_matching,
)
from app.schemas import SourceRecord


def _build_index(text: str) -> SourceIndex:
    s1 = SentenceSpan(
        sentence_id="sent-0",
        index=0,
        start_char=0,
        end_char=len(text),
        exact_quote=text,
        normalized_text=normalize_for_matching(text),
    )
    c1 = ClauseSpan(
        clause_id="clause-0",
        sentence_id="sent-0",
        index=0,
        start_char=0,
        end_char=len(text),
        exact_quote=text,
        normalized_text=normalize_for_matching(text),
    )
    return SourceIndex(
        source_id="src-idx",
        revision_id="rev-1",
        original_text=text,
        sentences=(s1,),
        clauses=(c1,),
    )


def test_normalize_for_matching_does_not_affect_exact_quotes() -> None:
    text = "“Modern” site — under ₹50,000\u00a0🚀"
    idx = _build_index(text)
    norm = normalize_for_matching(text)

    assert norm == '"modern" site - under ₹50,000 🚀'
    assert idx.extract_exact_quote(0, len(text)) == text
    assert len(norm) != len(text) or norm != text


def test_find_all_occurrences_handles_repeated_phrases() -> None:
    text = "Build a page. Update a page. Delete a page."
    idx = _build_index(text)
    hits = idx.find_all_occurrences("a page")
    assert len(hits) == 3
    for start, end in hits:
        assert idx.extract_exact_quote(start, end) == "a page"
    assert len({start for start, _ in hits}) == 3


def test_make_and_validate_evidence_span_checks_bounds_and_revision() -> None:
    text = "We\u2019ll launch café 🚀 under ₹50,000."
    idx = _build_index(text)
    start = text.index("café 🚀")
    span = idx.make_evidence_span(
        span_id="sp-1",
        start_char=start,
        end_char=start + len("café 🚀"),
        clause_id="clause-0",
    )
    assert idx.validate_span(span) is True

    stale = span.model_copy(update={"revision_id": "rev-old"})
    assert idx.validate_span(stale) is False

    with pytest.raises(ValueError, match="out of bounds"):
        idx.extract_exact_quote(0, len(text) + 1)

    with pytest.raises(ValueError, match="Unknown clause_id"):
        idx.make_evidence_span(span_id="sp-2", start_char=0, end_char=5, clause_id="clause-99")


def test_source_record_matching_and_lookup() -> None:
    text = "Build five pages. No login except staff."
    source = SourceRecord(
        source_id="src-idx",
        revision_id="rev-1",
        original_text=text,
        approved_text=text,
        created_at=datetime(2027, 1, 1, 12, 0, tzinfo=UTC),
    )
    idx = _build_index(text)
    assert idx.matches_source_record(source) is True
    assert idx.get_sentence_for_span(0, 5) is not None
    assert idx.get_clause_for_span(18, 25) is not None
    assert len(idx.get_context_window("clause-0")) == 1


@given(text=st.text(min_size=1, max_size=80).filter(lambda s: bool(s.strip())))
def test_exact_quote_roundtrip_unicode_property(text: str) -> None:
    idx = _build_index(text)
    assert idx.extract_exact_quote(0, len(text)) == text
    span = idx.make_evidence_span(span_id="sp-p", start_char=0, end_char=len(text))
    assert idx.validate_span(span) is True
