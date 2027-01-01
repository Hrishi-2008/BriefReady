"""Deterministic brief, checklist, and question assembly over single-call LLM extraction."""

import re

from app.brief.prioritization import DEFAULT_PRIORITY_WEIGHTS, compute_priority_score
from app.evidence.llm_verifier import VerifiedLLMItem, verify_llm_items
from app.llm.extraction_schema import ExtractedItemType, LLMExtractionPayload
from app.llm.extractor_client import LLMExtractorClient
from app.observability.metrics import MetricsCollector
from app.schemas import (
    BriefSectionItem,
    BriefSections,
    ClaimAssessment,
    ClarificationQuestion,
    ConfirmationStatus,
    DecisionRecord,
    DecisionState,
    DeliverableItem,
    EditorType,
    EvidenceSpan,
    ItemConfirmation,
    OwnerType,
    Phase,
    Polarity,
    ProcessingMetrics,
    ProcessingStatus,
    ProcessingWarning,
    RequirementClaim,
    ReviewResponse,
    RouteUsed,
    SourceRecord,
    WarningCode,
)

_BUDGET_CUE_RE = re.compile(
    r"(?:₹|\$|€|£|\b(?:inr|usd|eur|gbp|budget|cost|price|spend|spending|ceiling|cap)\b)",
    re.IGNORECASE,
)
_TIMING_CUE_RE = re.compile(
    r"\b(?:before|by|after|until|within|deadline|launch|due|week|weeks|day|days|"
    r"month|months|asap|soon|tomorrow|next|this|monday|tuesday|wednesday|thursday|"
    r"friday|saturday|sunday)\b",
    re.IGNORECASE,
)
_ACCOUNT_MENTION_RE = re.compile(
    r"\b(?:account|accounts|login|sign\s*in|sign\s*up|signup|register|auth|guest)\b",
    re.IGNORECASE,
)
_BOOKING_OR_MEMBER_RE = re.compile(
    r"\b(?:book|booking|reserve|reservation|schedule|members?|customers?|patients?|clients?)\b",
    re.IGNORECASE,
)
_CONTENT_DATE_RE = re.compile(
    r"\b(?:before|by|within|on|next|this|tomorrow|week|day|month)\b",
    re.IGNORECASE,
)
_DONE_MENTION_RE = re.compile(
    r"\b(?:acceptance|definition\s+of\s+done|handoff|sign-off|approval)\b",
    re.IGNORECASE,
)
_RELATIVE_DATE_RE = re.compile(
    r"(?i:\b(?:next|this)\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
    r"week|month)\b)|\b(?:[Bb]efore|[Bb]y)\s+(?!starting\b|beginning\b)[A-Z][a-z]+\b",
)


def _format_overview(
    payload: LLMExtractionPayload,
    accepted: list[VerifiedLLMItem],
) -> str:
    if not accepted and not payload.project_type and not payload.business_or_audience:
        return "No project request was found in the submitted message."

    proj = (payload.project_type or "").strip()
    biz = (payload.business_or_audience or "").strip()

    if proj and biz:
        if not re.match(r"^(?:a|an|the|my|our)\b", biz, re.I):
            article = "an " if biz[:1].lower() in "aeiou" else "a "
            biz = f"{article}{biz}"
        return f"{proj[:1].upper() + proj[1:]} for {biz}."
    if proj:
        return f"{proj[:1].upper() + proj[1:]}."
    if biz:
        return f"Project for {biz} (platform not specified)."

    req = next((v for v in accepted if v.item.type == ExtractedItemType.REQUIREMENT), None)
    if req is not None:
        return f"Project draft: {req.item.label}."
    return "No specific requirements could be confirmed yet. Review the questions before starting."


