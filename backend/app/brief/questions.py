"""Deterministic clarification question generation, deduplication, and ranking."""

import logging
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

logger = logging.getLogger(__name__)
_NORM_Q_RE = re.compile(r"[^a-z0-9]+")
_FORBIDDEN_Q_TOKENS = (
    "'specify'",
    "insufficient_claim_meaning",
    "insufficient claim meaning",
    "ambiguous_reference",
    "ambiguous reference",
    "vague_timing",
    "vague timing",
    "low_semantic_content",
    "low semantic content",
    "conditional_scope_review",
    "conditional scope review",
    "date_reference_missing",
    "date reference missing",
    "non_committed_scope",
    "non committed scope",
)


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return f"{text[: limit - 3].rstrip()}..."


def _normalize_question_key(text: str) -> str:
    return _NORM_Q_RE.sub(" ", text.lower()).strip()


def _is_clean_question(text: str) -> bool:
    """Reject questions containing internal tokens or unresolved placeholders."""
    cleaned = text.strip()
    if not cleaned or len(cleaned) > 260:
        return False
    low = cleaned.lower()
    if any(tok in low for tok in _FORBIDDEN_Q_TOKENS):
        logger.warning("Skipped clarification question containing internal token.")
        return False
    if "{" in cleaned or "}" in cleaned:
        logger.warning("Skipped clarification question with unfilled placeholder.")
        return False
    return True


def _extract_antecedent_candidates(
    claim: RequirementClaim,
    all_claims: tuple[RequirementClaim, ...],
    span_map: dict[str, EvidenceSpan],
) -> list[str]:
    """Find plausible noun candidates from preceding clauses for ambiguous pronoun questions."""
    idx = next((i for i, c in enumerate(all_claims) if c.claim_id == claim.claim_id), -1)
    if idx <= 0:
        return []
    prev = all_claims[idx - 1]
    prev_quote = " ".join(
        span_map[sid].exact_quote for sid in prev.evidence_span_ids if sid in span_map
    )
    # Pattern: "a <X> and a <Y>" (e.g. "a chat and a booking tool").
    match = re.search(
        r"\b(?:a|an|the)\s+([a-z][a-z0-9\s-]{1,25}?)\s+and\s+(?:a|an|the)\s+([a-z][a-z0-9\s-]{1,25}?)(?:\s+later|\s+now|[.,!?]|$)",
        prev_quote,
        re.IGNORECASE,
    )
    if match:
        return [match.group(1).strip(), match.group(2).strip()]
    return []


def _specific_question_for_unclear_claim(
    claim: RequirementClaim,
    assessment: ClaimAssessment,
    all_claims: tuple[RequirementClaim, ...],
    span_map: dict[str, EvidenceSpan],
) -> tuple[str, str, float, float, float, float] | None:
    """Return (question_text, dedup_topic, scope, cost, timing, uncertainty) or None."""
    reasons = set(assessment.reason_codes)

    if "client_uncertainty" in reasons:
        target = (claim.object or "").strip()
        if any(
            w in target.lower()
            for w in ("online shopping", "ecommerce", "e-commerce", "store", "shop")
        ):
            return (
                "Do you want a product showcase with enquiries only, "
                "or also a cart and ordering without online payment?",
                "online_shopping_scope",
                1.0,
                0.95,
                0.85,
                0.95,
            )
        if target:
            return (
                f"Should {target} be included in the initial scope, or left out for now?",
                f"doubt:{target.lower()}",
                0.95,
                0.9,
                0.8,
                0.9,
            )
        return None

    if "subjective_design_direction" in reasons:
        return (
            "Can you share 2 to 3 example sites that match the look and feel you want?",
            "design_direction",
            0.65,
            0.55,
            0.45,
            0.75,
        )

    if "vague_request" in reasons:
        return (
            "What type of project do you need (for example, website, app, or online store)?",
            "project_type",
            1.0,
            0.9,
            0.8,
            0.95,
        )

    if "vague_timing" in reasons:
        return (
            "What target calendar date should the site go live?",
            "target_launch_date",
            0.5,
            0.65,
            1.0,
            0.9,
        )

    if "date_reference_missing" in reasons:
        raw = (claim.raw_date_text or "").strip()
        text = (
            f'Which calendar date does "{raw}" refer to?'
            if raw and len(raw) <= 40
            else "What target calendar date should the site go live?"
        )
        return (text, "target_launch_date", 0.5, 0.65, 1.0, 0.9)

    if "ambiguous_reference" in reasons:
        candidates = _extract_antecedent_candidates(claim, all_claims, span_map)
        if len(candidates) >= 2:
            joined = " or ".join(candidates[:3])
            return (
                f"Which one should be left out for now: {joined}?",
                f"ref:{claim.claim_id}",
                0.95,
                0.85,
                0.7,
                0.95,
            )
        return None

    if "conditional_scope_review" in reasons:
        obj = (claim.object or "").strip()
        if obj and obj.lower() not in {"specify", "unspecified"}:
            return (
                f"Under what exact condition should {obj} be included?",
                f"cond:{claim.claim_id}",
                0.85,
                0.75,
                0.65,
                0.8,
            )
        return None

    if "unresolved_conflict" in reasons:
        obj = (claim.object or "").strip()
        if obj and obj.lower() not in {"specify", "unspecified"}:
            return (
                f"Which requirement should take precedence for {obj}?",
                f"conflict_claim:{claim.claim_id}",
                0.95,
                0.9,
                0.85,
                0.95,
            )
        return None

    subject = (claim.object or "").strip()
    if not subject or subject.lower() in {"specify", "unspecified", "be", "let"}:
        return None
    return (
        f"What exact requirement do you expect for {subject}?",
        f"unclear:{claim.claim_id}",
        0.7,
        0.6,
        0.5,
        0.8,
    )


