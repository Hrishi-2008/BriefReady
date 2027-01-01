"""Tests for deterministic-first routing, pair caps, and safe optional-model fallbacks."""

from app.decision.router import route_claims
from app.decision.routing_types import (
    ModelCallStatus,
    NLILabel,
    NLIResult,
    RouteOutcome,
    RoutingPolicy,
    SemanticSimilarityResult,
)
from app.nlp.extractor import extract_candidates
from app.nlp.preprocessing import preprocess_text
from app.requirements.normalization import normalize_claims
from app.schemas import ConflictRecord, ConflictStatus, ConflictType, OwnerType, RequirementClaim


def _extract_and_normalize(text: str):
    doc = preprocess_text(source_id="src-r", revision_id="rev-1", text=text)
    extracted = extract_candidates(doc)
    claims = tuple(c.claim for c in extracted.candidates)
    normalized = normalize_claims(claims)
    evidence_map = {sp.span_id: sp.exact_quote for sp in extracted.evidence_spans}
    return extracted.candidates, normalized, evidence_map


def test_routine_explicit_request_uses_zero_model_calls() -> None:
    cands, norm, ev_map = _extract_and_normalize("Build up to five pages. We will send photos.")
    res = route_claims(
        cands,
        norm,
        evidence_text_by_span=ev_map,
        policy=RoutingPolicy(enable_semantic_similarity=False, enable_nli=False),
    )
    assert res.semantic_invocations == 0
    assert res.nli_invocations == 0
    assert res.eligible_llm_claim_ids == ()
    assert res.routing_ms >= 0.0
    assert all(d.outcome == RouteOutcome.DETERMINISTIC_ACCEPTED for d in res.claim_decisions)


def test_vague_timing_routes_unclear_without_calling_llm() -> None:
    cands, norm, ev_map = _extract_and_normalize("Launch ASAP.")
    res = route_claims(
        cands,
        norm,
        evidence_text_by_span=ev_map,
        policy=RoutingPolicy(enable_local_llm=True),
    )
    assert res.claim_decisions[0].outcome == RouteOutcome.UNCLEAR
    assert "vague_timing" in res.claim_decisions[0].reason_codes
    assert res.eligible_llm_claim_ids == ()


def test_ambiguous_reference_routes_to_llm_only_when_enabled() -> None:
    cands, norm, ev_map = _extract_and_normalize("We have a shop and a blog. Leave it out.")
    disabled = route_claims(
        cands,
        norm,
        evidence_text_by_span=ev_map,
        policy=RoutingPolicy(enable_local_llm=False),
    )
    assert disabled.eligible_llm_claim_ids == ()
    assert disabled.claim_decisions[-1].outcome == RouteOutcome.UNCLEAR

    enabled = route_claims(
        cands,
        norm,
        evidence_text_by_span=ev_map,
        policy=RoutingPolicy(enable_local_llm=True),
    )
    assert enabled.eligible_llm_claim_ids == (cands[-1].claim.claim_id,)
    assert enabled.claim_decisions[-1].outcome == RouteOutcome.LOCAL_LLM_INTERPRETATION


def test_unresolved_conflict_prevents_deterministic_accept() -> None:
    cands, norm, ev_map = _extract_and_normalize("Build 5 pages. Build 8 pages.")
    conflict = ConflictRecord(
        conflict_id="cf-1",
        conflict_type=ConflictType.QUANTITY,
        status=ConflictStatus.UNRESOLVED,
        claim_ids=(cands[0].claim.claim_id, cands[1].claim.claim_id),
        summary="5 vs 8 pages.",
    )
    res = route_claims(cands, norm, conflicts=(conflict,), evidence_text_by_span=ev_map)
    assert all(d.outcome == RouteOutcome.UNCLEAR for d in res.claim_decisions)
    assert all("unresolved_conflict" in d.reason_codes for d in res.claim_decisions)


