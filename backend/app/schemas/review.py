"""API request, response, brief assembly, metrics, and typed error contracts."""

from datetime import date

from pydantic import Field, model_validator

from app.schemas.claims import ClaimAssessment, ConflictRecord, RequirementClaim
from app.schemas.decisions import (
    ClarificationQuestion,
    DecisionRecord,
    DeliverableItem,
)
from app.schemas.enums import (
    ConfirmationStatus,
    ErrorCode,
    OwnerType,
    Phase,
    Polarity,
    ProcessingStatus,
    WarningCode,
)
from app.schemas.source import (
    MAX_REQUEST_CHARS,
    ContractBase,
    EvidenceSpan,
    LanguageTag,
    MaskingSpan,
    SafeId,
    _validate_non_overlapping_spans,
)


class ReviewRequest(ContractBase):
    """Strict request payload accepted by POST /api/v1/reviews."""

    source_id: SafeId
    revision_id: SafeId
    approved_text: str = Field(min_length=1, max_length=MAX_REQUEST_CHARS)
    language: LanguageTag = "en"
    reference_date: date | None = None
    masking_spans: tuple[MaskingSpan, ...] = Field(default=(), max_length=200)

    @model_validator(mode="after")
    def validate_request(self) -> "ReviewRequest":
        if not self.approved_text.strip():
            raise ValueError("approved_text must not be blank or whitespace-only.")
        _validate_non_overlapping_spans(self.masking_spans, len(self.approved_text))
        return self


class BriefSectionItem(ContractBase):
    """Traceable line item inside a deterministic brief section."""

    item_id: SafeId
    text: str = Field(min_length=1, max_length=2_000)
    confirmation_status: ConfirmationStatus
    claim_ids: tuple[SafeId, ...] = Field(default=(), max_length=20)
    decision_ids: tuple[SafeId, ...] = Field(default=(), max_length=20)
    evidence_span_ids: tuple[SafeId, ...] = Field(default=(), max_length=50)
    open_details: tuple[str, ...] = Field(default=(), max_length=20)
    builder_note: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_confirmed_has_evidence(self) -> "BriefSectionItem":
        if self.confirmation_status == ConfirmationStatus.CONFIRMED and not self.evidence_span_ids:
            raise ValueError("Confirmed brief items must include at least one evidence_span_id.")
        return self


class BriefSections(ContractBase):
    """Deterministic brief sections assembled from verified structured records."""

    project_overview: str = Field(default="", max_length=2_000)
    confirmed_scope: tuple[BriefSectionItem, ...] = ()
    constraints: tuple[BriefSectionItem, ...] = ()
    assumptions_for_review: tuple[BriefSectionItem, ...] = ()
    client_responsibilities: tuple[BriefSectionItem, ...] = ()
    exclusions: tuple[BriefSectionItem, ...] = ()
    unclear: tuple[BriefSectionItem, ...] = ()
    missing: tuple[BriefSectionItem, ...] = ()
    open_decisions: tuple[BriefSectionItem, ...] = ()
    before_work_starts: tuple[BriefSectionItem, ...] = ()
    no_request_found: bool = False


class ProcessingWarning(ContractBase):
    """Non-fatal system warning (never conflated with client Missing/Unclear states)."""

    code: WarningCode
    message: str = Field(min_length=1, max_length=500)
    affected_claim_ids: tuple[SafeId, ...] = Field(default=(), max_length=100)


class ProcessingMetrics(ContractBase):
    """Privacy-safe aggregate timings and invocation counts (no raw request content)."""

    total_ms: float = Field(default=0.0, ge=0.0)
    stage_timings_ms: dict[str, float] = Field(default_factory=dict)
    extracted_claims: int = Field(default=0, ge=0)
    duplicate_candidates: int = Field(default=0, ge=0)
    conflict_pairs: int = Field(default=0, ge=0)
    verified_claims: int = Field(default=0, ge=0)
    downgraded_claims: int = Field(default=0, ge=0)
    rejected_claims: int = Field(default=0, ge=0)
    questions_generated: int = Field(default=0, ge=0)
    nli_invocations: int = Field(default=0, ge=0)
    llm_invocations: int = Field(default=0, ge=0)
    llm_input_tokens: int = Field(default=0, ge=0)
    llm_output_tokens: int = Field(default=0, ge=0)


