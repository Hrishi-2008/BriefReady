"""End-to-end deterministic-first BriefReady review pipeline orchestrator."""

from datetime import date

from app.brief.assembler import assemble_review_response
from app.decision.router import route_claims
from app.decision.routing_types import RouteOutcome, RoutingPolicy
from app.evidence.status_policy import compute_confirmed_evidence_coverage
from app.evidence.verifier import VerificationCandidate, verify_claims_independently
from app.llm.clause_interpreter import interpret_clauses_batch
from app.llm.local_runtime import OllamaLocalRuntime
from app.models.interfaces import NLIProvider, SemanticSimilarityProvider
from app.nlp.extractor import extract_candidates
from app.nlp.patterns.domain_patterns import DURATION_RE
from app.nlp.preprocessing import ParserFn, preprocess_source
from app.observability.metrics import MetricsCollector
from app.requirements.conflict_detection import detect_conflicts
from app.requirements.dependency_analysis import build_dependency_map
from app.requirements.duplicate_detection import (
    merge_safe_duplicates,
    propose_duplicate_candidates,
)
from app.requirements.missing_decisions import detect_missing_decisions, load_all_checklists
from app.requirements.models import ChecklistDefinition
from app.requirements.normalization import normalize_claims
from app.schemas import (
    ConfirmationStatus,
    ProcessingStatus,
    ProcessingWarning,
    ReviewResponse,
    RouteUsed,
    SourceRecord,
    WarningCode,
)


class PipelinePreprocessingError(RuntimeError):
    """Raised when single-pass linguistic preprocessing fails (never returns fake empty brief)."""


class EvidenceCoverageError(RuntimeError):
    """Raised if an internal invariant violation ever leaves a confirmed claim unsupported."""


