"""Deterministic brief section templates populated strictly from verified records."""

import re

from app.brief.deliverables import is_budget_constraint, is_timing_constraint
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

# Plain-language explanations replacing internal reason codes (D6).
_PLAIN_REASONS: dict[str, str] = {
    "client_uncertainty": "Undecided whether this should be included",
    "subjective_design_direction": "Subjective style direction; example sites needed",
    "ambiguous_reference": "Unclear which item this refers to",
    "vague_timing": "No specific date or duration was given",
    "date_reference_missing": "Relative date needs a message date to confirm the calendar date",
    "conditional_scope_review": "Depends on a condition that needs confirmation",
    "unresolved_conflict": "Conflicts with another statement in the request",
    "insufficient_claim_meaning": "Needs clarification before work starts",
    "vague_request": "Project type and concrete requirements were not specified",
    "processing_failure_review": "Could not be checked automatically; please review manually",
}

_PLAIN_FIELD_LABELS: dict[str, str] = {
    "page_or_screen_list": "Pages or screens",
    "remaining_pages": "Names of any other pages",
    "core_features": "Core features",
    "content_ownership": "Content ownership",
    "client_content_dates": "Delivery dates for client content",
    "target_launch_date": "Target launch date",
    "budget_range": "Budget range",
    "definition_of_done": "Definition of done",
    "project_type": "Project type",
    "lead_capture_method": "Contact method",
    "cms_editing": "Content update method / CMS",
    "hosting_and_domain": "Hosting and domain",
    "payment_gateway": "Payment provider",
    "product_catalog_size": "Product catalog size",
    "shipping_and_tax": "Shipping and tax rules",
    "customer_accounts": "Customer accounts",
    "project_count_and_format": "Number of portfolio items",
    "media_assets": "Media asset ownership",
    "contact_option": "Contact option",
}


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return f"{text[: limit - 3].rstrip()}..."


def _plain_reason(code: str | None) -> str:
    if not code:
        return "Needs clarification"
    return _PLAIN_REASONS.get(code, "Needs clarification")


def _plain_field_label(field_key: str) -> str:
    return _PLAIN_FIELD_LABELS.get(field_key, field_key.replace("_", " ").capitalize())


