"""Deterministic builder-only deliverable checklist generation."""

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


def _format_deliverable_label(claim: RequirementClaim) -> str:
    action = claim.action.strip().capitalize()
    label = f"{action} {claim.object.strip()}" if claim.object else action
    return _truncate(label, 500)


def _extract_constraints(claim: RequirementClaim) -> tuple[str, ...]:
    constraints: list[str] = []
    if claim.quantity is not None:
        constraints.append(claim.quantity.raw_text.strip())
    if claim.raw_date_text is not None:
        constraints.append(claim.raw_date_text.strip())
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
        if not _is_unconditional(claim):
            continue
        if not claim.evidence_span_ids:
            continue

        items.append(
            DeliverableItem(
                deliverable_id=f"del-{idx}",
                claim_id=claim.claim_id,
                label=_format_deliverable_label(claim),
                constraints=_extract_constraints(claim),
                evidence_span_ids=claim.evidence_span_ids,
                editor_type=EditorType.SYSTEM,
                confirmation_status=ItemConfirmation.CLIENT_CONFIRMED,
            )
        )

    return tuple(items)