def run_review_pipeline(
    *,
    run_id: str,
    source: SourceRecord,
    reference_date: date | None = None,
    initial_warnings: tuple[ProcessingWarning, ...] = (),
    initial_status: ProcessingStatus = ProcessingStatus.OK,
    checklists: dict[str, ChecklistDefinition] | None = None,
    routing_policy: RoutingPolicy | None = None,
    semantic_provider: SemanticSimilarityProvider | None = None,
    nli_provider: NLIProvider | None = None,
    ollama_runtime: OllamaLocalRuntime | None = None,
    parser: ParserFn | None = None,
    metrics: MetricsCollector | None = None,
) -> ReviewResponse:
    """Execute the complete ordered BriefReady pipeline over one immutable SourceRecord.

    Order:
      1. Single spaCy parse & Unicode source index
      2. Candidate extraction (reuses parsed Doc)
      3. Normalization & requirement intelligence (duplicates, conflicts, YAML gaps, deps)
      4. Claim-level decision routing (rules first; optional NLI/semantic/LLM)
      5. Independent evidence verification & 100% coverage invariant
      6. Deterministic brief, deliverables checklist, and ranked question assembly
      7. Schema-validated ReviewResponse
    """
    collector = metrics or MetricsCollector()
    warnings: list[ProcessingWarning] = list(initial_warnings)
    processing_status = initial_status
    active_policy = routing_policy or RoutingPolicy()
    loaded_checklists = checklists if checklists is not None else load_all_checklists()

    # Stage 1: Single linguistic parse + immutable source index.
    try:
        with collector.stage("preprocess"):
            preprocessed = preprocess_source(source, parser=parser)
    except Exception as exc:
        raise PipelinePreprocessingError(f"NLP preprocessing failed: {type(exc).__name__}") from exc

    # Stage 2: Candidate extraction reusing the single parsed Doc.
    with collector.stage("extract"):
        extracted = extract_candidates(preprocessed, reference_date=reference_date)
    collector.extracted_claims = len(extracted.candidates)

    claims = tuple(cand.claim for cand in extracted.candidates)
    evidence_spans = extracted.evidence_spans
    span_map = {span.span_id: span for span in evidence_spans}
    evidence_text_by_span = {span.span_id: span.exact_quote for span in evidence_spans}

    # Stage 3: Normalization and requirement intelligence.
    with collector.stage("requirement_intelligence"):
        normalized = normalize_claims(claims)
        dup_candidates = propose_duplicate_candidates(
            normalized,
            similarity_threshold=active_policy.lexical_duplicate_threshold,
        )
        merged_claims = merge_safe_duplicates(normalized, dup_candidates)
        # Re-normalize only if safe merges collapsed claims so conflicts track active claim IDs.
        active_normalized = (
            normalize_claims(merged_claims) if len(merged_claims) != len(claims) else normalized
        )
        conflicts = detect_conflicts(
            active_normalized,
            evidence_text_by_span=evidence_text_by_span,
        )
        _, missing_decisions = detect_missing_decisions(
            source.approved_text,
            merged_claims,
            loaded_checklists,
            evidence_text_by_span=evidence_text_by_span,
        )
        # Dependency map validates ownership/explicit prerequisites (no invented work).
        _ = build_dependency_map(
            merged_claims,
            evidence_text_by_span=evidence_text_by_span,
        )

    collector.duplicate_candidates = len(dup_candidates)
    collector.conflict_pairs = len(conflicts)

    # Keep candidate extraction metadata aligned with merged claim IDs.
    cand_by_id = {cand.claim.claim_id: cand for cand in extracted.candidates}

    # Stage 4: Claim-level decision routing (deterministic first).
    with collector.stage("route"):
        active_candidates = tuple(
            cand_by_id[claim.claim_id] for claim in merged_claims if claim.claim_id in cand_by_id
        )
        routing = route_claims(
            active_candidates,
            active_normalized,
            duplicate_candidates=dup_candidates,
            conflicts=conflicts,
            evidence_text_by_span=evidence_text_by_span,
            policy=active_policy,
            semantic_provider=semantic_provider,
            nli_provider=nli_provider,
        )
    collector.nli_invocations = routing.nli_invocations

    route_by_claim = {item.claim_id: item for item in routing.claim_decisions}
    for warn_code in routing.warnings:
        mapped = _map_routing_warning(warn_code)
        warnings.append(
            ProcessingWarning(
                code=mapped,
                message=f"Optional inference reported: {warn_code}.",
            )
        )
        processing_status = ProcessingStatus.PARTIAL

    # Stage 4b: Bounded single-batch local LLM call ONLY when eligible AND enabled.
    llm_failed_claim_ids: set[str] = set()
    if active_policy.enable_local_llm and routing.eligible_llm_claim_ids and ollama_runtime:
        with collector.stage("local_llm"):
            llm_res = interpret_clauses_batch(
                eligible_claim_ids=routing.eligible_llm_claim_ids,
                claims=merged_claims,
                source_index=preprocessed.source_index,
                runtime=ollama_runtime,
                conflicts=conflicts,
            )
        collector.llm_invocations = llm_res.llm_invocations
        collector.llm_input_tokens = llm_res.input_tokens
        collector.llm_output_tokens = llm_res.output_tokens
        if llm_res.warning_code is not None:
            processing_status = ProcessingStatus.PARTIAL
            warnings.append(
                ProcessingWarning(
                    code=llm_res.warning_code,
                    message=llm_res.warning_message
                    or "Local LLM unavailable; affected claims remain Unclear.",
                    affected_claim_ids=routing.eligible_llm_claim_ids,
                )
            )
            llm_failed_claim_ids = {
                outcome.claim_id
                for outcome in llm_res.outcomes
                if outcome.rejection_reason is not None
            }

    # Stage 5: Independent evidence verification gate.
    with collector.stage("verify"):
        verification_inputs: list[VerificationCandidate] = []
        for claim in merged_claims:
            cand = cand_by_id.get(claim.claim_id)
            route_dec = route_by_claim.get(claim.claim_id)
            verification_inputs.append(
                VerificationCandidate(
                    claim=claim,
                    extraction_confidence=cand.extraction_confidence if cand else None,
                    route_used=route_dec.route_used if route_dec else RouteUsed.DETERMINISTIC,
                    has_ambiguous_reference=cand.has_ambiguous_reference if cand else False,
                    is_vague_timing=cand.is_vague_timing if cand else False,
                    extra_reason_codes=cand.reason_codes if cand else (),
                    has_processing_failure=(
                        claim.claim_id in llm_failed_claim_ids
                        or (
                            route_dec is not None
                            and route_dec.outcome == RouteOutcome.TECHNICAL_FAILURE
                        )
                    ),
                )
            )
        verified = verify_claims_independently(
            source=source,
            candidates=tuple(verification_inputs),
            evidence_spans=evidence_spans,
            conflicts=conflicts,
        )

    coverage = compute_confirmed_evidence_coverage(
        source=source,
        claims=merged_claims,
        assessments=verified.assessments,
        span_map=span_map,
    )
    if coverage < 1.0:
        raise EvidenceCoverageError(
            f"Confirmed evidence coverage invariant failed ({coverage:.2f} < 1.00)."
        )

    if verified.rejected_claim_ids:
        warnings.append(
            ProcessingWarning(
                code=WarningCode.EVIDENCE_DOWNGRADE,
                message=(
                    f"{len(verified.rejected_claim_ids)} candidate claim(s) failed independent "
                    "evidence verification and were excluded from confirmed scope."
                ),
                affected_claim_ids=verified.rejected_claim_ids,
            )
        )

    # Check if any calendar-relative non-vague date lacks an explicit reference_date.
    has_unresolved_relative_date = any(
        d.raw_text
        and not d.is_vague
        and d.normalized_date is None
        and not DURATION_RE.search(d.raw_text)
        for d in extracted.dates
    )
    if has_unresolved_relative_date and reference_date is None:
        warnings.append(
            ProcessingWarning(
                code=WarningCode.REFERENCE_DATE_MISSING,
                message=(
                    "A relative date expression was found without a message reference date; "
                    "it was not converted into a guessed calendar date."
                ),
            )
        )

    # Stage 6: Deterministic assembly into schema-validated ReviewResponse.
    with collector.stage("assemble"):
        response = assemble_review_response(
            run_id=run_id,
            source_id=source.source_id,
            source_revision_id=source.revision_id,
            status=processing_status,
            evidence_spans=evidence_spans,
            claims=merged_claims,
            assessments=verified.assessments,
            conflicts=conflicts,
            decisions=missing_decisions,
            warnings=tuple(warnings),
            processing_metrics=collector.build(),
        )
    # Include the completed 'assemble' stage duration and final total_ms.
    final_timings = collector.build()
    response = response.model_copy(
        update={
            "processing_metrics": response.processing_metrics.model_copy(
                update={
                    "total_ms": final_timings.total_ms,
                    "stage_timings_ms": final_timings.stage_timings_ms,
                }
            )
        }
    )

    # Final defensive invariant: no claim marked CONFIRMED without verifier_passed=True.
    for assessment in response.assessments:
        if (
            assessment.confirmation_status == ConfirmationStatus.CONFIRMED
            and not assessment.verifier_passed
        ):
            raise EvidenceCoverageError(f"Claim {assessment.claim_id} bypassed verification gate.")

    return response


def _map_routing_warning(code: str) -> WarningCode:
    if "nli" in code:
        return WarningCode.NLI_TIMEOUT if "timeout" in code else WarningCode.NLI_UNAVAILABLE
    if "semantic" in code or "embeddings" in code:
        return WarningCode.EMBEDDINGS_UNAVAILABLE
    return WarningCode.EVIDENCE_DOWNGRADE
