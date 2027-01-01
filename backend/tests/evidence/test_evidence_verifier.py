"""Adversarial mutation and status-gate tests for Stage 10 independent evidence verification."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from app.evidence.status_policy import compute_confirmed_evidence_coverage
from app.evidence.verifier import VerificationCandidate, verify_claims_independently
from app.schemas import (
    ConditionClause,
    ConditionType,
    ConfirmationStatus,
    ConflictRecord,
    ConflictStatus,
    ConflictType,
    EvidenceSpan,
    OwnerType,
    Phase,
    Polarity,
    QuantityOperator,
    QuantityValue,
    RequirementClaim,
    SourceRecord,
)


def _source(text: str) -> SourceRecord:
    return SourceRecord(
        source_id="src-ev",
        revision_id="rev-1",
        original_text=text,
        approved_text=text,
        created_at=datetime(2027, 1, 1, 12, 0, tzinfo=UTC),
    )


def _span(text: str, quote: str, span_id: str = "sp-1", revision_id: str = "rev-1") -> EvidenceSpan:
    start = text.index(quote)
    return EvidenceSpan(
        span_id=span_id,
        source_id="src-ev",
        revision_id=revision_id,
        start_char=start,
        end_char=start + len(quote),
        exact_quote=quote,
    )


def test_valid_explicit_claim_passes_with_100_percent_evidence_coverage() -> None:
    text = "Build up to five pages."
    src = _source(text)
    sp = _span(text, text)
    claim = RequirementClaim(
        claim_id="clm-1",
        source_id="src-ev",
        revision_id="rev-1",
        actor="builder",
        action="build",
        object="pages",
        quantity=QuantityValue(
            raw_text="up to five pages",
            operator=QuantityOperator.UP_TO,
            value=Decimal("5"),
            unit="pages",
        ),
        phase=Phase.CURRENT,
        owner=OwnerType.BUILDER,
        evidence_span_ids=("sp-1",),
    )
    res = verify_claims_independently(
        source=src,
        candidates=(VerificationCandidate(claim=claim, extraction_confidence=0.95),),
        evidence_spans=(sp,),
    )
    assert res.confirmed_claim_ids == ("clm-1",)
    assert res.assessments[0].confirmation_status == ConfirmationStatus.CONFIRMED
    assert res.assessments[0].verifier_passed is True
    assert (
        compute_confirmed_evidence_coverage(
            source=src,
            claims=(claim,),
            assessments=res.assessments,
            span_map={"sp-1": sp},
        )
        == 1.0
    )


@pytest.mark.parametrize(
    ("mutation", "expected_reason"),
    [
        ("quote", "quote_mismatch"),
        ("offset", "quote_mismatch"),
        ("revision", "span_revision_mismatch"),
        ("amount", "constraint_altered"),
        ("operator", "constraint_altered"),
        ("object", "object_ungrounded"),
    ],
)
def test_mutation_failures_block_confirmation(mutation: str, expected_reason: str) -> None:
    text = "Build up to five pages. Extra words here."
    src = _source(text)
    quote = "Build up to five pages."
    sp = _span(text, quote)
    claim = RequirementClaim(
        claim_id="clm-1",
        source_id="src-ev",
        revision_id="rev-1",
        actor="builder",
        action="build",
        object="pages",
        quantity=QuantityValue(
            raw_text="up to five pages",
            operator=QuantityOperator.UP_TO,
            value=Decimal("5"),
            unit="pages",
        ),
        phase=Phase.CURRENT,
        owner=OwnerType.BUILDER,
        evidence_span_ids=("sp-1",),
    )

    if mutation == "quote":
        sp = sp.model_copy(update={"exact_quote": "Build up to nine pages."})
    elif mutation == "offset":
        sp = sp.model_copy(update={"start_char": 1, "end_char": 1 + len(quote)})
    elif mutation == "revision":
        sp = sp.model_copy(update={"revision_id": "rev-old"})
    elif mutation == "amount":
        claim = claim.model_copy(
            update={"quantity": claim.quantity.model_copy(update={"value": Decimal("7")})}  # type: ignore[union-attr]
        )
    elif mutation == "operator":
        claim = claim.model_copy(
            update={
                "quantity": claim.quantity.model_copy(update={"operator": QuantityOperator.EXACT})  # type: ignore[union-attr]
            }
        )
    elif mutation == "object":
        claim = claim.model_copy(update={"object": "payment gateway"})

    # Even with extraction_confidence=0.99, mutations MUST be rejected.
    res = verify_claims_independently(
        source=src,
        candidates=(VerificationCandidate(claim=claim, extraction_confidence=0.99),),
        evidence_spans=(sp,),
    )
    assert res.rejected_claim_ids == ("clm-1",)
    assert res.assessments[0].confirmation_status == ConfirmationStatus.REJECTED
    assert expected_reason in res.assessments[0].reason_codes


def test_owner_negation_exception_and_condition_mutations_rejected() -> None:
    # 1. Wrong owner on client input.
    photos_text = "We will send the photos."
    photos_src = _source(photos_text)
    photos_sp = _span(photos_text, photos_text)
    wrong_owner = RequirementClaim(
        claim_id="c-own",
        source_id="src-ev",
        revision_id="rev-1",
        action="send",
        object="photos",
        phase=Phase.CURRENT,
        owner=OwnerType.BUILDER,
        evidence_span_ids=("sp-1",),
    )
    r1 = verify_claims_independently(
        source=photos_src,
        candidates=(VerificationCandidate(claim=wrong_owner, extraction_confidence=0.99),),
        evidence_spans=(photos_sp,),
    )
    assert r1.rejected_claim_ids == ("c-own",)
    assert "owner_mismatch_client_input" in r1.assessments[0].reason_codes

    # 2. Reversed polarity on "No login except for staff."
    login_text = "No login except for staff."
    login_src = _source(login_text)
    login_sp = _span(login_text, login_text)
    reversed_pol = RequirementClaim(
        claim_id="c-pol",
        source_id="src-ev",
        revision_id="rev-1",
        action="provide",
        object="login",
        phase=Phase.CURRENT,
        polarity=Polarity.POSITIVE,
        conditions=(
            ConditionClause(
                condition_type=ConditionType.EXCEPT,
                condition_text="except for staff",
                polarity=Polarity.POSITIVE,
                scope="staff",
            ),
        ),
        owner=OwnerType.BUILDER,
        evidence_span_ids=("sp-1",),
    )
    r2 = verify_claims_independently(
        source=login_src,
        candidates=(VerificationCandidate(claim=reversed_pol, extraction_confidence=0.99),),
        evidence_spans=(login_sp,),
    )
    assert r2.rejected_claim_ids == ("c-pol",)
    assert "polarity_reversed" in r2.assessments[0].reason_codes

    # 3. Dropped exception clause.
    dropped_exc = reversed_pol.model_copy(
        update={"claim_id": "c-exc", "polarity": Polarity.NEGATIVE, "conditions": ()}
    )
    r3 = verify_claims_independently(
        source=login_src,
        candidates=(VerificationCandidate(claim=dropped_exc, extraction_confidence=0.99),),
        evidence_spans=(login_sp,),
    )
    assert r3.rejected_claim_ids == ("c-exc",)
    assert "exception_dropped" in r3.assessments[0].reason_codes

    # 4. Dropped condition clause.
    cond_text = "Show prices if approved."
    cond_src = _source(cond_text)
    cond_sp = _span(cond_text, cond_text)
    dropped_cond = RequirementClaim(
        claim_id="c-cond",
        source_id="src-ev",
        revision_id="rev-1",
        action="show",
        object="prices",
        phase=Phase.CURRENT,
        owner=OwnerType.BUILDER,
        evidence_span_ids=("sp-1",),
    )
    r4 = verify_claims_independently(
        source=cond_src,
        candidates=(VerificationCandidate(claim=dropped_cond, extraction_confidence=0.99),),
        evidence_spans=(cond_sp,),
    )
    assert r4.rejected_claim_ids == ("c-cond",)
    assert "condition_dropped" in r4.assessments[0].reason_codes


def test_vague_date_fabrication_and_phase_promotion_rejected() -> None:
    asap_text = "Launch ASAP."
    asap_src = _source(asap_text)
    asap_sp = _span(asap_text, asap_text)
    fake_date = RequirementClaim(
        claim_id="c-date",
        source_id="src-ev",
        revision_id="rev-1",
        action="launch",
        raw_date_text="ASAP",
        normalized_date=date(2027, 1, 15),
        phase=Phase.CURRENT,
        owner=OwnerType.BUILDER,
        evidence_span_ids=("sp-1",),
    )
    res_date = verify_claims_independently(
        source=asap_src,
        candidates=(VerificationCandidate(claim=fake_date, extraction_confidence=0.99),),
        evidence_spans=(asap_sp,),
    )
    assert res_date.rejected_claim_ids == ("c-date",)
    assert "fabricated_date_from_vague_timing" in res_date.assessments[0].reason_codes

    future_text = "Add analytics in phase 2."
    future_src = _source(future_text)
    future_sp = _span(future_text, future_text)
    promoted = RequirementClaim(
        claim_id="c-fut",
        source_id="src-ev",
        revision_id="rev-1",
        action="add",
        object="analytics",
        phase=Phase.CURRENT,
        owner=OwnerType.BUILDER,
        evidence_span_ids=("sp-1",),
    )
    res_fut = verify_claims_independently(
        source=future_src,
        candidates=(VerificationCandidate(claim=promoted, extraction_confidence=0.99),),
        evidence_spans=(future_sp,),
    )
    assert res_fut.rejected_claim_ids == ("c-fut",)
    assert "phase_promoted_to_current" in res_fut.assessments[0].reason_codes


def test_unresolved_conflict_and_processing_failure_stay_unclear_not_missing() -> None:
    text = "Build five pages."
    src = _source(text)
    sp = _span(text, text)
    claim = RequirementClaim(
        claim_id="c-1",
        source_id="src-ev",
        revision_id="rev-1",
        action="build",
        object="pages",
        phase=Phase.CURRENT,
        owner=OwnerType.BUILDER,
        evidence_span_ids=("sp-1",),
    )
    conflict = ConflictRecord(
        conflict_id="cf-1",
        conflict_type=ConflictType.QUANTITY,
        status=ConflictStatus.UNRESOLVED,
        claim_ids=("c-1", "c-2"),
        summary="Incompatible page count.",
    )

    res_conf = verify_claims_independently(
        source=src,
        candidates=(VerificationCandidate(claim=claim, extraction_confidence=0.98),),
        evidence_spans=(sp,),
        conflicts=(conflict,),
    )
    assert res_conf.assessments[0].confirmation_status == ConfirmationStatus.UNCLEAR
    assert "unresolved_conflict" in res_conf.assessments[0].reason_codes

    res_fail = verify_claims_independently(
        source=src,
        candidates=(
            VerificationCandidate(
                claim=claim,
                extraction_confidence=0.98,
                has_processing_failure=True,
            ),
        ),
        evidence_spans=(sp,),
    )
    assert res_fail.assessments[0].confirmation_status == ConfirmationStatus.UNCLEAR
    assert res_fail.assessments[0].confirmation_status != ConfirmationStatus.MISSING
    assert "processing_failure_review" in res_fail.assessments[0].reason_codes