def _build_missing_decisions_and_questions(
    *,
    payload: LLMExtractionPayload,
    accepted: list[VerifiedLLMItem],
    claim_ids_by_index: dict[int, str],
) -> tuple[tuple[DecisionRecord, ...], tuple[ClarificationQuestion, ...]]:
    decisions: list[DecisionRecord] = []
    q_entries: list[dict[str, object]] = []
    seen_topics: set[str] = set()

    def _add_decision(
        *,
        dec_id: str,
        field_key: str,
        reason: str,
        question: str,
        scope: float,
        cost: float,
        timing: float,
        uncertainty: float,
        related_claims: tuple[str, ...] = (),
    ) -> None:
        if field_key in seen_topics:
            return
        seen_topics.add(field_key)
        decisions.append(
            DecisionRecord(
                decision_id=dec_id,
                field_key=field_key,
                state=DecisionState.MISSING,
                reason=reason,
                source_checklist="llm_deterministic",
                related_claim_ids=related_claims,
                suggested_question=question,
            )
        )
        score = compute_priority_score(
            scope_impact=scope,
            cost_impact=cost,
            timing_impact=timing,
            uncertainty_impact=uncertainty,
            weights=DEFAULT_PRIORITY_WEIGHTS,
        )
        q_entries.append(
            {
                "text": question,
                "decision_ids": (dec_id,),
                "claim_ids": related_claims,
                "priority_score": score,
                "scope_impact": scope,
                "cost_impact": cost,
                "timing_impact": timing,
                "uncertainty_impact": uncertainty,
            }
        )

    if not accepted:
        return (), ()

    all_label_quote = " ".join(f"{v.item.label} {v.exact_quote or ''}" for v in accepted)
    has_requirements = any(v.item.type == ExtractedItemType.REQUIREMENT for v in accepted)
    has_budget = any(
        v.item.type == ExtractedItemType.CONSTRAINT
        and _BUDGET_CUE_RE.search(f"{v.item.label} {v.exact_quote or ''}")
        for v in accepted
    )
    has_timing = any(
        v.item.type == ExtractedItemType.CONSTRAINT
        and _TIMING_CUE_RE.search(f"{v.item.label} {v.exact_quote or ''}")
        for v in accepted
    )
    has_client_input = any(v.item.type == ExtractedItemType.CLIENT_INPUT for v in accepted)
    has_client_input_date = any(
        v.item.type == ExtractedItemType.CLIENT_INPUT
        and _CONTENT_DATE_RE.search(v.exact_quote or "")
        for v in accepted
    )
    has_done = bool(_DONE_MENTION_RE.search(all_label_quote))
    has_accounts_info = bool(_ACCOUNT_MENTION_RE.search(all_label_quote))
    has_booking_or_member_action = any(
        v.item.type == ExtractedItemType.REQUIREMENT
        and _BOOKING_OR_MEMBER_RE.search(f"{v.item.label} {v.exact_quote or ''}")
        for v in accepted
    )

    # 1. Missing project type (e.g. "We run a gym. Members should be able to book classes.")
    if payload.project_type is None and has_requirements:
        _add_decision(
            dec_id="dec-project-type",
            field_key="project_type",
            reason="Platform or project type (website, app, or both) was not specified.",
            question="Do you want a website, a mobile app, or both?",
            scope=1.0,
            cost=0.95,
            timing=0.8,
            uncertainty=0.95,
        )

    # 2. Undecided items directly become top-priority client questions.
    for idx, v in enumerate(accepted):
        if v.item.type != ExtractedItemType.UNDECIDED:
            continue
        topic = f"undecided:{idx}"
        if topic in seen_topics:
            continue
        seen_topics.add(topic)
        label_clean = v.item.label.rstrip(".")
        score = compute_priority_score(
            scope_impact=0.95,
            cost_impact=0.85,
            timing_impact=0.75,
            uncertainty_impact=0.9,
            weights=DEFAULT_PRIORITY_WEIGHTS,
        )
        cid = claim_ids_by_index.get(idx)
        q_entries.append(
            {
                "text": f"Should {label_clean} be included in the initial scope, or left out?",
                "decision_ids": (),
                "claim_ids": (cid,) if cid else (),
                "priority_score": score,
                "scope_impact": 0.95,
                "cost_impact": 0.85,
                "timing_impact": 0.75,
                "uncertainty_impact": 0.9,
            }
        )

    # 3. Member/customer accounts when booking/member flows exist without login/account mention.
    if has_booking_or_member_action and not has_accounts_info:
        _add_decision(
            dec_id="dec-member-accounts",
            field_key="member_accounts",
            reason="Whether users need accounts or login to book was not stated.",
            question="Do users need accounts to book, or should they book without logging in?",
            scope=0.9,
            cost=0.85,
            timing=0.7,
            uncertainty=0.85,
        )

    # 4. If a timing constraint uses a relative/event phrase (e.g. "before Diwali"), ask the date.
    for idx, v in enumerate(accepted):
        if v.item.type == ExtractedItemType.CONSTRAINT and _RELATIVE_DATE_RE.search(
            v.exact_quote or ""
        ):
            cid = claim_ids_by_index.get(idx)
            score = compute_priority_score(
                scope_impact=0.5,
                cost_impact=0.55,
                timing_impact=0.9,
                uncertainty_impact=0.75,
                weights=DEFAULT_PRIORITY_WEIGHTS,
            )
            q_entries.append(
                {
                    "text": f'What exact calendar date applies for "{v.item.label}"?',
                    "decision_ids": (),
                    "claim_ids": (cid,) if cid else (),
                    "priority_score": score,
                    "scope_impact": 0.5,
                    "cost_impact": 0.55,
                    "timing_impact": 0.9,
                    "uncertainty_impact": 0.75,
                }
            )
            break

    # 5. Missing target deadline (skipped whenever ANY timing constraint exists).
    if not has_timing and has_requirements:
        _add_decision(
            dec_id="dec-target-date",
            field_key="target_launch_date",
            reason="No delivery deadline or target timeline was stated.",
            question="What target date or timeline do you need for launch?",
            scope=0.5,
            cost=0.65,
            timing=1.0,
            uncertainty=0.85,
        )

    # 6. Missing budget range (skipped whenever ANY budget constraint exists).
    if not has_budget and has_requirements:
        _add_decision(
            dec_id="dec-budget",
            field_key="budget_range",
            reason="No budget limit or range was mentioned.",
            question="What budget range applies to this project?",
            scope=0.75,
            cost=0.95,
            timing=0.4,
            uncertainty=0.8,
        )

    # 7. Missing delivery dates for client-supplied items.
    if has_client_input and not has_client_input_date:
        _add_decision(
            dec_id="dec-client-dates",
            field_key="client_content_dates",
            reason="Delivery dates for client-supplied materials were not stated.",
            question="When will you share your photos, content, or other client materials?",
            scope=0.45,
            cost=0.4,
            timing=0.85,
            uncertainty=0.65,
        )

    # 8. Missing definition of done.
    if has_requirements and not has_done:
        _add_decision(
            dec_id="dec-done",
            field_key="definition_of_done",
            reason="Definition of done was not stated.",
            question="What acceptance criteria confirm the work is ready for handoff?",
            scope=0.6,
            cost=0.45,
            timing=0.5,
            uncertainty=0.65,
        )

    q_entries.sort(
        key=lambda entry: (-float(entry["priority_score"]), str(entry["text"]))  # type: ignore[arg-type]
    )
    questions = tuple(
        ClarificationQuestion(
            question_id=f"q-{i}",
            text=str(entry["text"])[:500],
            decision_ids=entry["decision_ids"],  # type: ignore[arg-type]
            conflict_ids=(),
            claim_ids=entry["claim_ids"],  # type: ignore[arg-type]
            priority_score=float(entry["priority_score"]),  # type: ignore[arg-type]
            scope_impact=float(entry["scope_impact"]),  # type: ignore[arg-type]
            cost_impact=float(entry["cost_impact"]),  # type: ignore[arg-type]
            timing_impact=float(entry["timing_impact"]),  # type: ignore[arg-type]
            uncertainty_impact=float(entry["uncertainty_impact"]),  # type: ignore[arg-type]
            is_blocking_conflict=False,
            surface_immediately=i < 3,
        )
        for i, entry in enumerate(q_entries)
    )
    return tuple(decisions), questions