class ReviewResponse(ContractBase):
    """Versioned, referentially verified response payload returned by the review API."""

    run_id: SafeId
    source_id: SafeId
    source_revision_id: SafeId
    status: ProcessingStatus
    evidence_spans: tuple[EvidenceSpan, ...] = ()
    claims: tuple[RequirementClaim, ...] = ()
    assessments: tuple[ClaimAssessment, ...] = ()
    conflicts: tuple[ConflictRecord, ...] = ()
    decisions: tuple[DecisionRecord, ...] = ()
    brief: BriefSections = Field(default_factory=BriefSections)
    deliverables: tuple[DeliverableItem, ...] = ()
    questions: tuple[ClarificationQuestion, ...] = ()
    warnings: tuple[ProcessingWarning, ...] = ()
    processing_metrics: ProcessingMetrics = Field(default_factory=ProcessingMetrics)

    @model_validator(mode="after")
    def validate_referential_integrity(self) -> "ReviewResponse":
        """Ensure IDs, revisions, evidence coverage, and deliverable gating stay consistent."""
        span_map = {span.span_id: span for span in self.evidence_spans}
        if len(span_map) != len(self.evidence_spans):
            raise ValueError("Duplicate span_id found in evidence_spans.")
        for span in self.evidence_spans:
            if span.source_id != self.source_id or span.revision_id != self.source_revision_id:
                raise ValueError(
                    f"EvidenceSpan {span.span_id} does not match active source/revision."
                )

        claim_map = {claim.claim_id: claim for claim in self.claims}
        if len(claim_map) != len(self.claims):
            raise ValueError("Duplicate claim_id found in claims.")
        for claim in self.claims:
            if claim.source_id != self.source_id or claim.revision_id != self.source_revision_id:
                raise ValueError(f"Claim {claim.claim_id} does not match active source/revision.")
            missing_spans = set(claim.evidence_span_ids) - span_map.keys()
            if missing_spans:
                raise ValueError(
                    f"Claim {claim.claim_id} references unknown evidence spans: "
                    f"{sorted(missing_spans)}."
                )

        assessment_map = {item.claim_id: item for item in self.assessments}
        if len(assessment_map) != len(self.assessments):
            raise ValueError("Duplicate assessment claim_id found in assessments.")
        for claim_id in assessment_map:
            if claim_id not in claim_map:
                raise ValueError(f"Assessment references unknown claim_id: {claim_id}.")

        conflict_ids = {conflict.conflict_id for conflict in self.conflicts}
        if len(conflict_ids) != len(self.conflicts):
            raise ValueError("Duplicate conflict_id found in conflicts.")
        for conflict in self.conflicts:
            unknown_claims = set(conflict.claim_ids) - claim_map.keys()
            if unknown_claims:
                raise ValueError(
                    f"Conflict {conflict.conflict_id} references unknown claims: "
                    f"{sorted(unknown_claims)}."
                )

        decision_ids = {decision.decision_id for decision in self.decisions}
        if len(decision_ids) != len(self.decisions):
            raise ValueError("Duplicate decision_id found in decisions.")

        for deliverable in self.deliverables:
            claim = claim_map.get(deliverable.claim_id)
            if claim is None:
                raise ValueError(
                    f"Deliverable {deliverable.deliverable_id} references unknown "
                    f"claim_id: {deliverable.claim_id}."
                )
            assessment = assessment_map.get(deliverable.claim_id)
            if assessment is None or assessment.confirmation_status != ConfirmationStatus.CONFIRMED:
                raise ValueError(
                    f"Deliverable {deliverable.deliverable_id} must reference a confirmed claim."
                )
            if (
                claim.owner != OwnerType.BUILDER
                or claim.phase != Phase.CURRENT
                or claim.polarity != Polarity.POSITIVE
            ):
                raise ValueError(
                    f"Deliverable {deliverable.deliverable_id} must come from a current, "
                    "positive, builder-owned claim."
                )
            missing_deliv_spans = set(deliverable.evidence_span_ids) - span_map.keys()
            if missing_deliv_spans:
                raise ValueError(
                    f"Deliverable {deliverable.deliverable_id} references unknown spans: "
                    f"{sorted(missing_deliv_spans)}."
                )

        for item in self.brief.confirmed_scope:
            if item.confirmation_status != ConfirmationStatus.CONFIRMED:
                raise ValueError(
                    f"confirmed_scope item {item.item_id} must have confirmation_status=confirmed."
                )

        for item in self.brief.assumptions_for_review:
            if item.confirmation_status == ConfirmationStatus.CONFIRMED:
                raise ValueError(
                    f"assumptions_for_review item {item.item_id} must not be marked confirmed."
                )

        for section_items in (
            self.brief.confirmed_scope,
            self.brief.constraints,
            self.brief.assumptions_for_review,
            self.brief.client_responsibilities,
            self.brief.exclusions,
            self.brief.unclear,
            self.brief.missing,
            self.brief.open_decisions,
            self.brief.before_work_starts,
        ):
            for item in section_items:
                unknown_item_spans = set(item.evidence_span_ids) - span_map.keys()
                if unknown_item_spans:
                    raise ValueError(
                        f"Brief item {item.item_id} references unknown spans: "
                        f"{sorted(unknown_item_spans)}."
                    )

        for question in self.questions:
            if set(question.decision_ids) - decision_ids:
                raise ValueError(f"Question {question.question_id} references unknown decision_id.")
            if set(question.conflict_ids) - conflict_ids:
                raise ValueError(f"Question {question.question_id} references unknown conflict_id.")
            if set(question.claim_ids) - claim_map.keys():
                raise ValueError(f"Question {question.question_id} references unknown claim_id.")

        immediate_count = sum(1 for question in self.questions if question.surface_immediately)
        if immediate_count > 3:
            raise ValueError("At most 3 questions may be marked surface_immediately=True.")

        return self


class ErrorFieldDetail(ContractBase):
    """Field-level validation error entry (omits raw user input values)."""

    field: str = Field(min_length=1, max_length=200)
    issue: str = Field(min_length=1, max_length=500)


class ErrorResponse(ContractBase):
    """Typed error envelope returned for 4xx/5xx API failures."""

    error_code: ErrorCode
    message: str = Field(min_length=1, max_length=500)
    correlation_id: SafeId
    retryable: bool = False
    details: tuple[ErrorFieldDetail, ...] = Field(default=(), max_length=50)