def _format_concise_claim(claim: RequirementClaim, span_map: dict[str, EvidenceSpan]) -> str:
    """Build a short, readable statement from structured fields (no raw paragraph dumps)."""
    obj = (claim.object or "").strip()
    action = claim.action.strip().lower()

    if is_budget_constraint(claim):
        if claim.quantity is not None:
            raw_q = claim.quantity.raw_text.strip()
            negotiable = ", negotiable" if "negotiable" in obj.lower() else ""
            if raw_q.lower().startswith("around "):
                val_text = f"about {raw_q[7:].strip()}"
            else:
                val_text = raw_q
            return _truncate(f"Budget {val_text}{negotiable}", 2000)
        if obj:
            return _truncate(obj[:1].upper() + obj[1:], 2000)

    if is_timing_constraint(claim) and claim.raw_date_text:
        dur = re.sub(r"^(?:ideally|preferably)\s+", "", claim.raw_date_text.strip(), flags=re.I)
        return _truncate(f"Preferred completion {dur}", 2000)

    if claim.owner == OwnerType.BUILDER_PREWORK and obj:
        clean_obj = re.sub(
            r"\bwhat\s+you\s+(?:would\s+)?need\s+from\s+us\b",
            "what is needed from them",
            obj,
            flags=re.IGNORECASE,
        )
        clean_obj = re.sub(r"^tell\s+client\b", "Tell the client", clean_obj, flags=re.I)
        clean_obj = re.sub(
            r"^a\s+breakdown\s+of\s+what\s+will\s+be\s+delivered$",
            "Give a breakdown of deliverables",
            clean_obj,
            flags=re.I,
        )
        return _truncate(clean_obj[:1].upper() + clean_obj[1:], 2000)

    if claim.phase == Phase.EXCLUDED or claim.polarity == Polarity.NEGATIVE:
        # Preserve exceptions verbatim ("No login except for staff.") and avoid bare pronouns.
        if claim.conditions or obj.lower() in {"", "it", "them", "this", "that", "these", "those"}:
            quotes = [
                span_map[sid].exact_quote.strip()
                for sid in claim.evidence_span_ids
                if sid in span_map
            ]
            if quotes:
                return _truncate(" ".join(quotes), 2000)
        if obj and action in {"exclude", "provide"}:
            return _truncate(obj[:1].upper() + obj[1:], 2000)
        quotes = [
            span_map[sid].exact_quote.strip() for sid in claim.evidence_span_ids if sid in span_map
        ]
        if quotes:
            return _truncate(" ".join(quotes), 2000)

    if obj and action in {"build", "include", "enable", "support", "provide", "style", "decide"}:
        if action == "build" and claim.quantity is not None and claim.quantity.unit:
            unit_stem = claim.quantity.unit.lower().rstrip("s")
            if obj.lower().rstrip("s").endswith(unit_stem):
                return _truncate(claim.quantity.raw_text.strip().capitalize(), 2000)
        if action == "have" and obj:
            return _truncate(f"Existing {obj}", 2000)
        if claim.quantity is not None and claim.quantity.raw_text.lower() not in obj.lower():
            return _truncate(
                f"{obj[:1].upper() + obj[1:]} ({claim.quantity.raw_text.strip()})", 2000
            )
        return _truncate(obj[:1].upper() + obj[1:], 2000)

    if claim.owner == OwnerType.CLIENT and obj:
        if action == "have":
            return _truncate(f"Existing {obj}", 2000)
        return _truncate(obj[:1].upper() + obj[1:], 2000)

    # Fallback: concise exact clause quote (never guesses wording).
    quotes = [
        span_map[sid].exact_quote.strip() for sid in claim.evidence_span_ids if sid in span_map
    ]
    if quotes:
        return _truncate(" ".join(quotes), 2000)
    base = f"{claim.action} {obj}".strip()
    return _truncate(base[:1].upper() + base[1:], 2000)