def _question_for_open_detail(
    detail: str,
) -> tuple[str, str, float, float, float, float] | None:
    """Convert a structured open_detail attached to a Confirmed claim into a plain question."""
    low = detail.lower()
    if "contact method" in low:
        return (
            "How should customers contact you (form, email, phone, or WhatsApp)?",
            "contact_method",
            0.9,
            0.78,
            0.65,
            0.85,
        )
    if "who updates" in low or "cms" in low:
        return (
            "What do you want to update yourselves, and do you need a CMS?",
            "update_method",
            0.75,
            0.7,
            0.55,
            0.75,
        )
    if "start point" in low and "firm" in low:
        return (
            "Is the stated target timeline firm, and when should it start?",
            "timeline_start_and_firmness",
            0.55,
            0.5,
            0.9,
            0.7,
        )
    if "seo" in low:
        return (
            "What counts as basic SEO for launch "
            "(for example, page titles, meta tags, or sitemap)?",
            "seo_target",
            0.45,
            0.45,
            0.35,
            0.6,
        )
    if "loading speed" in low:
        return (
            "Do you have a specific loading speed target or device benchmark?",
            "speed_target",
            0.4,
            0.4,
            0.3,
            0.55,
        )
    return None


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
    """Default impact profile per checklist field key (ranked scope -> cost -> timing)."""
    profiles: dict[str, tuple[float, float, float, float]] = {
        "project_type": (1.0, 0.9, 0.8, 0.95),
        "remaining_pages": (0.95, 0.88, 0.8, 0.9),
        "page_or_screen_list": (0.95, 0.85, 0.8, 0.85),
        "core_features": (0.95, 0.9, 0.85, 0.9),
        "payment_gateway": (0.95, 0.95, 0.9, 0.85),
        "target_launch_date": (0.5, 0.65, 1.0, 0.9),
        "budget_range": (0.75, 1.0, 0.4, 0.85),
        "content_ownership": (0.65, 0.55, 0.85, 0.7),
        "client_content_dates": (0.45, 0.4, 0.85, 0.65),
        "definition_of_done": (0.6, 0.45, 0.5, 0.65),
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

    has_shopping_uncertainty = any(
        (assessment_map.get(c.claim_id) is not None)
        and "client_uncertainty" in assessment_map[c.claim_id].reason_codes
        and any(w in (c.object or "").lower() for w in ("shopping", "shop", "store", "cart"))
        for c in claims
    )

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
        if not _is_clean_question(text):
            return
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
        built = _specific_question_for_unclear_claim(claim, assessment, claims, span_map)
        if built is None:
            continue
        q_text, topic, s, c, t, u = built
        _add(
            text=q_text,
            topic=topic,
            scope=s,
            cost=c,
            timing=t,
            uncertainty=u,
            claim_ids=(claim.claim_id,),
        )

    # 3. Open details attached to Confirmed claims (contact, update, timeline, SEO, speed).
    for claim in claims:
        assessment = assessment_map.get(claim.claim_id)
        if assessment is None or assessment.confirmation_status != ConfirmationStatus.CONFIRMED:
            continue
        for detail in claim.open_details:
            built = _question_for_open_detail(detail)
            if built is None:
                continue
            q_text, topic, s, c, t, u = built
            _add(
                text=q_text,
                topic=topic,
                scope=s,
                cost=c,
                timing=t,
                uncertainty=u,
                claim_ids=(claim.claim_id,),
            )

    # 4. Missing checklist decisions (suppress if topic is excluded or shopping scope is undecided).
    for decision in decisions:
        if decision.state != DecisionState.MISSING or not decision.suggested_question:
            continue
        if decision.field_key == "payment_gateway" and (
            "payment" in excluded or "payments" in excluded or "shop" in excluded
        ):
            continue
        if decision.field_key in {
            "product_catalog_size",
            "shipping_and_tax",
            "customer_accounts",
        } and ("shop" in excluded or "store" in excluded or has_shopping_uncertainty):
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
