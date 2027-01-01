"""Integration & golden tests for single-pass Stage 06 candidate extraction."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

from app.nlp.extractor import extract_candidates
from app.nlp.preprocessing import preprocess_text
from app.schemas import ConfirmationStatus, OwnerType, Phase, Polarity, QuantityOperator

FIXTURES_PATH = Path(__file__).resolve().parents[2] / "data" / "fixtures" / "extraction_cases.json"


def test_golden_extraction_cases() -> None:
    cases = json.loads(FIXTURES_PATH.read_text(encoding="utf-8"))
    for case in cases:
        text = case["text"]
        expected = case["expected"]
        doc = preprocess_text(source_id="src-gold", revision_id="rev-1", text=text)
        result = extract_candidates(doc, reference_date=date(2027, 1, 1))

        assert result.parse_count == 1
        assert len(result.candidates) == 1
        cand = result.candidates[0]
        claim = cand.claim

        # Exact evidence invariant on every candidate.
        assert doc.source_index.validate_span(cand.evidence_span) is True
        assert text[cand.evidence_span.start_char : cand.evidence_span.end_char] == (
            cand.evidence_span.exact_quote
        )
        assert 0.0 <= cand.extraction_confidence <= 1.0

        if "owner" in expected:
            assert claim.owner.value == expected["owner"], case["id"]
        if "action" in expected:
            assert claim.action == expected["action"], case["id"]
        if "polarity" in expected:
            assert claim.polarity.value == expected["polarity"], case["id"]
        if "phase" in expected:
            assert claim.phase.value == expected["phase"], case["id"]
        if "operator" in expected:
            assert claim.quantity is not None, case["id"]
            assert claim.quantity.operator.value == expected["operator"], case["id"]
        if "value" in expected:
            assert claim.quantity is not None and claim.quantity.value == Decimal(
                expected["value"]
            ), case["id"]
        if "unit" in expected:
            assert claim.quantity is not None and claim.quantity.unit == expected["unit"], case[
                "id"
            ]
        if "currency" in expected:
            assert claim.quantity is not None and claim.quantity.currency == expected["currency"], (
                case["id"]
            )
        if expected.get("has_exception"):
            assert len(claim.conditions) >= 1, case["id"]
            assert claim.conditions[0].scope == expected["exception_scope"], case["id"]
        if "is_vague_timing" in expected:
            assert cand.is_vague_timing is expected["is_vague_timing"], case["id"]
        if "normalized_date" in expected:
            assert claim.normalized_date == expected["normalized_date"], case["id"]
        if "suggested_status" in expected:
            assert cand.suggested_status.value == expected["suggested_status"], case["id"]


def test_combined_demo_request_preserves_ownership_and_ambiguity() -> None:
    text = (
        "Build up to five pages. We have a shop. Leave it out. "
        "Launch ASAP. We will send the photos."
    )
    doc = preprocess_text(source_id="src-demo", revision_id="rev-1", text=text)
    result = extract_candidates(doc)

    assert result.parse_count == 1
    assert len(result.candidates) == 5

    pages, shop_stmt, leave_out, asap, photos = result.candidates

    assert pages.claim.owner == OwnerType.BUILDER
    assert pages.claim.quantity is not None
    assert pages.claim.quantity.operator == QuantityOperator.UP_TO
    assert pages.claim.quantity.value == Decimal("5")

    # "We have a shop." is a client-existing asset context, never a builder deliverable.
    assert shop_stmt.claim.owner == OwnerType.CLIENT
    assert shop_stmt.ownership_reason == "client_statement_of_existing_asset"

    assert leave_out.claim.phase == Phase.EXCLUDED
    assert leave_out.claim.polarity == Polarity.NEGATIVE
    assert leave_out.has_ambiguous_reference is False  # single antecedent: "shop"

    assert asap.is_vague_timing is True
    assert asap.claim.normalized_date is None
    assert asap.suggested_status == ConfirmationStatus.UNCLEAR

    assert photos.claim.owner == OwnerType.CLIENT
    assert photos.claim.action == "send"

    for cand in result.candidates:
        assert doc.source_index.validate_span(cand.evidence_span) is True


def test_ambiguous_pronoun_with_multiple_antecedents_becomes_unclear() -> None:
    text = "We have a shop and a blog. Leave it out."
    doc = preprocess_text(source_id="src-amb", revision_id="rev-1", text=text)
    result = extract_candidates(doc)

    leave_out = result.candidates[-1]
    assert leave_out.has_ambiguous_reference is True
    assert leave_out.suggested_status == ConfirmationStatus.UNCLEAR
    # Extraction confidence remains separate from confirmation status.
    assert leave_out.extraction_confidence > 0.5


def test_punctuation_heavy_input_stays_exact_and_safe() -> None:
    text = "... Build one page. !!!"
    doc = preprocess_text(source_id="src-punc", revision_id="rev-1", text=text)
    result = extract_candidates(doc)
    assert len(result.candidates) == 1
    span = result.candidates[0].evidence_span
    assert "Build one page." in span.exact_quote
    assert doc.source_index.validate_span(span) is True

    # Pure punctuation-only request safely yields zero candidates without crashing.
    punc_only = preprocess_text(source_id="src-punc2", revision_id="rev-1", text="... !!! ---")
    assert extract_candidates(punc_only).candidates == ()
