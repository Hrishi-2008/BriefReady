"""Golden tests for deterministic brief, deliverables, and ranked question assembly."""

from datetime import UTC, datetime

from app.brief.assembler import assemble_review_response
from app.evidence.verifier import VerificationCandidate, verify_claims_independently
from app.nlp.extractor import extract_candidates
from app.nlp.preprocessing import preprocess_text
from app.requirements.conflict_detection import detect_conflicts
from app.requirements.missing_decisions import detect_missing_decisions, load_all_checklists
from app.requirements.normalization import normalize_claims
from app.schemas import (
    ConfirmationStatus,
    OwnerType,
    ProcessingStatus,
    ReviewResponse,
    SourceRecord,
)

CHECKLISTS = load_all_checklists()


def _run_deterministic_assembly(text: str) -> ReviewResponse:
    source = SourceRecord(
        source_id="src-asm",
        revision_id="rev-1",
        original_text=text,
        approved_text=text,
        created_at=datetime(2027, 1, 1, 12, 0, tzinfo=UTC),
    )
    preprocessed = preprocess_text(
        source_id=source.source_id, revision_id=source.revision_id, text=text
    )
    extracted = extract_candidates(preprocessed)
    claims = tuple(cand.claim for cand in extracted.candidates)
    evidence_map = {span.span_id: span.exact_quote for span in extracted.evidence_spans}

    normalized = normalize_claims(claims)
    conflicts = detect_conflicts(normalized, evidence_text_by_span=evidence_map)
    _, decisions = detect_missing_decisions(
        text, claims, CHECKLISTS, evidence_text_by_span=evidence_map
    )

    verification_inputs = tuple(
        VerificationCandidate(
            claim=cand.claim,
            extraction_confidence=cand.extraction_confidence,
            has_ambiguous_reference=cand.has_ambiguous_reference,
            is_vague_timing=cand.is_vague_timing,
        )
        for cand in extracted.candidates
    )
    verified = verify_claims_independently(
        source=source,
        candidates=verification_inputs,
        evidence_spans=extracted.evidence_spans,
        conflicts=conflicts,
    )

    return assemble_review_response(
        run_id="run-golden",
        source_id=source.source_id,
        source_revision_id=source.revision_id,
        status=ProcessingStatus.OK,
        evidence_spans=extracted.evidence_spans,
        claims=claims,
        assessments=verified.assessments,
        conflicts=conflicts,
        decisions=decisions,
    )


def test_combined_demo_scenario_outputs_are_grounded_and_separated() -> None:
    text = (
        "Build up to five pages. We have a shop. Leave it out. "
        "Launch ASAP. We will send the photos."
    )
    resp = _run_deterministic_assembly(text)
    resp_again = _run_deterministic_assembly(text)
    assert resp.model_dump_json() == resp_again.model_dump_json()

    # Deliverables contain ONLY builder-owned confirmed current tasks with constraints attached.
    assert len(resp.deliverables) == 1
    assert "up to five pages" in resp.deliverables[0].constraints
    assert resp.deliverables[0].claim_id in {c.claim_id for c in resp.claims}

    # Client-owned photo input stays strictly in client_responsibilities, NEVER deliverables.
    assert any("photos" in item.text.lower() for item in resp.brief.client_responsibilities)
    assert not any("photo" in d.label.lower() for d in resp.deliverables)

    # Exclusion stays in exclusions, NOT deliverables.
    assert any("leave it out" in item.text.lower() for item in resp.brief.exclusions)

    # Immediate questions capped at 3 and no duplicate launch-date question.
    immediate = [q for q in resp.questions if q.surface_immediately]
    assert 1 <= len(immediate) <= 3
    date_questions = [q for q in resp.questions if "target calendar date" in q.text.lower()]
    assert len(date_questions) == 1
    assert not any("payment" in q.text.lower() for q in resp.questions)


def test_constraints_exceptions_and_future_items_placed_correctly() -> None:
    text = (
        "Build up to five pages. Budget is under INR 50,000. "
        "No login except for staff. Add analytics in phase 2."
    )
    resp = _run_deterministic_assembly(text)

    # Exception phrase stays in exclusions (negative polarity), never builder deliverable.
    assert any("except for staff" in item.text.lower() for item in resp.brief.exclusions)
    assert not any("login" in d.label.lower() for d in resp.deliverables)

    # Future phase stays in assumptions_for_review, never confirmed_scope or deliverables.
    assert any("phase 2" in item.text.lower() for item in resp.brief.assumptions_for_review)
    assert all(
        item.confirmation_status == ConfirmationStatus.INFERRED
        for item in resp.brief.assumptions_for_review
    )
    assert not any("analytics" in d.label.lower() for d in resp.deliverables)

    # Budget constraint belongs in Constraints (per Correction Spec D8), never deliverables.
    combined_constraints = " ".join(i.text for i in resp.brief.constraints)
    assert "INR 50,000" in combined_constraints
    assert not any("50,000" in d.label for d in resp.deliverables)

    # Every deliverable points to a confirmed builder-owned claim.
    claim_map = {c.claim_id: c for c in resp.claims}
    assessment_map = {a.claim_id: a for a in resp.assessments}
    for d in resp.deliverables:
        assert claim_map[d.claim_id].owner == OwnerType.BUILDER
        assert assessment_map[d.claim_id].confirmation_status == ConfirmationStatus.CONFIRMED


def test_zero_open_questions_allowed_and_blocking_conflicts_rank_first() -> None:
    # Complete request naming pages, features, content owner, date, budget, acceptance.
    complete_text = (
        "Build Home, About, and Contact pages with a contact form. "
        "We will provide the photos and copy. Target launch 2027-03-01. "
        "Budget under INR 50,000. Definition of done is client sign-off approval."
    )
    complete_resp = _run_deterministic_assembly(complete_text)
    assert complete_resp.questions == ()

    # Conflicting request puts blocking conflict first.
    conflict_text = "Build up to five pages. Need at least 8 pages."
    conflict_resp = _run_deterministic_assembly(conflict_text)
    assert len(conflict_resp.questions) >= 1
    assert conflict_resp.questions[0].is_blocking_conflict is True
    assert conflict_resp.questions[0].surface_immediately is True
