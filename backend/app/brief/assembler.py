"""Deterministic end-to-end ReviewResponse assembler (zero LLM calls)."""

from app.brief.deliverables import build_deliverables
from app.brief.prioritization import DEFAULT_PRIORITY_WEIGHTS, PriorityWeights
from app.brief.questions import build_and_rank_questions
from app.brief.templates import assemble_brief_sections
from app.schemas import (
    ClaimAssessment,
    ConflictRecord,
    ConflictStatus,
    DecisionRecord,
    EvidenceSpan,
    ProcessingMetrics,
    ProcessingStatus,
    ProcessingWarning,
    RequirementClaim,
    ReviewResponse,
)


def assemble_review_response(
    *,
    run_id: str,
    source_id: str,
    source_revision_id: str,
    status: ProcessingStatus,
    evidence_spans: tuple[EvidenceSpan, ...],
    claims: tuple[RequirementClaim, ...],
    assessments: tuple[ClaimAssessment, ...],
    conflicts: tuple[ConflictRecord, ...] = (),
    decisions: tuple[DecisionRecord, ...] = (),
    warnings: tuple[ProcessingWarning, ...] = (),
    processing_metrics: ProcessingMetrics | None = None,
    weights: PriorityWeights = DEFAULT_PRIORITY_WEIGHTS,
    max_immediate_questions: int = 3,
) -> ReviewResponse:
    """Assemble brief, builder checklist, and ranked questions from verified records."""
    superseded_claim_ids = frozenset(
        cid
        for conflict in conflicts
        if conflict.status == ConflictStatus.RESOLVED_BY_CORRECTION
        and conflict.winning_claim_id is not None
        for cid in conflict.claim_ids
        if cid != conflict.winning_claim_id
    )
    brief = assemble_brief_sections(
        claims=claims,
        assessments=assessments,
        evidence_spans=evidence_spans,
        decisions=decisions,
        superseded_claim_ids=superseded_claim_ids,
    )
    deliverables = build_deliverables(
        claims=claims,
        assessments=assessments,
        superseded_claim_ids=superseded_claim_ids,
    )
    questions = build_and_rank_questions(
        claims=claims,
        assessments=assessments,
        evidence_spans=evidence_spans,
        conflicts=conflicts,
        decisions=decisions,
        weights=weights,
        max_immediate=max_immediate_questions,
    )

    base_metrics = processing_metrics or ProcessingMetrics()
    final_metrics = base_metrics.model_copy(
        update={
            "verified_claims": sum(
                1 for item in assessments if item.confirmation_status.value == "confirmed"
            ),
            "downgraded_claims": sum(
                1
                for item in assessments
                if item.confirmation_status.value in {"inferred", "unclear"}
            ),
            "rejected_claims": sum(
                1 for item in assessments if item.confirmation_status.value == "rejected"
            ),
            "questions_generated": len(questions),
        }
    )

    # ReviewResponse Pydantic validators run cross-section referential & gating checks.
    return ReviewResponse(
        run_id=run_id,
        source_id=source_id,
        source_revision_id=source_revision_id,
        status=status,
        evidence_spans=evidence_spans,
        claims=claims,
        assessments=assessments,
        conflicts=conflicts,
        decisions=decisions,
        brief=brief,
        deliverables=deliverables,
        questions=questions,
        warnings=warnings,
        processing_metrics=final_metrics,
    )
