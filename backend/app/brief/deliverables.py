"""Deterministic builder-only deliverable checklist generation."""

import re

from app.nlp.patterns.domain_patterns import BUDGET_RE, DURATION_RE
from app.schemas import (
    ClaimAssessment,
    ConditionType,
    ConfirmationStatus,
    DeliverableItem,
    EditorType,
    ItemConfirmation,
    OwnerType,
    Phase,
    Polarity,
    RequirementClaim,
)


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return f"{text[: limit - 3].rstrip()}..."


def is_budget_constraint(claim: RequirementClaim) -> bool:
    """Return True if a claim expresses a monetary/budget constraint rather than a build task."""
    if claim.quantity is not None and claim.quantity.currency is not None:
        return True
    return bool(claim.object and BUDGET_RE.search(claim.object))


def is_timing_constraint(claim: RequirementClaim) -> bool:
    """Return True if a claim expresses a target completion duration rather than a build task."""
    if claim.object and claim.object.lower() == "preferred completion target":
        return True
    return bool(
        claim.action == "deliver"
        and claim.raw_date_text
        and DURATION_RE.search(claim.raw_date_text)
    )


def _format_deliverable_label(claim: RequirementClaim) -> str:
    obj = (claim.object or "").strip()
    action = claim.action.strip().lower()
    if obj:
        # Clean concise labels for common extracted forms (never invents scope).
        if action in {"include", "support", "provide"}:
            label = obj[:1].upper() + obj[1:]
        elif action == "enable":
            if obj.lower().startswith("client can "):
                label = f"{obj[:1].upper() + obj[1:]} (method to be agreed)"
            elif re.match(r"^(?:get\s+in\s+touch|contact\s+us|reach\s+us)\b", obj, re.I):
                label = "A way for customers to get in touch"
            else:
                label = obj[:1].upper() + obj[1:]
        elif action == "build" and obj.lower() in {"page", "pages"} and claim.quantity is not None:
            label = f"Website, {claim.quantity.raw_text.strip()}"
        elif action == "build" and re.match(
            r"^(?:website|site|app|store|platform|portal)\b", obj, re.I
        ):
            label = obj[:1].upper() + obj[1:]
        else:
            label = f"{action.capitalize()} {obj}"
    else:
        label = action.capitalize()
    return _truncate(label, 500)


def _extract_constraints(claim: RequirementClaim, formatted_label: str) -> tuple[str, ...]:
    constraints: list[str] = []
    label_low = formatted_label.lower()
    if claim.quantity is not None:
        raw_q = claim.quantity.raw_text.strip()
        if raw_q and raw_q.lower() not in label_low:
            constraints.append(raw_q)
    if claim.raw_date_text is not None:
        raw_d = claim.raw_date_text.strip()
        if raw_d and raw_d.lower() not in label_low:
            constraints.append(raw_d)
    for cond in claim.conditions:
        constraints.append(cond.condition_text.strip())
    return tuple(dict.fromkeys(c for c in constraints if c))


def _is_unconditional(claim: RequirementClaim) -> bool:
    """Block claims gated by IF/UNLESS/WHEN/BEFORE/AFTER conditions from deliverables."""
    conditional_types = {
        ConditionType.IF,
        ConditionType.UNLESS,
        ConditionType.WHEN,
        ConditionType.BEFORE,
        ConditionType.AFTER,
    }
    return not any(cond.condition_type in conditional_types for cond in claim.conditions)


def build_deliverables(
    *,
    claims: tuple[RequirementClaim, ...],
    assessments: tuple[ClaimAssessment, ...],
    superseded_claim_ids: frozenset[str] = frozenset(),
) -> tuple[DeliverableItem, ...]:
    """Emit checklist items ONLY for confirmed, current, unconditional, builder-owned claims."""
    assessment_map = {item.claim_id: item for item in assessments}
    items: list[DeliverableItem] = []

    for idx, claim in enumerate(claims):
        if claim.claim_id in superseded_claim_ids:
            continue
        assessment = assessment_map.get(claim.claim_id)
        if assessment is None or assessment.confirmation_status != ConfirmationStatus.CONFIRMED:
            continue
        if claim.owner != OwnerType.BUILDER:
            continue
        if claim.phase != Phase.CURRENT:
            continue
        if claim.polarity != Polarity.POSITIVE:
            continue
        if is_budget_constraint(claim) or is_timing_constraint(claim):
            continue
        if not _is_unconditional(claim):
            continue
        if not claim.evidence_span_ids:
            continue

        label = _format_deliverable_label(claim)
        items.append(
            DeliverableItem(
                deliverable_id=f"del-{idx}",
                claim_id=claim.claim_id,
                label=label,
                constraints=_extract_constraints(claim, label),
                evidence_span_ids=claim.evidence_span_ids,
                editor_type=EditorType.SYSTEM,
                confirmation_status=ItemConfirmation.CLIENT_CONFIRMED,
            )
        )

    return tuple(items)
