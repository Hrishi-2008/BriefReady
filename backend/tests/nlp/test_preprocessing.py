"""Tests for single-pass spaCy preprocessing, loader caching, and clause preservation."""

from datetime import UTC, datetime

import pytest

from app.nlp.preprocessing import preprocess_source, preprocess_text
from app.nlp.spacy_loader import (
    SpacyModelNotFoundError,
    clear_spacy_cache,
    get_spacy_model,
)
from app.schemas import SourceRecord


def test_real_spacy_model_loads_once_and_caches() -> None:
    clear_spacy_cache()
    nlp_first = get_spacy_model()
    nlp_second = get_spacy_model()
    assert nlp_first is nlp_second
    assert nlp_first.meta["name"] == "core_web_sm"


def test_missing_spacy_model_raises_actionable_error() -> None:
    with pytest.raises(SpacyModelNotFoundError, match="not installed"):
        get_spacy_model("en_core_web_does_not_exist_999")


def test_injected_parser_is_invoked_exactly_once() -> None:
    calls = 0

    class FakeSent:
        def __init__(self, start_char: int, end_char: int) -> None:
            self.start_char = start_char
            self.end_char = end_char

    class FakeDoc:
        def __init__(self, text: str) -> None:
            self.sents = [FakeSent(0, len(text))]

        def __iter__(self):
            return iter(())

    def spy_parser(text: str) -> FakeDoc:
        nonlocal calls
        calls += 1
        return FakeDoc(text)

    result = preprocess_text(
        source_id="src-spy",
        revision_id="rev-1",
        text="Build up to five pages.",
        parser=spy_parser,
    )
    assert calls == 1
    assert result.parse_count == 1
    assert result.model_name == "injected_parser"
    assert result.source_index.extract_exact_quote(0, len(result.original_text)) == (
        "Build up to five pages."
    )


def test_preprocessing_preserves_unicode_contractions_and_offsets() -> None:
    text = "We\u2019ll build a café 🚀 site — budget under ₹50,000.\r\nDon\u2019t include a blog."
    doc_bundle = preprocess_text(source_id="src-u", revision_id="rev-2", text=text)

    assert doc_bundle.parse_count == 1
    assert doc_bundle.model_name == "core_web_sm"
    assert len(doc_bundle.tokens) > 0

    for sent in doc_bundle.source_index.sentences:
        assert text[sent.start_char : sent.end_char] == sent.exact_quote
    for clause in doc_bundle.source_index.clauses:
        assert text[clause.start_char : clause.end_char] == clause.exact_quote
    for token in doc_bundle.tokens:
        assert text[token.start_char : token.end_char] == token.text


@pytest.mark.parametrize(
    "text",
    [
        "No login except for staff.",
        "Do not launch unless payments are tested.",
        "Keep the homepage clean before launch and after handoff.",
        "We have a shop. Leave it out.",
    ],
)
def test_negation_exception_and_condition_words_are_not_split_away(text: str) -> None:
    bundle = preprocess_text(source_id="src-keep", revision_id="rev-1", text=text)
    clauses = bundle.source_index.clauses
    # None of these single/simple sentences should break around except/unless/not/before/after.
    if text.count(".") == 1:
        assert len(clauses) == 1
        assert clauses[0].exact_quote == text
    assert any(
        c.has_negation_marker or c.has_exception_marker or c.has_condition_marker or c.has_pronoun
        for c in clauses
    )


def test_multiline_bullets_and_semicolon_clauses_have_context_links() -> None:
    text = "Build five pages;\n- Home page\n- About page\n- Leave the shop out."
    bundle = preprocess_text(source_id="src-ml", revision_id="rev-1", text=text)
    clauses = bundle.source_index.clauses

    assert len(clauses) >= 4
    assert clauses[0].context_clause_ids == ("clause-1",)
    assert "clause-0" in clauses[1].context_clause_ids
    window = bundle.source_index.get_context_window("clause-1", before=1, after=1)
    assert [c.clause_id for c in window] == ["clause-0", "clause-1", "clause-2"]
    for clause in clauses:
        assert text[clause.start_char : clause.end_char] == clause.exact_quote


def test_repeated_phrases_keep_distinct_sentence_and_clause_offsets() -> None:
    text = "Keep it simple. Keep it simple."
    bundle = preprocess_text(source_id="src-rep", revision_id="rev-1", text=text)
    occurrences = bundle.source_index.find_all_occurrences("Keep it simple.")
    assert occurrences == ((0, 15), (16, 31))
    assert len(bundle.source_index.clauses) == 2
    assert bundle.source_index.clauses[0].start_char == 0
    assert bundle.source_index.clauses[1].start_char == 16


@pytest.mark.parametrize("blank", ["", "   ", "\n\t\r\n"])
def test_empty_or_whitespace_input_rejected(blank: str) -> None:
    with pytest.raises(ValueError, match="empty"):
        preprocess_text(source_id="src-empty", revision_id="rev-1", text=blank)


def test_preprocess_source_record_wrapper() -> None:
    text = "Build up to five pages. We will send the photos."
    source = SourceRecord(
        source_id="src-wrap",
        revision_id="rev-3",
        original_text=text,
        approved_text=text,
        created_at=datetime(2027, 1, 1, 12, 0, tzinfo=UTC),
    )
    bundle = preprocess_source(source)
    assert bundle.source_index.matches_source_record(source) is True
    assert bundle.source_id == "src-wrap"
    assert bundle.revision_id == "rev-3"
