"""Deterministic routing rules deciding whether a claim needs optional model review."""

from app.decision.routing_types import ClaimRouteDecision, RouteOutcome, RoutingPolicy
from app.nlp.extractor import CandidateExtraction
from app.requirements.models import DuplicateCandidate, NormalizedClaim
from app.schemas import ConflictRecord, ConflictStatus, Modality, Phase, RouteUsed


def route_claim_deterministically(
    candidate: CandidateExtraction,
    *,
    policy: RoutingPolicy,
    unresolved_conflict_claim_ids: set[str],
) -> ClaimRouteDecision:
    """Classify one candidate claim strictly via deterministic rules first."""
    claim = candidate.claim
    reasons = list(candidate.reason_codes)

    # 1. Vague timing (e.g., "ASAP", "quickly") lacks a calendar date — no LLM needed.
    if candidate.is_vague_timing:
        if "vague_timing" not in reasons:
            reasons.append("vague_timing")
        return ClaimRouteDecision(
            claim_id=claim.claim_id,
            outcome=RouteOutcome.UNCLEAR,
            route_used=RouteUsed.UNANSWERED,
            reason_codes=tuple(reasons),
            advisory_note="Timing phrase is vague; ask for a concrete target date.",
        )

    # 2. Ambiguous reference (e.g., "Leave it out." with 0 or >=2 antecedents).
    if candidate.has_ambiguous_reference:
        if "ambiguous_reference" not in reasons:
            reasons.append("ambiguous_reference")
        if policy.enable_local_llm:
            return ClaimRouteDecision(
                claim_id=claim.claim_id,
                outcome=RouteOutcome.LOCAL_LLM_INTERPRETATION,
                route_used=RouteUsed.LOCAL_LLM,
                reason_codes=tuple(reasons),
                advisory_note="Eligible for bounded single-batch local clause interpretation.",
            )
        return ClaimRouteDecision(
            claim_id=claim.claim_id,
            outcome=RouteOutcome.UNCLEAR,
            route_used=RouteUsed.UNANSWERED,
            reason_codes=tuple(reasons),
            advisory_note="Reference is ambiguous; local LLM disabled or unavailable.",
        )

    # 3. Unresolved material conflict stays flagged for review (never auto-accepted).
    if claim.claim_id in unresolved_conflict_claim_ids:
        reasons.append("unresolved_conflict")
        return ClaimRouteDecision(
            claim_id=claim.claim_id,
            outcome=RouteOutcome.UNCLEAR,
            route_used=RouteUsed.DETERMINISTIC,
            reason_codes=tuple(dict.fromkeys(reasons)),
            advisory_note="Claim participates in an unresolved conflict.",
        )

    # 4. Conditional, future, optional, or preference wording stays deterministically non-final.
    if claim.phase in (Phase.FUTURE, Phase.OPTIONAL, Phase.CONDITIONAL):
        return ClaimRouteDecision(
            claim_id=claim.claim_id,
            outcome=RouteOutcome.DETERMINISTIC_ACCEPTED,
            route_used=RouteUsed.DETERMINISTIC,
            reason_codes=tuple(dict.fromkeys(reasons or ["non_current_phase"])),
        )
    if claim.modality == Modality.PREFER:
        return ClaimRouteDecision(
            claim_id=claim.claim_id,
            outcome=RouteOutcome.DETERMINISTIC_ACCEPTED,
            route_used=RouteUsed.DETERMINISTIC,
            reason_codes=tuple(dict.fromkeys(reasons or ["preference_wording"])),
        )

    # 5. Low-content or unspecified actions cannot be resolved cleanly by rules.
    if claim.action in {"unspecified", "specify"} and claim.object is None:
        reasons.append("low_semantic_content")
        return ClaimRouteDecision(
            claim_id=claim.claim_id,
            outcome=RouteOutcome.UNCLEAR,
            route_used=RouteUsed.UNANSWERED,
            reason_codes=tuple(dict.fromkeys(reasons)),
        )

    # 6. Clear explicit wording -> deterministic route (zero model calls).
    return ClaimRouteDecision(
        claim_id=claim.claim_id,
        outcome=RouteOutcome.DETERMINISTIC_ACCEPTED,
        route_used=RouteUsed.DETERMINISTIC,
        reason_codes=tuple(dict.fromkeys(reasons or ["explicit_deterministic"])),
    )


def select_nli_candidate_pairs(
    normalized_claims: tuple[NormalizedClaim, ...],
    *,
    conflicts: tuple[ConflictRecord, ...],
    policy: RoutingPolicy,
) -> tuple[tuple[NormalizedClaim, NormalizedClaim], ...]:
    """Select same-subject non-deterministic-conflict pairs eligible for optional NLI review."""
    if not policy.enable_nli or policy.nli_pair_cap <= 0:
        return ()

    already_flagged: set[frozenset[str]] = {
        frozenset(cf.claim_ids) for cf in conflicts if cf.status == ConflictStatus.UNRESOLVED
    }

    selected: list[tuple[NormalizedClaim, NormalizedClaim]] = []
    for i in range(len(normalized_claims)):
        for j in range(i + 1, len(normalized_claims)):
            a, b = normalized_claims[i], normalized_claims[j]
            if not a.subject_key or a.subject_key != b.subject_key:
                continue
            if a.claim.owner != b.claim.owner:
                continue
            if frozenset((a.claim.claim_id, b.claim.claim_id)) in already_flagged:
                continue
            if a.deterministic_merge_key == b.deterministic_merge_key:
                continue
            selected.append((a, b))
            if len(selected) >= policy.nli_pair_cap:
                return tuple(selected)
    return tuple(selected)


def select_semantic_candidate_pairs(
    normalized_claims: tuple[NormalizedClaim, ...],
    *,
    lexical_candidates: tuple[DuplicateCandidate, ...],
    policy: RoutingPolicy,
) -> tuple[tuple[NormalizedClaim, NormalizedClaim], ...]:
    """Select pairs missed by lexical matching for optional semantic similarity review."""
    if not policy.enable_semantic_similarity or policy.semantic_pair_cap <= 0:
        return ()

    already_paired = {frozenset((cand.claim_id_a, cand.claim_id_b)) for cand in lexical_candidates}
    selected: list[tuple[NormalizedClaim, NormalizedClaim]] = []
    for i in range(len(normalized_claims)):
        for j in range(i + 1, len(normalized_claims)):
            a, b = normalized_claims[i], normalized_claims[j]
            if not a.matching_text or not b.matching_text:
                continue
            if a.claim.owner != b.claim.owner or a.claim.phase != b.claim.phase:
                continue
            if frozenset((a.claim.claim_id, b.claim.claim_id)) in already_paired:
                continue
            selected.append((a, b))
            if len(selected) >= policy.semantic_pair_cap:
                return tuple(selected)
    return tuple(selected)
