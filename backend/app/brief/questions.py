"""Deterministic clarification question generation, deduplication, and ranking."""

import re

from app.brief.prioritization import (
    DEFAULT_PRIORITY_WEIGHTS,
    PriorityWeights,
    compute_priority_score,
)
from app.schemas import (
    ClaimAssessment,
    ClarificationQuestion,
    ConfirmationStatus,
    ConflictRecord,
    ConflictStatus,
    DecisionRecord,
    DecisionState,
    EvidenceSpan,
    Phase,
    Polarity,
    RequirementClaim,
)

_NORM_Q_RE = re.compile(r"[^a-z0-9]+")


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return f"{text[: limit - 3].rstrip()}..."


def _normalize_question_key(text: str) -> str:
    return _NORM_Q_RE.sub(" ", text.lower()).strip()


def _specific_question_for_unclear_claim(
    claim: RequirementClaim,
    assessment: ClaimAssessment,
    span_map: dict[str, EvidenceSpan],
) -> tuple[str, str, float, float, float, float]:
    """Return (question_text, dedup_topic, scope, cost, timing, uncertainty)."""
    quote = " ".join(
        span_map[sid].exact_quote.strip() for sid in claim.evidence_span_ids if sid in span_map
    )
    reasons = set(assessment.reason_codes)

    if "vague_timing" in reasons or "date_reference_missing" in reasons:
        return (
            "What target calendar date should the site go live?",
            "target_launch_date",
            0.5,
            0.65,
            1.0,
            0.9,
        )
    if "ambiguous_reference" in reasons:
        quoted = f'"{quote}"' if quote else "that item"
        return (
            f"In {quoted}, which specific feature or item are you referring to?",
            f"ref:{claim.claim_id}",
            0.9,
            0.8,
            0.6,
            0.95,
        )
    if "conditional_scope_review" in reasons:
        quoted = f'"{quote}"' if quote else claim.action
        return (
            f"Should {quoted} be included at launch, and under what exact condition?",
            f"cond:{claim.claim_id}",
            0.85,
            0.75,
            0.65,
            0.8,
        )
    if "unresolved_conflict" in reasons:
        quoted = f'"{quote}"' if quote else claim.object or claim.action
        return (
            f"Which requirement should take precedence regarding {quoted}?",
            f"conflict_claim:{claim.claim_id}",
            0.95,
            0.9,
            0.85,
            0.95,
        )
    subject = claim.object or claim.action
    return (
        f"What exact requirement do you expect for '{subject}'?",
        f"unclear:{claim.claim_id}",
        0.7,
        0.6,
        0.5,
        0.8,
    )


def _excluded_terms(
    claims: tuple[RequirementClaim, ...], span_map: dict[str, EvidenceSpan]
) -> set[str]:
    terms: set[str] = set()
    for claim in claims:
        if claim.phase == Phase.EXCLUDED or claim.polarity == Polarity.NEGATIVE:
            if claim.object:
                terms.update(_NORM_Q_RE.sub(" ", claim.object.lower()).split())
            for sid in claim.evidence_span_ids:
                if sid in span_map:
                    terms.update(_NORM_Q_RE.sub(" ", span_map[sid].exact_quote.lower()).split())
    return terms


def _decision_impacts(field_key: str) -> tuple[float, float, float, float]:
    """Default impact profile per common checklist field key."""
    profiles: dict[str, tuple[float, float, float, float]] = {
        "page_or_screen_list": (0.95, 0.85, 0.8, 0.85),
        "core_features": (0.95, 0.9, 0.85, 0.9),
        "payment_gateway": (0.95, 0.95, 0.9, 0.85),
        "target_launch_date": (0.5, 0.65, 1.0, 0.9),
        "budget_range": (0.75, 1.0, 0.4, 0.85),
        "content_ownership": (0.65, 0.55, 0.85, 0.7),
        "definition_of_done": (0.8, 0.5, 0.6, 0.75),
    }
    return profiles.get(field_key, (0.65, 0.6, 0.55, 0.7))


