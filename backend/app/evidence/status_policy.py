"""Authoritative confirmation status policy (never overridden by model confidence)."""

from app.nlp.patterns.domain_patterns import DURATION_RE
from app.schemas import (
    ClaimAssessment,
    ConfirmationStatus,
    EvidenceSpan,
    Modality,
    Phase,
    RequirementClaim,
    SourceRecord,
)


def decide_confirmation_status(
    *,
    claim: RequirementClaim,
    provenance_valid: bool,
    semantic_failures: tuple[str, ...],
    has_unresolved_conflict: bool,
    has_ambiguous_reference: bool,
    is_vague_timing: bool,
    has_processing_failure: bool = False,
    extra_reason_codes: tuple[str, ...] = (),
) -> tuple[ConfirmationStatus, bool, tuple[str, ...]]:
    """Assign (confirmation_status, verifier_passed, reason_codes) deterministically.

    Extraction confidence, NLI scores, and LLM outputs CANNOT bypass this gate.
    Technical failures yield UNCLEAR (with processing warning handled separately),
    never MISSING.
    """
    reasons: list[str] = list(semantic_failures)
    extra_set = set(extra_reason_codes)

    # 1. Hard rejection on broken provenance or altered constraints/polarity/owner.
    if not provenance_valid or semantic_failures:
        return ConfirmationStatus.REJECTED, False, tuple(dict.fromkeys(reasons))

    # 2. Technical failure -> UNCLEAR (not MISSING, not CONFIRMED).
    if has_processing_failure:
        reasons.append("processing_failure_review")
        return ConfirmationStatus.UNCLEAR, False, tuple(dict.fromkeys(reasons))

    # 3. Unresolved material conflict blocks confirmation.
    if has_unresolved_conflict:
        reasons.append("unresolved_conflict")
        return ConfirmationStatus.UNCLEAR, False, tuple(dict.fromkeys(reasons))

    # 4. Client uncertainty / subjective design direction / vague request stays UNCLEAR.
    if "client_uncertainty" in extra_set:
        reasons.append("client_uncertainty")
        return ConfirmationStatus.UNCLEAR, True, tuple(dict.fromkeys(reasons))
    if "subjective_design_direction" in extra_set:
        reasons.append("subjective_design_direction")
        return ConfirmationStatus.UNCLEAR, True, tuple(dict.fromkeys(reasons))
    if "vague_request" in extra_set:
        reasons.append("vague_request")
        return ConfirmationStatus.UNCLEAR, False, tuple(dict.fromkeys(reasons))

    # 5. Ambiguous reference or vague timing stays UNCLEAR.
    if has_ambiguous_reference:
        reasons.append("ambiguous_reference")
        return ConfirmationStatus.UNCLEAR, False, tuple(dict.fromkeys(reasons))
    if is_vague_timing:
        reasons.append("vague_timing")
        return ConfirmationStatus.UNCLEAR, False, tuple(dict.fromkeys(reasons))

    is_stated_duration = bool(claim.raw_date_text and DURATION_RE.search(claim.raw_date_text))
    if claim.raw_date_text is not None and claim.normalized_date is None and not is_stated_duration:
        reasons.append("date_reference_missing")
        return ConfirmationStatus.UNCLEAR, False, tuple(dict.fromkeys(reasons))

    # 6. Future / optional / preference wording is INFERRED / review item, never confirmed scope.
    #    Exception: a stated duration target ("ideally within 3 weeks") stays CONFIRMED.
    if claim.phase in (Phase.FUTURE, Phase.OPTIONAL) or (
        claim.modality == Modality.PREFER and not is_stated_duration
    ):
        reasons.append("non_committed_scope")
        return ConfirmationStatus.INFERRED, True, tuple(dict.fromkeys(reasons))

    # 7. Conditional wording requires condition review -> UNCLEAR.
    if claim.phase == Phase.CONDITIONAL:
        reasons.append("conditional_scope_review")
        return ConfirmationStatus.UNCLEAR, True, tuple(dict.fromkeys(reasons))

    # 8. Unspecified action or low semantic content stays UNCLEAR.
    if claim.action == "unspecified" or (claim.action == "specify" and claim.object is None):
        reasons.append("insufficient_claim_meaning")
        return ConfirmationStatus.UNCLEAR, False, tuple(dict.fromkeys(reasons))

    # 9. Full explicit evidence verified and no blocking issues -> CONFIRMED.
    reasons.append("evidence_verified")
    return ConfirmationStatus.CONFIRMED, True, tuple(dict.fromkeys(reasons))


def compute_confirmed_evidence_coverage(
    *,
    source: SourceRecord,
    claims: tuple[RequirementClaim, ...],
    assessments: tuple[ClaimAssessment, ...],
    span_map: dict[str, EvidenceSpan],
) -> float:
    """Return fraction of CONFIRMED claims backed by >=1 valid active-revision span."""
    claim_map = {claim.claim_id: claim for claim in claims}
    confirmed = [a for a in assessments if a.confirmation_status == ConfirmationStatus.CONFIRMED]
    if not confirmed:
        return 1.0

    valid_count = 0
    for assessment in confirmed:
        claim = claim_map.get(assessment.claim_id)
        if claim is None or not claim.evidence_span_ids:
            continue
        has_valid_span = any(
            (span := span_map.get(sid)) is not None and span.matches_source(source)
            for sid in claim.evidence_span_ids
        )
        if has_valid_span:
            valid_count += 1

    return valid_count / len(confirmed)
