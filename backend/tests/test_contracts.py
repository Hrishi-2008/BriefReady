"""Contract and invariant tests for BriefReady Stage 03 Pydantic schemas."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from app.schemas import (
    MAX_REQUEST_CHARS,
    BriefSectionItem,
    BriefSections,
    ClaimAssessment,
    ClarificationQuestion,
    ConditionClause,
    ConditionType,
    ConfirmationStatus,
    ConflictRecord,
    ConflictStatus,
    ConflictType,
    DecisionRecord,
    DecisionState,
    DeliverableItem,
    EditorType,
    ErrorCode,
    ErrorFieldDetail,
    ErrorResponse,
    EvidenceSpan,
    ItemConfirmation,
    MaskingSpan,
    Modality,
    OwnerType,
    Phase,
    Polarity,
    ProcessingMetrics,
    ProcessingStatus,
    ProcessingWarning,
    QuantityOperator,
    QuantityValue,
    RequirementClaim,
    ReviewEdit,
    ReviewRequest,
    ReviewResponse,
    RouteUsed,
    SourceRecord,
    WarningCode,
)


def _sample_source(text: str = "Build up to five pages. Under ₹50,000.") -> SourceRecord:
    return SourceRecord(
        source_id="src-001",
        revision_id="rev-1",
        original_text=text,
        approved_text=text,
        created_at=datetime(2027, 1, 1, 12, 0, tzinfo=UTC),
    )


def _sample_span(
    text: str,
    quote: str,
    span_id: str = "sp-1",
    source_id: str = "src-001",
    revision_id: str = "rev-1",
) -> EvidenceSpan:
    start = text.index(quote)
    return EvidenceSpan(
        span_id=span_id,
        source_id=source_id,
        revision_id=revision_id,
        start_char=start,
        end_char=start + len(quote),
        exact_quote=quote,
    )


def _sample_claim(
    claim_id: str = "clm-1",
    span_id: str = "sp-1",
    owner: OwnerType = OwnerType.BUILDER,
    phase: Phase = Phase.CURRENT,
    polarity: Polarity = Polarity.POSITIVE,
    revision_id: str = "rev-1",
) -> RequirementClaim:
    return RequirementClaim(
        claim_id=claim_id,
        source_id="src-001",
        revision_id=revision_id,
        actor="builder" if owner == OwnerType.BUILDER else "client",
        action="build",
        object="website pages",
        quantity=QuantityValue(
            raw_text="up to five pages",
            operator=QuantityOperator.UP_TO,
            value=Decimal("5"),
            unit="pages",
        ),
        phase=phase,
        modality=Modality.MUST,
        polarity=polarity,
        owner=owner,
        evidence_span_ids=(span_id,),
    )


# --- SourceRecord, MaskingSpan & EvidenceSpan ---


def test_source_record_accepts_valid_unicode_and_masking() -> None:
    text = "Contact me at a@b.com for café site."
    start = text.index("a@b.com")
    source = SourceRecord(
        source_id="src_1",
        revision_id="rev-2027.1",
        original_text=text,
        approved_text=text,
        created_at=datetime(2027, 1, 1, 12, 0, tzinfo=UTC),
        language="en-IN",
        masking_spans=(MaskingSpan(start_char=start, end_char=start + 7, label="EMAIL"),),
    )
    assert source.language == "en-IN"


@pytest.mark.parametrize("bad_id", ["", " ", "src/1", "src 1", "-leading", "a" * 65])
def test_malformed_ids_rejected(bad_id: str) -> None:
    with pytest.raises(ValidationError):
        ReviewRequest(source_id=bad_id, revision_id="rev-1", approved_text="Build a site.")


def test_source_record_rejects_naive_timestamp_and_blank_text() -> None:
    with pytest.raises(ValidationError):
        SourceRecord(
            source_id="src-1",
            revision_id="rev-1",
            original_text="Valid text",
            approved_text="Valid text",
            created_at=datetime(2027, 1, 1, 12, 0),
        )
    with pytest.raises(ValidationError):
        SourceRecord(
            source_id="src-1",
            revision_id="rev-1",
            original_text="   ",
            approved_text="Valid text",
            created_at=datetime(2027, 1, 1, 12, 0, tzinfo=UTC),
        )


def test_overlapping_masking_spans_rejected() -> None:
    with pytest.raises(ValidationError):
        ReviewRequest(
            source_id="src-1",
            revision_id="rev-1",
            approved_text="0123456789",
            masking_spans=(
                MaskingSpan(start_char=0, end_char=5, label="A"),
                MaskingSpan(start_char=4, end_char=8, label="B"),
            ),
        )


def test_evidence_span_unicode_offsets_and_source_matching() -> None:
    text = "Budget under ₹50,000 for café 🚀 launch."
    source = _sample_source(text)
    span = _sample_span(text, "café 🚀")
    assert span.matches_source(source)

    wrong_rev = _sample_span(text, "café 🚀", revision_id="rev-2")
    assert not wrong_rev.matches_source(source)

    with pytest.raises(ValidationError):
        EvidenceSpan(
            span_id="sp-bad",
            source_id="src-001",
            revision_id="rev-1",
            start_char=0,
            end_char=4,
            exact_quote="longer-than-4",
        )


@given(prefix=st.text(max_size=20), quote=st.text(min_size=1, max_size=20))
def test_evidence_span_unicode_length_property(prefix: str, quote: str) -> None:
    text = prefix + quote
    start = len(prefix)
    end = start + len(quote)
    span = EvidenceSpan(
        span_id="sp-prop",
        source_id="src-prop",
        revision_id="rev-1",
        start_char=start,
        end_char=end,
        exact_quote=quote,
    )
    assert text[span.start_char : span.end_char] == span.exact_quote


# --- QuantityValue & Decimal strictness ---


def test_quantity_value_decimal_precision_and_range() -> None:
    money = QuantityValue(
        raw_text="under ₹50,000.50",
        operator=QuantityOperator.UNDER,
        value=Decimal("50000.50"),
        currency="INR",
    )
    dumped = money.model_dump_json()
    reloaded = QuantityValue.model_validate_json(dumped)
    assert reloaded.value == Decimal("50000.50")
    assert reloaded.currency == "INR"

    ranged = QuantityValue(
        raw_text="3 to 5 pages",
        operator=QuantityOperator.RANGE,
        value="3",
        max_value="5",
        unit="pages",
    )
    assert ranged.value == Decimal("3")
    assert ranged.max_value == Decimal("5")


@pytest.mark.parametrize("bad_val", [True, False, 5.2, "NaN", "Infinity", "abc"])
def test_quantity_value_rejects_bool_float_non_finite(bad_val: object) -> None:
    with pytest.raises(ValidationError):
        QuantityValue(
            raw_text="bad",
            operator=QuantityOperator.EXACT,
            value=bad_val,  # type: ignore[arg-type]
        )


def test_quantity_range_validation_errors() -> None:
    with pytest.raises(ValidationError):
        QuantityValue(raw_text="3 to 5", operator=QuantityOperator.RANGE, value=Decimal("3"))
    with pytest.raises(ValidationError):
        QuantityValue(
            raw_text="5 to 3",
            operator=QuantityOperator.RANGE,
            value=Decimal("5"),
            max_value=Decimal("3"),
        )
    with pytest.raises(ValidationError):
        QuantityValue(
            raw_text="up to 5",
            operator=QuantityOperator.UP_TO,
            value=Decimal("5"),
            max_value=Decimal("6"),
        )


# --- Claims, Assessments, Conflicts, Decisions, Edits ---


def test_claim_and_assessment_separate_confidence_from_confirmation() -> None:
    high_conf_inferred = ClaimAssessment(
        claim_id="clm-1",
        extraction_confidence=0.98,
        confirmation_status=ConfirmationStatus.INFERRED,
        route_used=RouteUsed.DETERMINISTIC,
        verifier_passed=False,
    )
    assert high_conf_inferred.confirmation_status == ConfirmationStatus.INFERRED

    with pytest.raises(ValidationError):
        ClaimAssessment(
            claim_id="clm-1",
            extraction_confidence=0.99,
            confirmation_status=ConfirmationStatus.CONFIRMED,
            verifier_passed=False,
        )

    with pytest.raises(ValidationError):
        ClaimAssessment(
            claim_id="clm-1",
            extraction_confidence=True,  # type: ignore[arg-type]
            confirmation_status=ConfirmationStatus.UNCLEAR,
        )


def test_claim_rejects_self_dependency_and_duplicate_spans() -> None:
    with pytest.raises(ValidationError):
        RequirementClaim(
            claim_id="clm-1",
            source_id="src-001",
            revision_id="rev-1",
            action="build",
            evidence_span_ids=("sp-1", "sp-1"),
        )
    with pytest.raises(ValidationError):
        RequirementClaim(
            claim_id="clm-1",
            source_id="src-001",
            revision_id="rev-1",
            action="build",
            evidence_span_ids=("sp-1",),
            depends_on_claim_ids=("clm-1",),
        )


def test_conflict_record_rules() -> None:
    conflict = ConflictRecord(
        conflict_id="cf-1",
        conflict_type=ConflictType.CORRECTION,
        status=ConflictStatus.RESOLVED_BY_CORRECTION,
        claim_ids=("clm-1", "clm-2"),
        summary="Page count updated from five to seven.",
        winning_claim_id="clm-2",
    )
    assert conflict.winning_claim_id == "clm-2"

    with pytest.raises(ValidationError):
        ConflictRecord(
            conflict_id="cf-bad",
            conflict_type=ConflictType.QUANTITY,
            status=ConflictStatus.UNRESOLVED,
            claim_ids=("clm-1", "clm-2"),
            summary="Cannot set winner on unresolved conflict.",
            winning_claim_id="clm-2",
        )


def test_decision_deliverable_and_edit_provenance_rules() -> None:
    with pytest.raises(ValidationError):
        DecisionRecord(
            decision_id="dec-1",
            field_key="page_names",
            state=DecisionState.MISSING,
            reason="No pages listed.",
        )

    with pytest.raises(ValidationError):
        DeliverableItem(
            deliverable_id="del-1",
            claim_id="clm-1",
            label="Edited task",
            evidence_span_ids=("sp-1",),
            editor_type=EditorType.FREELANCER_EDIT,
            confirmation_status=ItemConfirmation.CLIENT_CONFIRMED,
        )

    with pytest.raises(ValidationError):
        ReviewEdit(
            edit_id="ed-1",
            target_id="del-1",
            old_value="old",
            new_value="new",
            editor_type=EditorType.FREELANCER_EDIT,
            confirmation_status=ItemConfirmation.CLIENT_CONFIRMED,
            source_revision_id="rev-1",
            timestamp=datetime(2027, 1, 1, 12, 0, tzinfo=UTC),
        )


# --- ReviewRequest, ReviewResponse & ErrorResponse ---


def test_review_request_rejects_extra_fields_empty_and_oversized() -> None:
    with pytest.raises(ValidationError):
        ReviewRequest(
            source_id="src-1",
            revision_id="rev-1",
            approved_text="Build a website.",
            unexpected="boom",  # type: ignore[call-arg]
        )
    with pytest.raises(ValidationError):
        ReviewRequest(source_id="src-1", revision_id="rev-1", approved_text="   ")
    with pytest.raises(ValidationError):
        ReviewRequest(
            source_id="src-1",
            revision_id="rev-1",
            approved_text="x" * (MAX_REQUEST_CHARS + 1),
        )

    req = ReviewRequest(
        source_id="src-1",
        revision_id="rev-1",
        approved_text="Launch next Friday.",
        reference_date=date(2027, 1, 1),
    )
    assert ReviewRequest.model_validate_json(req.model_dump_json()) == req


def test_review_response_referential_integrity_and_json_roundtrip() -> None:
    text = "Build up to five pages. No login except staff."
    sp1 = _sample_span(text, "up to five pages", span_id="sp-1")
    sp2 = _sample_span(text, "No login except staff", span_id="sp-2")
    clm1 = _sample_claim(claim_id="clm-1", span_id="sp-1")
    clm2 = RequirementClaim(
        claim_id="clm-2",
        source_id="src-001",
        revision_id="rev-1",
        action="provide login",
        object="login",
        phase=Phase.CURRENT,
        polarity=Polarity.NEGATIVE,
        conditions=(
            ConditionClause(
                condition_type=ConditionType.EXCEPT,
                condition_text="except staff",
                polarity=Polarity.POSITIVE,
                scope="staff",
            ),
        ),
        owner=OwnerType.BUILDER,
        evidence_span_ids=("sp-2",),
    )
    response = ReviewResponse(
        run_id="run-001",
        source_id="src-001",
        source_revision_id="rev-1",
        status=ProcessingStatus.OK,
        evidence_spans=(sp1, sp2),
        claims=(clm1, clm2),
        assessments=(
            ClaimAssessment(
                claim_id="clm-1",
                extraction_confidence=0.95,
                confirmation_status=ConfirmationStatus.CONFIRMED,
                verifier_passed=True,
            ),
            ClaimAssessment(
                claim_id="clm-2",
                extraction_confidence=0.9,
                confirmation_status=ConfirmationStatus.CONFIRMED,
                verifier_passed=True,
            ),
        ),
        decisions=(
            DecisionRecord(
                decision_id="dec-1",
                field_key="page_names",
                state=DecisionState.MISSING,
                reason="Exact page list was not supplied.",
                suggested_question="Which pages should be included within the five-page limit?",
            ),
        ),
        brief=BriefSections(
            project_overview="Website build of up to five pages.",
            confirmed_scope=(
                BriefSectionItem(
                    item_id="bi-1",
                    text="Up to five pages.",
                    confirmation_status=ConfirmationStatus.CONFIRMED,
                    claim_ids=("clm-1",),
                    evidence_span_ids=("sp-1",),
                ),
            ),
            exclusions=(
                BriefSectionItem(
                    item_id="bi-2",
                    text="No public login except staff.",
                    confirmation_status=ConfirmationStatus.CONFIRMED,
                    claim_ids=("clm-2",),
                    evidence_span_ids=("sp-2",),
                ),
            ),
        ),
        deliverables=(
            DeliverableItem(
                deliverable_id="del-1",
                claim_id="clm-1",
                label="Build requested website pages",
                constraints=("up to five pages",),
                evidence_span_ids=("sp-1",),
            ),
        ),
        questions=(
            ClarificationQuestion(
                question_id="q-1",
                text="Which pages should be included within the five-page limit?",
                decision_ids=("dec-1",),
                priority_score=0.85,
                scope_impact=0.9,
                surface_immediately=True,
            ),
        ),
        warnings=(
            ProcessingWarning(
                code=WarningCode.PRIVACY_SCAN_SKIPPED,
                message="Secondary scanner not enabled in this environment.",
            ),
        ),
        processing_metrics=ProcessingMetrics(total_ms=12.5, extracted_claims=2, verified_claims=2),
    )

    reloaded = ReviewResponse.model_validate_json(response.model_dump_json())
    assert reloaded == response


def test_review_response_rejects_client_owned_or_unconfirmed_deliverable() -> None:
    text = "We will send photos."
    sp = _sample_span(text, "We will send photos")
    client_claim = _sample_claim(claim_id="clm-client", span_id="sp-1", owner=OwnerType.CLIENT)
    with pytest.raises(ValidationError):
        ReviewResponse(
            run_id="run-1",
            source_id="src-001",
            source_revision_id="rev-1",
            status=ProcessingStatus.OK,
            evidence_spans=(sp,),
            claims=(client_claim,),
            assessments=(
                ClaimAssessment(
                    claim_id="clm-client",
                    confirmation_status=ConfirmationStatus.CONFIRMED,
                    verifier_passed=True,
                ),
            ),
            deliverables=(
                DeliverableItem(
                    deliverable_id="del-bad",
                    claim_id="clm-client",
                    label="Collect photos",
                    evidence_span_ids=("sp-1",),
                ),
            ),
        )


def test_review_response_rejects_mismatched_revision_and_too_many_immediate_questions() -> None:
    text = "Build a site."
    sp = _sample_span(text, "Build a site", revision_id="rev-stale")
    with pytest.raises(ValidationError):
        ReviewResponse(
            run_id="run-1",
            source_id="src-001",
            source_revision_id="rev-1",
            status=ProcessingStatus.OK,
            evidence_spans=(sp,),
        )

    decisions = tuple(
        DecisionRecord(
            decision_id=f"dec-{i}",
            field_key=f"field_{i}",
            state=DecisionState.MISSING,
            reason="Missing.",
            suggested_question=f"Question {i}?",
        )
        for i in range(4)
    )
    questions = tuple(
        ClarificationQuestion(
            question_id=f"q-{i}",
            text=f"Question {i}?",
            decision_ids=(f"dec-{i}",),
            priority_score=1.0,
            surface_immediately=True,
        )
        for i in range(4)
    )
    with pytest.raises(ValidationError):
        ReviewResponse(
            run_id="run-1",
            source_id="src-001",
            source_revision_id="rev-1",
            status=ProcessingStatus.OK,
            decisions=decisions,
            questions=questions,
        )


def test_error_response_and_json_schema_generation() -> None:
    err = ErrorResponse(
        error_code=ErrorCode.VALIDATION_ERROR,
        message="Request validation failed.",
        correlation_id="req-abc-123",
        retryable=False,
        details=(ErrorFieldDetail(field="approved_text", issue="must not be blank"),),
    )
    assert ErrorResponse.model_validate_json(err.model_dump_json()) == err

    schema = ReviewResponse.model_json_schema()
    assert schema["additionalProperties"] is False
    assert "run_id" in schema["required"]
    assert "source_revision_id" in schema["required"]
