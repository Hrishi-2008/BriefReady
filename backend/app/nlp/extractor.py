"""Coordinator running all Stage 06 extractors over one PreprocessedDocument."""

from dataclasses import dataclass
from datetime import date

from app.nlp.dates_amounts import ExtractedAmount, ExtractedDate, extract_amounts, extract_dates
from app.nlp.entities_actions import ActorActionObject, extract_actor_action_object
from app.nlp.intent_scope import IntentScopeAnalysis, analyze_clause_intent
from app.nlp.preprocessing import PreprocessedDocument
from app.schemas import (
    ConfirmationStatus,
    EvidenceSpan,
    Modality,
    OwnerType,
    Phase,
    RequirementClaim,
)


@dataclass(frozen=True)
class CandidateExtraction:
    """Extracted requirement candidate paired with exact evidence and separate confidence."""

    claim: RequirementClaim
    evidence_span: EvidenceSpan
    extraction_confidence: float
    suggested_status: ConfirmationStatus
    has_ambiguous_reference: bool
    is_vague_timing: bool
    ownership_reason: str
    reason_codes: tuple[str, ...]


@dataclass(frozen=True)
class ExtractionResult:
    """All candidate claims and spans extracted from a single parsed document."""

    source_id: str
    revision_id: str
    candidates: tuple[CandidateExtraction, ...]
    evidence_spans: tuple[EvidenceSpan, ...]
    amounts: tuple[ExtractedAmount, ...]
    dates: tuple[ExtractedDate, ...]
    parse_count: int


def _score_extraction_confidence(
    aao: ActorActionObject,
    intent: IntentScopeAnalysis,
    clause_amounts: tuple[ExtractedAmount, ...],
    clause_dates: tuple[ExtractedDate, ...],
) -> float:
    """Estimate deterministic parser confidence (NOT requirement confirmation)."""
    score = 0.7
    if aao.action not in {"unspecified", "specify"}:
        score += 0.1
    if aao.object is not None:
        score += 0.05
    if clause_amounts or clause_dates:
        score += 0.05
    if aao.owner != OwnerType.UNKNOWN:
        score += 0.05
    if intent.has_ambiguous_reference:
        score -= 0.15
    if any(d.is_vague for d in clause_dates):
        score -= 0.05
    return round(max(0.1, min(0.98, score)), 2)


def _suggest_status(
    aao: ActorActionObject,
    intent: IntentScopeAnalysis,
    clause_dates: tuple[ExtractedDate, ...],
) -> tuple[ConfirmationStatus, tuple[str, ...]]:
    """Propose conservative initial status; Stage 10 evidence gate remains authoritative."""
    reasons = list(intent.reason_codes)
    has_vague_date = any(d.is_vague for d in clause_dates)
    if has_vague_date:
        reasons.append("vague_timing")
        return ConfirmationStatus.UNCLEAR, tuple(dict.fromkeys(reasons))
    if intent.has_ambiguous_reference:
        return ConfirmationStatus.UNCLEAR, tuple(dict.fromkeys(reasons))
    if intent.phase in (Phase.FUTURE, Phase.OPTIONAL) or intent.modality == Modality.PREFER:
        return ConfirmationStatus.INFERRED, tuple(dict.fromkeys(reasons))
    if intent.phase == Phase.CONDITIONAL:
        return ConfirmationStatus.UNCLEAR, tuple(dict.fromkeys(reasons))
    if aao.action == "unspecified":
        reasons.append("unspecified_action")
        return ConfirmationStatus.UNCLEAR, tuple(dict.fromkeys(reasons))
    if aao.action == "specify" and aao.object is None:
        reasons.append("low_semantic_content")
        return ConfirmationStatus.UNCLEAR, tuple(dict.fromkeys(reasons))
    return ConfirmationStatus.CONFIRMED, tuple(dict.fromkeys(reasons))


def extract_candidates(
    preprocessed: PreprocessedDocument,
    *,
    reference_date: date | None = None,
) -> ExtractionResult:
    """Run entities/actions, dates/amounts, and intent/scope over the single parsed Doc."""
    source_index = preprocessed.source_index
    doc = preprocessed.doc

    candidates: list[CandidateExtraction] = []
    evidence_spans: list[EvidenceSpan] = []
    all_amounts: list[ExtractedAmount] = []
    all_dates: list[ExtractedDate] = []

    prior_content_nouns: list[str] = []

    for idx, clause in enumerate(source_index.clauses):
        # Skip punctuation-only or empty-alpha fragments safely.
        if not any(ch.isalnum() for ch in clause.exact_quote):
            continue

        aao = extract_actor_action_object(
            doc,
            start_char=clause.start_char,
            end_char=clause.end_char,
            clause_text=clause.exact_quote,
        )
        clause_amounts = extract_amounts(clause.exact_quote, offset_base=clause.start_char)
        clause_dates = extract_dates(
            clause.exact_quote,
            reference_date=reference_date,
            offset_base=clause.start_char,
        )
        intent = analyze_clause_intent(
            clause.exact_quote,
            prior_antecedent_count=len(prior_content_nouns),
            has_prior_clause=idx > 0,
        )

        # Remember distinct content nouns from this clause for subsequent pronoun resolution.
        for noun in aao.content_nouns:
            if noun not in prior_content_nouns:
                prior_content_nouns.append(noun)

        all_amounts.extend(clause_amounts)
        all_dates.extend(clause_dates)

        span_id = f"sp-{idx}"
        claim_id = f"clm-{idx}"
        span = source_index.make_evidence_span(
            span_id=span_id,
            start_char=clause.start_char,
            end_char=clause.end_char,
            clause_id=clause.clause_id,
        )
        evidence_spans.append(span)

        primary_amount = clause_amounts[0].quantity if clause_amounts else None
        primary_date = clause_dates[0] if clause_dates else None

        claim = RequirementClaim(
            claim_id=claim_id,
            source_id=preprocessed.source_id,
            revision_id=preprocessed.revision_id,
            actor=aao.actor,
            action=aao.action,
            object=aao.object,
            quantity=primary_amount,
            raw_date_text=primary_date.raw_text if primary_date else None,
            normalized_date=primary_date.normalized_date if primary_date else None,
            phase=intent.phase,
            modality=intent.modality,
            polarity=intent.polarity,
            conditions=intent.conditions,
            owner=aao.owner,
            normalized_key=f"{aao.owner.value}:{aao.action}:{(aao.object or '').lower()}".strip(
                ":"
            ),
            evidence_span_ids=(span_id,),
        )

        confidence = _score_extraction_confidence(aao, intent, clause_amounts, clause_dates)
        suggested_status, reason_codes = _suggest_status(aao, intent, clause_dates)

        candidates.append(
            CandidateExtraction(
                claim=claim,
                evidence_span=span,
                extraction_confidence=confidence,
                suggested_status=suggested_status,
                has_ambiguous_reference=intent.has_ambiguous_reference,
                is_vague_timing=any(d.is_vague for d in clause_dates),
                ownership_reason=aao.ownership_reason,
                reason_codes=reason_codes,
            )
        )

    return ExtractionResult(
        source_id=preprocessed.source_id,
        revision_id=preprocessed.revision_id,
        candidates=tuple(candidates),
        evidence_spans=tuple(evidence_spans),
        amounts=tuple(all_amounts),
        dates=tuple(all_dates),
        parse_count=preprocessed.parse_count,
    )