def _build_project_overview(
    *,
    claims: tuple[RequirementClaim, ...],
    assessments: tuple[ClaimAssessment, ...],
    confirmed_scope: tuple[BriefSectionItem, ...],
    exclusions: tuple[BriefSectionItem, ...],
    unclear: tuple[BriefSectionItem, ...],
    missing: tuple[BriefSectionItem, ...],
    no_request_found: bool,
) -> str:
    """Produce a single short template overview from supported fields (no raw paragraphs)."""
    if no_request_found:
        return "No project request was found in the submitted message."

    assessment_map = {a.claim_id: a for a in assessments}

    # Prefer a verified concrete project-type claim (e.g. "Website for a clothing brand.").
    for claim in claims:
        a = assessment_map.get(claim.claim_id)
        if a is None or a.confirmation_status != ConfirmationStatus.CONFIRMED:
            continue
        if claim.owner != OwnerType.BUILDER or claim.phase != Phase.CURRENT:
            continue
        obj = (claim.object or "").strip()
        match = re.match(
            r"^(website|portfolio site|site|app|application|platform|portal|store)"
            r"(?:\s+for\s+(.+))?$",
            obj,
            re.IGNORECASE,
        )
        if match:
            proj = match.group(1).strip()
            audience = (match.group(2) or "").strip().rstrip(".")
            if audience:
                if not re.match(r"^(?:a|an|the|our|my)\b", audience, re.I):
                    article = "an " if audience[:1].lower() in "aeiou" else "a "
                    audience = f"{article}{audience}"
                return _truncate(f"{proj.capitalize()} for {audience}.", 120)
            return _truncate(f"{proj.capitalize()}.", 120)

    if confirmed_scope:
        first = confirmed_scope[0].text.rstrip(".")
        return _truncate(f"Project draft: {first}.", 120)

    if exclusions and not unclear and not missing:
        return "Only exclusions were stated in the submitted request."

    if unclear or missing:
        return (
            "No specific requirements could be confirmed yet. Review the questions before starting."
        )

    return "No confirmed requirements were identified in the submitted request."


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
    constraints: list[BriefSectionItem] = []
    assumptions_for_review: list[BriefSectionItem] = []
    client_responsibilities: list[BriefSectionItem] = []
    exclusions: list[BriefSectionItem] = []
    unclear: list[BriefSectionItem] = []
    missing: list[BriefSectionItem] = []
    before_work_starts: list[BriefSectionItem] = []

    no_request_found = len(claims) == 0 and len(evidence_spans) == 0

    for idx, claim in enumerate(claims):
        assessment = assessment_map.get(claim.claim_id)
        if assessment is None:
            continue
        status = assessment.confirmation_status
        text = _format_concise_claim(claim, span_map)

        if status == ConfirmationStatus.REJECTED:
            continue

        # Claims superseded by an explicit later correction remain in audit records,
        # not in active brief sections.
        if claim.claim_id in superseded_claim_ids:
            continue

        if status == ConfirmationStatus.INFERRED:
            assumptions_for_review.append(
                BriefSectionItem(
                    item_id=f"bi-inf-{idx}",
                    text=text,
                    confirmation_status=ConfirmationStatus.INFERRED,
                    claim_ids=(claim.claim_id,),
                    evidence_span_ids=claim.evidence_span_ids,
                )
            )
            continue

        if status == ConfirmationStatus.UNCLEAR:
            reason_label = _plain_reason(assessment.ambiguity_reason)
            m_design = re.match(r"^Design direction \(([^)]+)\)$", text, re.I)
            if m_design:
                existing_idx = next(
                    (
                        i
                        for i, u in enumerate(unclear)
                        if u.text.lower().startswith("design direction (")
                    ),
                    None,
                )
                if existing_idx is not None:
                    ex_item = unclear[existing_idx]
                    m_ex = re.match(r"^Design direction \(([^)]+)\)", ex_item.text, re.I)
                    if m_ex:
                        words = list(
                            dict.fromkeys(
                                [w.strip().lower() for w in m_ex.group(1).split(",") if w.strip()]
                                + [
                                    w.strip().lower()
                                    for w in m_design.group(1).split(",")
                                    if w.strip()
                                ]
                            )
                        )
                        unclear[existing_idx] = ex_item.model_copy(
                            update={
                                "text": _truncate(
                                    f"Design direction ({', '.join(words)}) — {reason_label}", 2000
                                ),
                                "claim_ids": tuple(
                                    dict.fromkeys((*ex_item.claim_ids, claim.claim_id))
                                ),
                                "evidence_span_ids": tuple(
                                    dict.fromkeys(
                                        (*ex_item.evidence_span_ids, *claim.evidence_span_ids)
                                    )
                                ),
                                "open_details": tuple(
                                    dict.fromkeys((*ex_item.open_details, *claim.open_details))
                                ),
                            }
                        )
                        continue
            unclear.append(
                BriefSectionItem(
                    item_id=f"bi-unc-{idx}",
                    text=_truncate(f"{text} — {reason_label}", 2000),
                    confirmation_status=ConfirmationStatus.UNCLEAR,
                    claim_ids=(claim.claim_id,),
                    evidence_span_ids=claim.evidence_span_ids,
                    open_details=claim.open_details,
                )
            )
            continue

        # CONFIRMED claims partitioned cleanly by polarity/phase, owner, and constraint role.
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
        elif claim.owner == OwnerType.BUILDER_PREWORK:
            before_work_starts.append(
                BriefSectionItem(
                    item_id=f"bi-pre-{idx}",
                    text=text,
                    confirmation_status=ConfirmationStatus.CONFIRMED,
                    claim_ids=(claim.claim_id,),
                    evidence_span_ids=claim.evidence_span_ids,
                )
            )
        elif claim.owner == OwnerType.CLIENT:
            note = (
                "To be shared (builder note, not a client quote)"
                if claim.action == "have"
                else None
            )
            client_responsibilities.append(
                BriefSectionItem(
                    item_id=f"bi-cli-{idx}",
                    text=text,
                    confirmation_status=ConfirmationStatus.CONFIRMED,
                    claim_ids=(claim.claim_id,),
                    evidence_span_ids=claim.evidence_span_ids,
                    builder_note=note,
                )
            )
        elif is_budget_constraint(claim) or is_timing_constraint(claim):
            constraints.append(
                BriefSectionItem(
                    item_id=f"bi-con-{idx}",
                    text=text,
                    confirmation_status=ConfirmationStatus.CONFIRMED,
                    claim_ids=(claim.claim_id,),
                    evidence_span_ids=claim.evidence_span_ids,
                    open_details=claim.open_details,
                )
            )
            for d_idx, detail in enumerate(claim.open_details):
                unclear.append(
                    BriefSectionItem(
                        item_id=f"bi-od-{idx}-{d_idx}",
                        text=_truncate(detail, 2000),
                        confirmation_status=ConfirmationStatus.UNCLEAR,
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
                    open_details=claim.open_details,
                )
            )
            for d_idx, detail in enumerate(claim.open_details):
                # Merge subjective design words into a single Unclear design direction entry.
                design_detail = re.match(r"^Design direction \(([^)]+)\)", detail, re.I)
                if design_detail:
                    existing_idx = next(
                        (
                            i
                            for i, u in enumerate(unclear)
                            if u.text.lower().startswith("design direction (")
                        ),
                        None,
                    )
                    if existing_idx is not None:
                        existing_item = unclear[existing_idx]
                        m_ex = re.match(
                            r"^Design direction \(([^)]+)\)(.*)$", existing_item.text, re.I
                        )
                        if m_ex:
                            words = list(
                                dict.fromkeys(
                                    [
                                        w.strip().lower()
                                        for w in design_detail.group(1).split(",")
                                        if w.strip()
                                    ]
                                    + [
                                        w.strip().lower()
                                        for w in m_ex.group(1).split(",")
                                        if w.strip()
                                    ]
                                )
                            )
                            unclear[existing_idx] = existing_item.model_copy(
                                update={
                                    "text": f"Design direction ({', '.join(words)}){m_ex.group(2)}",
                                    "claim_ids": tuple(
                                        dict.fromkeys((*existing_item.claim_ids, claim.claim_id))
                                    ),
                                    "evidence_span_ids": tuple(
                                        dict.fromkeys(
                                            (
                                                *existing_item.evidence_span_ids,
                                                *claim.evidence_span_ids,
                                            )
                                        )
                                    ),
                                }
                            )
                        continue
                unclear.append(
                    BriefSectionItem(
                        item_id=f"bi-od-{idx}-{d_idx}",
                        text=_truncate(detail, 2000),
                        confirmation_status=ConfirmationStatus.UNCLEAR,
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
        label = _plain_field_label(decision.field_key)
        item = BriefSectionItem(
            item_id=f"bi-dec-{idx}",
            text=_truncate(f"{label}: {decision.reason}", 2000),
            confirmation_status=status,
            claim_ids=decision.related_claim_ids,
            decision_ids=(decision.decision_id,),
        )
        if status == ConfirmationStatus.MISSING:
            missing.append(item)
        else:
            unclear.append(item)

    confirmed_tuple = tuple(confirmed_scope)
    exclusions_tuple = tuple(exclusions)
    unclear_tuple = tuple(unclear)
    missing_tuple = tuple(missing)
    open_decisions_tuple = unclear_tuple + missing_tuple

    return BriefSections(
        project_overview=_build_project_overview(
            claims=claims,
            assessments=assessments,
            confirmed_scope=confirmed_tuple,
            exclusions=exclusions_tuple,
            unclear=unclear_tuple,
            missing=missing_tuple,
            no_request_found=no_request_found,
        ),
        confirmed_scope=confirmed_tuple,
        constraints=tuple(constraints),
        assumptions_for_review=tuple(assumptions_for_review),
        client_responsibilities=tuple(client_responsibilities),
        exclusions=exclusions_tuple,
        unclear=unclear_tuple,
        missing=missing_tuple,
        open_decisions=open_decisions_tuple,
        before_work_starts=tuple(before_work_starts),
        no_request_found=no_request_found,
    )