def build_and_rank_questions(
    *,
    claims: tuple[RequirementClaim, ...],
    assessments: tuple[ClaimAssessment, ...],
    evidence_spans: tuple[EvidenceSpan, ...],
    conflicts: tuple[ConflictRecord, ...] = (),
    decisions: tuple[DecisionRecord, ...] = (),
    weights: PriorityWeights = DEFAULT_PRIORITY_WEIGHTS,
    max_immediate: int = 3,
) -> tuple[ClarificationQuestion, ...]:
    """Generate, deduplicate, and rank client questions; surface up to 3 immediately."""
    span_map = {span.span_id: span for span in evidence_spans}
    assessment_map = {item.claim_id: item for item in assessments}
    claim_map = {claim.claim_id: claim for claim in claims}
    excluded = _excluded_terms(claims, span_map)

    raw_items: list[dict[str, object]] = []
    seen_topics: set[str] = set()
    seen_norm_texts: set[str] = set()

    def _add(
        *,
        text: str,
        topic: str,
        scope: float,
        cost: float,
        timing: float,
        uncertainty: float,
        is_blocking_conflict: bool = False,
        decision_ids: tuple[str, ...] = (),
        conflict_ids: tuple[str, ...] = (),
        claim_ids: tuple[str, ...] = (),
    ) -> None:
        norm_text = _normalize_question_key(text)
        if not norm_text or norm_text in seen_norm_texts or topic in seen_topics:
            return
        seen_norm_texts.add(norm_text)
        seen_topics.add(topic)
        score = compute_priority_score(
            scope_impact=scope,
            cost_impact=cost,
            timing_impact=timing,
            uncertainty_impact=uncertainty,
            weights=weights,
        )
        raw_items.append(
            {
                "text": text,
                "decision_ids": decision_ids,
                "conflict_ids": conflict_ids,
                "claim_ids": claim_ids,
                "priority_score": score,
                "scope_impact": scope,
                "cost_impact": cost,
                "timing_impact": timing,
                "uncertainty_impact": uncertainty,
                "is_blocking_conflict": is_blocking_conflict,
            }
        )

    # 1. Blocking unresolved conflicts always come first.
    conflict_claim_ids: set[str] = set()
    for conflict in conflicts:
        if conflict.status != ConflictStatus.UNRESOLVED:
            continue
        conflict_claim_ids.update(conflict.claim_ids)
        _add(
            text=f"Please resolve this conflict: {conflict.summary} Which version should apply?",
            topic=f"conflict:{conflict.conflict_id}",
            scope=1.0,
            cost=0.95,
            timing=0.9,
            uncertainty=1.0,
            is_blocking_conflict=True,
            conflict_ids=(conflict.conflict_id,),
            claim_ids=conflict.claim_ids,
        )

    # 2. Unclear verified claims (skip if already represented by a blocking conflict question).
    for claim in claims:
        assessment = assessment_map.get(claim.claim_id)
        if assessment is None or assessment.confirmation_status != ConfirmationStatus.UNCLEAR:
            continue
        if claim.claim_id in conflict_claim_ids:
            continue
        q_text, topic, s, c, t, u = _specific_question_for_unclear_claim(
            claim, assessment, span_map
        )
        _add(
            text=q_text,
            topic=topic,
            scope=s,
            cost=c,
            timing=t,
            uncertainty=u,
            claim_ids=(claim.claim_id,),
        )

    # 3. Missing checklist decisions (suppress if topic is explicitly excluded).
    for decision in decisions:
        if decision.state != DecisionState.MISSING or not decision.suggested_question:
            continue
        if decision.field_key == "payment_gateway" and (
            "payment" in excluded or "payments" in excluded or "shop" in excluded
        ):
            continue
        if decision.field_key in {"product_catalog_size", "shipping_and_tax"} and (
            "shop" in excluded or "store" in excluded
        ):
            continue
        s, c, t, u = _decision_impacts(decision.field_key)
        valid_claim_ids = tuple(cid for cid in decision.related_claim_ids if cid in claim_map)
        _add(
            text=decision.suggested_question,
            topic=decision.field_key,
            scope=s,
            cost=c,
            timing=t,
            uncertainty=u,
            decision_ids=(decision.decision_id,),
            claim_ids=valid_claim_ids,
        )

    # Sort deterministically: blocking conflicts first, then highest score, then text.
    raw_items.sort(
        key=lambda item: (
            not bool(item["is_blocking_conflict"]),
            -float(item["priority_score"]),  # type: ignore[arg-type]
            str(item["text"]),
        )
    )

    cap = max(0, min(3, max_immediate))
    questions: list[ClarificationQuestion] = []
    for idx, entry in enumerate(raw_items):
        questions.append(
            ClarificationQuestion(
                question_id=f"q-{idx}",
                text=_truncate(str(entry["text"]), 500),
                decision_ids=entry["decision_ids"],  # type: ignore[arg-type]
                conflict_ids=entry["conflict_ids"],  # type: ignore[arg-type]
                claim_ids=entry["claim_ids"],  # type: ignore[arg-type]
                priority_score=float(entry["priority_score"]),  # type: ignore[arg-type]
                scope_impact=float(entry["scope_impact"]),  # type: ignore[arg-type]
                cost_impact=float(entry["cost_impact"]),  # type: ignore[arg-type]
                timing_impact=float(entry["timing_impact"]),  # type: ignore[arg-type]
                uncertainty_impact=float(entry["uncertainty_impact"]),  # type: ignore[arg-type]
                is_blocking_conflict=bool(entry["is_blocking_conflict"]),
                surface_immediately=idx < cap,
            )
        )

    return tuple(questions)
