"""Claim-level decision router coordinating rules first and optional specialist inference."""

import time

from app.decision.routing_types import (
    ClaimRouteDecision,
    ModelCallStatus,
    PairRouteDecision,
    RouteOutcome,
    RoutingPolicy,
    RoutingResult,
)
from app.decision.rules import (
    route_claim_deterministically,
    select_nli_candidate_pairs,
    select_semantic_candidate_pairs,
)
from app.models.interfaces import (
    NLIProvider,
    SemanticSimilarityProvider,
    UnavailableNLIProvider,
    UnavailableSemanticSimilarityProvider,
)
from app.nlp.extractor import CandidateExtraction
from app.requirements.models import DuplicateCandidate, NormalizedClaim
from app.schemas import ConflictRecord, ConflictStatus, RouteUsed


def route_claims(
    candidates: tuple[CandidateExtraction, ...],
    normalized_claims: tuple[NormalizedClaim, ...],
    *,
    duplicate_candidates: tuple[DuplicateCandidate, ...] = (),
    conflicts: tuple[ConflictRecord, ...] = (),
    evidence_text_by_span: dict[str, str] | None = None,
    policy: RoutingPolicy | None = None,
    semantic_provider: SemanticSimilarityProvider | None = None,
    nli_provider: NLIProvider | None = None,
) -> RoutingResult:
    """Route claims deterministically first; invoke optional models only on eligible subsets."""
    start = time.perf_counter()
    active_policy = policy or RoutingPolicy()
    evidence_map = evidence_text_by_span or {}

    sem_adapter: SemanticSimilarityProvider = (
        semantic_provider or UnavailableSemanticSimilarityProvider()
    )
    nli_adapter: NLIProvider = nli_provider or UnavailableNLIProvider()

    unresolved_conflict_claim_ids: set[str] = set()
    for conflict in conflicts:
        if conflict.status == ConflictStatus.UNRESOLVED:
            unresolved_conflict_claim_ids.update(conflict.claim_ids)

    claim_decisions: list[ClaimRouteDecision] = []
    eligible_llm_ids: list[str] = []
    warnings: list[str] = []

    for candidate in candidates:
        decision = route_claim_deterministically(
            candidate,
            policy=active_policy,
            unresolved_conflict_claim_ids=unresolved_conflict_claim_ids,
        )
        claim_decisions.append(decision)
        if decision.outcome == RouteOutcome.LOCAL_LLM_INTERPRETATION:
            eligible_llm_ids.append(candidate.claim.claim_id)

    pair_decisions: list[PairRouteDecision] = []
    semantic_invocations = 0
    nli_invocations = 0

    # Optional semantic duplicate candidate review (advisory only — never auto-merges).
    sem_pairs = select_semantic_candidate_pairs(
        normalized_claims,
        lexical_candidates=duplicate_candidates,
        policy=active_policy,
    )
    for a, b in sem_pairs:
        semantic_invocations += 1
        try:
            res = sem_adapter.score_pair(a.matching_text, b.matching_text)
        except MemoryError:
            warnings.append("embeddings_memory_error")
            pair_decisions.append(
                PairRouteDecision(
                    claim_id_a=a.claim.claim_id,
                    claim_id_b=b.claim.claim_id,
                    outcome=RouteOutcome.TECHNICAL_FAILURE,
                    route_used=RouteUsed.FALLBACK_ERROR,
                    reason_codes=("semantic_memory_error",),
                    model_status=ModelCallStatus.MEMORY_ERROR,
                )
            )
            continue
        except TimeoutError:
            warnings.append("embeddings_timeout")
            pair_decisions.append(
                PairRouteDecision(
                    claim_id_a=a.claim.claim_id,
                    claim_id_b=b.claim.claim_id,
                    outcome=RouteOutcome.TECHNICAL_FAILURE,
                    route_used=RouteUsed.FALLBACK_ERROR,
                    reason_codes=("semantic_timeout",),
                    model_status=ModelCallStatus.TIMEOUT,
                )
            )
            continue
        except Exception:
            warnings.append("embeddings_unavailable")
            pair_decisions.append(
                PairRouteDecision(
                    claim_id_a=a.claim.claim_id,
                    claim_id_b=b.claim.claim_id,
                    outcome=RouteOutcome.TECHNICAL_FAILURE,
                    route_used=RouteUsed.FALLBACK_ERROR,
                    reason_codes=("semantic_invalid_output",),
                    model_status=ModelCallStatus.INVALID_OUTPUT,
                )
            )
            continue

        if res.status != ModelCallStatus.OK or res.score is None:
            warnings.append(res.error_code or "embeddings_unavailable")
            pair_decisions.append(
                PairRouteDecision(
                    claim_id_a=a.claim.claim_id,
                    claim_id_b=b.claim.claim_id,
                    outcome=RouteOutcome.TECHNICAL_FAILURE,
                    route_used=RouteUsed.FALLBACK_ERROR,
                    reason_codes=(res.error_code or "semantic_unavailable",),
                    model_status=res.status,
                )
            )
            continue

        if res.score >= active_policy.semantic_duplicate_threshold:
            pair_decisions.append(
                PairRouteDecision(
                    claim_id_a=a.claim.claim_id,
                    claim_id_b=b.claim.claim_id,
                    outcome=RouteOutcome.SEMANTIC_DUPLICATE_REVIEW,
                    route_used=RouteUsed.DETERMINISTIC,
                    reason_codes=("semantic_duplicate_advisory",),
                    advisory_score=res.score,
                    model_status=ModelCallStatus.OK,
                )
            )

    # Optional NLI review on capped same-subject claim pairs (advisory only).
    nli_pairs = select_nli_candidate_pairs(
        normalized_claims,
        conflicts=conflicts,
        policy=active_policy,
    )
    for a, b in nli_pairs:
        nli_invocations += 1
        premise = (
            " ".join(evidence_map.get(sid, "") for sid in a.claim.evidence_span_ids).strip()
            or a.matching_text
        )
        hypothesis = (
            " ".join(evidence_map.get(sid, "") for sid in b.claim.evidence_span_ids).strip()
            or b.matching_text
        )
        try:
            res = nli_adapter.classify_pair(premise, hypothesis)
        except MemoryError:
            warnings.append("nli_memory_error")
            pair_decisions.append(
                PairRouteDecision(
                    claim_id_a=a.claim.claim_id,
                    claim_id_b=b.claim.claim_id,
                    outcome=RouteOutcome.TECHNICAL_FAILURE,
                    route_used=RouteUsed.FALLBACK_ERROR,
                    reason_codes=("nli_memory_error",),
                    model_status=ModelCallStatus.MEMORY_ERROR,
                )
            )
            continue
        except TimeoutError:
            warnings.append("nli_timeout")
            pair_decisions.append(
                PairRouteDecision(
                    claim_id_a=a.claim.claim_id,
                    claim_id_b=b.claim.claim_id,
                    outcome=RouteOutcome.TECHNICAL_FAILURE,
                    route_used=RouteUsed.FALLBACK_ERROR,
                    reason_codes=("nli_timeout",),
                    model_status=ModelCallStatus.TIMEOUT,
                )
            )
            continue
        except Exception:
            warnings.append("nli_invalid_output")
            pair_decisions.append(
                PairRouteDecision(
                    claim_id_a=a.claim.claim_id,
                    claim_id_b=b.claim.claim_id,
                    outcome=RouteOutcome.TECHNICAL_FAILURE,
                    route_used=RouteUsed.FALLBACK_ERROR,
                    reason_codes=("nli_invalid_output",),
                    model_status=ModelCallStatus.INVALID_OUTPUT,
                )
            )
            continue

        if res.status != ModelCallStatus.OK or res.label is None:
            warnings.append(res.error_code or "nli_unavailable")
            pair_decisions.append(
                PairRouteDecision(
                    claim_id_a=a.claim.claim_id,
                    claim_id_b=b.claim.claim_id,
                    outcome=RouteOutcome.TECHNICAL_FAILURE,
                    route_used=RouteUsed.FALLBACK_ERROR,
                    reason_codes=(res.error_code or "nli_unavailable",),
                    model_status=res.status,
                )
            )
            continue

        pair_decisions.append(
            PairRouteDecision(
                claim_id_a=a.claim.claim_id,
                claim_id_b=b.claim.claim_id,
                outcome=RouteOutcome.NLI_CONFLICT_REVIEW,
                route_used=RouteUsed.NLI,
                reason_codes=("nli_advisory_signal",),
                nli_label=res.label,
                advisory_score=res.score,
                model_status=ModelCallStatus.OK,
            )
        )

    elapsed_ms = round((time.perf_counter() - start) * 1000.0, 3)
    return RoutingResult(
        claim_decisions=tuple(claim_decisions),
        pair_decisions=tuple(pair_decisions),
        eligible_llm_claim_ids=tuple(eligible_llm_ids),
        semantic_invocations=semantic_invocations,
        nli_invocations=nli_invocations,
        warnings=tuple(dict.fromkeys(warnings)),
        routing_ms=elapsed_ms,
    )