def run_llm_review_pipeline(
    *,
    run_id: str,
    source: SourceRecord,
    llm_extractor: LLMExtractorClient,
    initial_warnings: tuple[ProcessingWarning, ...] = (),
    initial_status: ProcessingStatus = ProcessingStatus.OK,
    metrics: MetricsCollector | None = None,
) -> ReviewResponse:
    """Execute one LLM extraction call followed by strict code verification & brief assembly.

    Raises LLMExtractionError if the model is unconfigured, unreachable, times out,
    or returns malformed/invalid JSON (never returns a partial brief on model failure).
    """
    collector = metrics or MetricsCollector()
    warnings: list[ProcessingWarning] = list(initial_warnings)
    processing_status = initial_status

    # Stage 1: Single LLM extraction call (raises LLMExtractionError on failure).
    with collector.stage("llm_extract"):
        llm_result = llm_extractor.extract(source.approved_text)
    collector.llm_invocations = 1
    collector.llm_input_tokens = llm_result.input_tokens
    collector.llm_output_tokens = llm_result.output_tokens
    payload = llm_result.payload
    collector.extracted_claims = len(payload.items)

    # Stage 2: Deterministic quote, number, qualifier, negation, and type verification.
    with collector.stage("verify"):
        verified_items = verify_llm_items(source=source, items=payload.items)

    # Stage 3: Map verified items into strict ReviewResponse records & sections.
    with collector.stage("assemble"):
        evidence_spans: list[EvidenceSpan] = []
        claims: list[RequirementClaim] = []
        assessments: list[ClaimAssessment] = []
        deliverables: list[DeliverableItem] = []

        confirmed_scope: list[BriefSectionItem] = []
        constraints: list[BriefSectionItem] = []
        client_responsibilities: list[BriefSectionItem] = []
        exclusions: list[BriefSectionItem] = []
        unclear: list[BriefSectionItem] = []
        before_work_starts: list[BriefSectionItem] = []

        accepted_items: list[VerifiedLLMItem] = []
        rejected_claim_ids: list[str] = []
        claim_ids_by_accepted_idx: dict[int, str] = {}

        span_counter = 0
        for idx, v in enumerate(verified_items):
            claim_id = f"clm-{idx}"
            item = v.item
            if (
                not v.accepted
                or v.start_char is None
                or v.end_char is None
                or v.exact_quote is None
            ):
                rejected_claim_ids.append(claim_id)
                continue

            span_id = f"sp-{span_counter}"
            span_counter += 1
            evidence_spans.append(
                EvidenceSpan(
                    span_id=span_id,
                    source_id=source.source_id,
                    revision_id=source.revision_id,
                    start_char=v.start_char,
                    end_char=v.end_char,
                    exact_quote=v.exact_quote,
                )
            )

            accepted_idx = len(accepted_items)
            accepted_items.append(v)
            claim_ids_by_accepted_idx[accepted_idx] = claim_id

            if item.type == ExtractedItemType.EXCLUSION:
                phase = Phase.EXCLUDED
                polarity = Polarity.NEGATIVE
                status = ConfirmationStatus.CONFIRMED
            elif item.type == ExtractedItemType.UNDECIDED:
                phase = Phase.OPTIONAL
                polarity = Polarity.POSITIVE
                status = ConfirmationStatus.UNCLEAR
            elif item.type == ExtractedItemType.CONTEXT:
                phase = Phase.CURRENT
                polarity = Polarity.POSITIVE
                status = ConfirmationStatus.CONFIRMED
            else:
                phase = Phase.CURRENT
                polarity = Polarity.POSITIVE
                status = ConfirmationStatus.CONFIRMED

            owner = item.owner
            if item.type == ExtractedItemType.CLIENT_INPUT:
                owner = OwnerType.CLIENT
            elif item.type == ExtractedItemType.CONTEXT:
                owner = OwnerType.UNKNOWN

            claim = RequirementClaim(
                claim_id=claim_id,
                source_id=source.source_id,
                revision_id=source.revision_id,
                actor=owner.value if owner != OwnerType.UNKNOWN else None,
                action=item.type.value,
                object=item.label,
                phase=phase,
                polarity=polarity,
                owner=owner,
                normalized_key=f"{item.type.value}:{owner.value}:{item.label.lower()}",
                evidence_span_ids=(span_id,),
            )
            claims.append(claim)
            assessments.append(
                ClaimAssessment(
                    claim_id=claim_id,
                    extraction_confidence=None,
                    confirmation_status=status,
                    ambiguity_reason="undecided_item"
                    if status == ConfirmationStatus.UNCLEAR
                    else None,
                    route_used=RouteUsed.LOCAL_LLM,
                    verifier_passed=True,
                    reason_codes=v.reason_codes,
                )
            )

            if item.type == ExtractedItemType.CONTEXT:
                # Background facts feed overview only — never deliverables or scope.
                continue

            section_item = BriefSectionItem(
                item_id=f"bi-{idx}",
                text=item.label,
                confirmation_status=status,
                claim_ids=(claim_id,),
                evidence_span_ids=(span_id,),
            )

            if item.type == ExtractedItemType.EXCLUSION:
                exclusions.append(section_item)
            elif item.type == ExtractedItemType.CLIENT_INPUT:
                client_responsibilities.append(section_item)
            elif item.type == ExtractedItemType.CONSTRAINT:
                constraints.append(section_item)
            elif item.type == ExtractedItemType.UNDECIDED:
                unclear.append(section_item)
            elif owner == OwnerType.BUILDER_PREWORK:
                before_work_starts.append(section_item)
            else:
                confirmed_scope.append(section_item)
                # Invariant #4: every confirmed builder requirement MUST reach the checklist.
                if owner == OwnerType.BUILDER:
                    deliverables.append(
                        DeliverableItem(
                            deliverable_id=f"del-{len(deliverables)}",
                            claim_id=claim_id,
                            label=item.label,
                            constraints=(),
                            evidence_span_ids=(span_id,),
                            editor_type=EditorType.SYSTEM,
                            confirmation_status=ItemConfirmation.CLIENT_CONFIRMED,
                        )
                    )

        if rejected_claim_ids:
            processing_status = ProcessingStatus.PARTIAL
            warnings.append(
                ProcessingWarning(
                    code=WarningCode.EVIDENCE_DOWNGRADE,
                    message=(
                        f"{len(rejected_claim_ids)} extracted item(s) failed quote, qualifier, "
                        "or type verification and were rejected."
                    ),
                )
            )

        decisions, questions = _build_missing_decisions_and_questions(
            payload=payload,
            accepted=accepted_items,
            claim_ids_by_index=claim_ids_by_accepted_idx,
        )

        missing_items = tuple(
            BriefSectionItem(
                item_id=f"bi-mis-{i}",
                text=f"{d.field_key.replace('_', ' ').capitalize()}: {d.reason}",
                confirmation_status=ConfirmationStatus.MISSING,
                decision_ids=(d.decision_id,),
            )
            for i, d in enumerate(decisions)
        )

        brief = BriefSections(
            project_overview=_format_overview(payload, accepted_items),
            confirmed_scope=tuple(confirmed_scope),
            constraints=tuple(constraints),
            client_responsibilities=tuple(client_responsibilities),
            exclusions=tuple(exclusions),
            unclear=tuple(unclear),
            missing=missing_items,
            open_decisions=tuple(unclear) + missing_items,
            before_work_starts=tuple(before_work_starts),
            no_request_found=(not accepted_items and not payload.project_type),
        )

    final_timings = collector.build()
    metrics_model = ProcessingMetrics(
        total_ms=final_timings.total_ms,
        stage_timings_ms=final_timings.stage_timings_ms,
        extracted_claims=len(payload.items),
        verified_claims=sum(
            1 for a in assessments if a.confirmation_status == ConfirmationStatus.CONFIRMED
        ),
        downgraded_claims=sum(
            1 for a in assessments if a.confirmation_status == ConfirmationStatus.UNCLEAR
        ),
        rejected_claims=len(rejected_claim_ids),
        questions_generated=len(questions),
        nli_invocations=0,
        llm_invocations=1,
        llm_input_tokens=llm_result.input_tokens,
        llm_output_tokens=llm_result.output_tokens,
    )

    return ReviewResponse(
        run_id=run_id,
        source_id=source.source_id,
        source_revision_id=source.revision_id,
        status=processing_status,
        evidence_spans=tuple(evidence_spans),
        claims=tuple(claims),
        assessments=tuple(assessments),
        conflicts=(),
        decisions=decisions,
        brief=brief,
        deliverables=tuple(deliverables),
        questions=questions,
        warnings=tuple(warnings),
        processing_metrics=metrics_model,
    )
