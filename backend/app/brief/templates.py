"""Deterministic brief section templates populated strictly from verified records."""

from app.schemas import (
    BriefSectionItem,
    BriefSections,
    ClaimAssessment,
    ConfirmationStatus,
    DecisionRecord,
    DecisionState,
    EvidenceSpan,
    OwnerType,
    Phase,
    Polarity,
    RequirementClaim,
)


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return f"{text[: limit - 3].rstrip()}..."


def _format_claim_text(claim: RequirementClaim, span_map: dict[str, EvidenceSpan]) -> str:
    """Render claim concisely from its verified exact quote (never invents wording)."""
    quotes = [
        span_map[sid].exact_quote.strip() for sid in claim.evidence_span_ids if sid in span_map
    ]
    if quotes:
        return _truncate(" ".join(quotes), 2000)
    base = f"{claim.action} {claim.object or ''}".strip()
    if claim.quantity is not None:
        base = f"{base} ({claim.quantity.raw_text})"
    return _truncate(base, 2000)


def _build_project_overview(
    confirmed_scope: tuple[BriefSectionItem, ...],
    exclusions: tuple[BriefSectionItem, ...],
    open_decisions: tuple[BriefSectionItem, ...],
) -> str:
    """Summarize only verified facts and unresolved status without guessing scope."""
    if not confirmed_scope and not exclusions:
        if open_decisions:
            return (
                "No scope requirements could be confirmed yet. Review the open decisions "
                "and client questions before starting work."
            )
        return "No confirmed requirements were identified in the submitted request."

    parts: list[str] = []
    if confirmed_scope:
        scope_summary = " ".join(item.text for item in confirmed_scope[:3])
        parts.append(scope_summary)
    if exclusions:
        excl_summary = " ".join(item.text for item in exclusions[:2])
        parts.append(f"Explicit exclusions: {excl_summary}")
    return " ".join(parts)[:2000]


def assemble_brief_sections(
    *,
    claims: tuple[RequirementClaim, ...],
    assessments: tuple[ClaimAssessment, ...],
    evidence_spans: tuple[EvidenceSpan, ...],
    decisions: tuple[DecisionRecord, ...],
    superseded_claim_ids: frozenset[str] = frozenset(),
) -> BriefSections:
    """Populate all deterministic brief sections sharing claim and evidence span IDs."""
    span_map = {span.span_id: span for span in evidence_spans}
    assessment_map = {item.claim_id: item for item in assessments}

    confirmed_scope: list[BriefSectionItem] = []
    assumptions_for_review: list[BriefSectionItem] = []
    client_responsibilities: list[BriefSectionItem] = []
    exclusions: list[BriefSectionItem] = []
    open_decisions: list[BriefSectionItem] = []

    for idx, claim in enumerate(claims):
        assessment = assessment_map.get(claim.claim_id)
        if assessment is None:
            continue
        status = assessment.confirmation_status
        text = _format_claim_text(claim, span_map)

        if status == ConfirmationStatus.REJECTED:
            continue

        # Claims superseded by an explicit later correction remain in audit records,
        # not in active confirmed_scope.
        if claim.claim_id in superseded_claim_ids:
            continue

        if status == ConfirmationStatus.INFERRED:
            assumptions_for_review.append(
                BriefSectionItem(
                    item_id=f"bi-inf-{idx}",
                    text=f"[Assumption / review] {text}",
                    confirmation_status=ConfirmationStatus.INFERRED,
                    claim_ids=(claim.claim_id,),
                    evidence_span_ids=claim.evidence_span_ids,
                )
            )
            continue

        if status == ConfirmationStatus.UNCLEAR:
            reason = assessment.ambiguity_reason or "needs clarification"
            open_decisions.append(
                BriefSectionItem(
                    item_id=f"bi-unc-{idx}",
                    text=f"[Unclear] {text} ({reason.replace('_', ' ')})",
                    confirmation_status=ConfirmationStatus.UNCLEAR,
                    claim_ids=(claim.claim_id,),
                    evidence_span_ids=claim.evidence_span_ids,
                )
            )
            continue

        # CONFIRMED claims are partitioned cleanly by polarity/phase and owner.
        if claim.phase == Phase.EXCLUDED or claim.polarity == Polarity.NEGATIVE:
            exclusions.append(
                BriefSectionItem(
                    item_id=f"bi-exc-{idx}",
                    text=text,
                    confirmation_status=ConfirmationStatus.CONFIRMED,
                    claim_ids=(claim.claim_id,),
                    evidence_span_ids=claim.evidence_span_ids,
                )
            )
        elif claim.owner == OwnerType.CLIENT:
            client_responsibilities.append(
                BriefSectionItem(
                    item_id=f"bi-cli-{idx}",
                    text=text,
                    confirmation_status=ConfirmationStatus.CONFIRMED,
                    claim_ids=(claim.claim_id,),
                    evidence_span_ids=claim.evidence_span_ids,
                )
            )
        else:
            confirmed_scope.append(
                BriefSectionItem(
                    item_id=f"bi-scp-{idx}",
                    text=text,
                    confirmation_status=ConfirmationStatus.CONFIRMED,
                    claim_ids=(claim.claim_id,),
                    evidence_span_ids=claim.evidence_span_ids,
                )
            )

    for idx, decision in enumerate(decisions):
        if decision.state == DecisionState.RESOLVED:
            continue
        status = (
            ConfirmationStatus.MISSING
            if decision.state == DecisionState.MISSING
            else ConfirmationStatus.UNCLEAR
        )
        label = "Missing" if status == ConfirmationStatus.MISSING else "Unclear"
        open_decisions.append(
            BriefSectionItem(
                item_id=f"bi-dec-{idx}",
                text=_truncate(
                    f"[{label}] {decision.field_key.replace('_', ' ')}: "
                    f"To be confirmed — {decision.reason}",
                    2000,
                ),
                confirmation_status=status,
                claim_ids=decision.related_claim_ids,
                decision_ids=(decision.decision_id,),
            )
        )

    confirmed_tuple = tuple(confirmed_scope)
    exclusions_tuple = tuple(exclusions)
    open_tuple = tuple(open_decisions)

    return BriefSections(
        project_overview=_build_project_overview(confirmed_tuple, exclusions_tuple, open_tuple),
        confirmed_scope=confirmed_tuple,
        assumptions_for_review=tuple(assumptions_for_review),
        client_responsibilities=tuple(client_responsibilities),
        exclusions=exclusions_tuple,
        open_decisions=open_tuple,
    )