def test_nli_pair_cap_and_advisory_signal() -> None:
    claims = tuple(
        RequirementClaim(
            claim_id=f"c-{i}",
            source_id="src-1",
            revision_id="rev-1",
            actor="builder",
            action=f"action_{i}",
            object="login",
            owner=OwnerType.BUILDER,
            evidence_span_ids=(f"s-{i}",),
        )
        for i in range(4)
    )
    norm = normalize_claims(claims)

    class FakeNLI:
        def classify_pair(self, premise: str, hypothesis: str) -> NLIResult:
            return NLIResult(
                status=ModelCallStatus.OK,
                label=NLILabel.CONTRADICTION,
                score=0.88,
            )

    res = route_claims(
        (),
        norm,
        policy=RoutingPolicy(enable_nli=True, nli_pair_cap=2),
        nli_provider=FakeNLI(),
    )
    assert res.nli_invocations == 2
    assert len(res.pair_decisions) == 2
    assert all(p.outcome == RouteOutcome.NLI_CONFLICT_REVIEW for p in res.pair_decisions)
    assert all(p.nli_label == NLILabel.CONTRADICTION for p in res.pair_decisions)


def test_optional_model_failures_preserve_deterministic_claims() -> None:
    cands, _, ev_map = _extract_and_normalize("Build up to five pages. We will send photos.")
    same_subject_claims = (
        RequirementClaim(
            claim_id="n1",
            source_id="src-r",
            revision_id="rev-1",
            actor="builder",
            action="build",
            object="login",
            owner=OwnerType.BUILDER,
            evidence_span_ids=("s1",),
        ),
        RequirementClaim(
            claim_id="n2",
            source_id="src-r",
            revision_id="rev-1",
            actor="builder",
            action="restrict",
            object="login",
            owner=OwnerType.BUILDER,
            evidence_span_ids=("s2",),
        ),
    )
    norm = normalize_claims(same_subject_claims)

    class TimeoutSemantic:
        def score_pair(self, text_a: str, text_b: str) -> SemanticSimilarityResult:
            raise TimeoutError("timed out")

    class MemoryErrorNLI:
        def classify_pair(self, premise: str, hypothesis: str) -> NLIResult:
            raise MemoryError("oom")

    res = route_claims(
        cands,
        norm,
        evidence_text_by_span=ev_map,
        policy=RoutingPolicy(enable_semantic_similarity=True, enable_nli=True),
        semantic_provider=TimeoutSemantic(),
        nli_provider=MemoryErrorNLI(),
    )
    assert all(d.outcome == RouteOutcome.DETERMINISTIC_ACCEPTED for d in res.claim_decisions)
    assert "embeddings_timeout" in res.warnings
    assert "nli_memory_error" in res.warnings
    assert any(p.model_status == ModelCallStatus.TIMEOUT for p in res.pair_decisions)
    assert any(p.model_status == ModelCallStatus.MEMORY_ERROR for p in res.pair_decisions)
    assert any(p.outcome == RouteOutcome.TECHNICAL_FAILURE for p in res.pair_decisions)


def test_default_unavailable_adapters_report_truthfully() -> None:
    same_subject_claims = (
        RequirementClaim(
            claim_id="n1",
            source_id="src-r",
            revision_id="rev-1",
            actor="builder",
            action="build",
            object="login",
            owner=OwnerType.BUILDER,
            evidence_span_ids=("s1",),
        ),
        RequirementClaim(
            claim_id="n2",
            source_id="src-r",
            revision_id="rev-1",
            actor="builder",
            action="restrict",
            object="login",
            owner=OwnerType.BUILDER,
            evidence_span_ids=("s2",),
        ),
    )
    norm = normalize_claims(same_subject_claims)
    res = route_claims(
        (),
        norm,
        policy=RoutingPolicy(enable_semantic_similarity=True, enable_nli=True),
    )
    assert "semantic_model_unavailable" in res.warnings
    assert "nli_model_unavailable" in res.warnings
    assert all(p.model_status == ModelCallStatus.UNAVAILABLE for p in res.pair_decisions)
