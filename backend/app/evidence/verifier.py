"""Independent deterministic evidence gate verifying every proposed claim against its quote."""

import re
from dataclasses import dataclass

from app.evidence.provenance import verify_claim_provenance
from app.evidence.status_policy import decide_confirmation_status
from app.nlp.dates_amounts import extract_amounts, extract_dates
from app.nlp.patterns.domain_patterns import (
    BUILDER_VERBS,
    CLIENT_INPUT_VERBS,
    CLIENT_SUBJECT_TOKENS,
    CONDITION_RE,
    DOUBT_RE,
    EXCEPTION_RE,
    EXCLUSION_PHRASE_RE,
    FUTURE_PHASE_RE,
    MAINTENANCE_LATER_RE,
    NEGATION_WORD_RE,
    NEGOTIABLE_RE,
    OPTIONAL_PHASE_RE,
    PREWORK_REQUEST_RE,
)
from app.schemas import (
    ClaimAssessment,
    ConditionType,
    ConflictRecord,
    ConflictStatus,
    EvidenceSpan,
    OwnerType,
    Phase,
    Polarity,
    RequirementClaim,
    RouteUsed,
    SourceRecord,
)

_WORD_RE = re.compile(r"[a-z0-9]+")
_CLIENT_INPUT_CLAUSE_RE = re.compile(
    r"\b(?:we|i|our\s+team|the\s+client|client)\s+(?:will|shall|'ll|\u2019ll)?\s*"
    r"(?:" + "|".join(sorted(CLIENT_INPUT_VERBS)) + r")\b",
    re.IGNORECASE,
)
_BUILDER_IMPERATIVE_RE = re.compile(
    r"^\s*(?:" + "|".join(sorted(BUILDER_VERBS)) + r")\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class VerificationCandidate:
    """Input bundle to the independent evidence verifier."""

    claim: RequirementClaim
    extraction_confidence: float | None = None
    route_used: RouteUsed = RouteUsed.DETERMINISTIC
    has_ambiguous_reference: bool = False
    is_vague_timing: bool = False
    has_processing_failure: bool = False
    extra_reason_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class VerificationResult:
    """Independent verification output for all evaluated claims."""

    assessments: tuple[ClaimAssessment, ...]
    confirmed_claim_ids: tuple[str, ...]
    downgraded_claim_ids: tuple[str, ...]
    rejected_claim_ids: tuple[str, ...]


def _check_owner_preservation(claim: RequirementClaim, quote: str) -> list[str]:
    failures: list[str] = []
    is_client_input = bool(_CLIENT_INPUT_CLAUSE_RE.search(quote))
    is_builder_imp = bool(_BUILDER_IMPERATIVE_RE.search(quote))

    if is_client_input and claim.owner == OwnerType.BUILDER:
        failures.append("owner_mismatch_client_input")
    elif (
        is_builder_imp
        and not is_client_input
        and not any(tok in _WORD_RE.findall(quote.lower()) for tok in CLIENT_SUBJECT_TOKENS)
        and claim.owner == OwnerType.CLIENT
    ):
        failures.append("owner_mismatch_builder_task")
    return failures


_CORRECTION_RE = re.compile(
    r"\b(?:actually|instead|correction|sorry|make\s+that|changed?\s+to|revised?\s+to|"
    r"updated?\s+to|scratch\s+that|no,\s+make\s+it)\b",
    re.IGNORECASE,
)


def _check_quantities_preserved(claim: RequirementClaim, quote: str) -> list[str]:
    failures: list[str] = []
    source_amounts = extract_amounts(quote)
    if claim.quantity is None:
        return failures

    if not source_amounts:
        # Allow explicit bare-number corrections ("Actually, make that seven.") where unit
        # was inherited from the immediately preceding quantified claim.
        if _CORRECTION_RE.search(quote) and claim.quantity.raw_text.lower() in quote.lower():
            return failures
        failures.append("quantity_ungrounded")
        return failures

    cq = claim.quantity
    matched = False
    for extracted in source_amounts:
        sq = extracted.quantity
        if (
            cq.operator == sq.operator
            and cq.value == sq.value
            and cq.max_value == sq.max_value
            and (cq.unit or "").lower() == (sq.unit or "").lower()
            and (cq.currency or "").upper() == (sq.currency or "").upper()
        ):
            matched = True
            break
    if not matched:
        failures.append("constraint_altered")
    return failures


def _check_dates_preserved(claim: RequirementClaim, quote: str) -> list[str]:
    failures: list[str] = []
    if claim.normalized_date is None and claim.raw_date_text is None:
        return failures

    source_dates = extract_dates(quote, reference_date=None)
    if claim.normalized_date is not None and any(d.is_vague for d in source_dates):
        # Vague phrases like "ASAP" / "quickly" must never carry a fabricated calendar date.
        failures.append("fabricated_date_from_vague_timing")
    if claim.raw_date_text is not None and claim.raw_date_text.lower() not in quote.lower():
        failures.append("date_quote_mismatch")
    return failures


def _check_polarity_conditions_and_phase(claim: RequirementClaim, quote: str) -> list[str]:
    failures: list[str] = []
    has_doubt = bool(DOUBT_RE.search(quote))
    has_exclusion = bool(EXCLUSION_PHRASE_RE.search(quote)) and not (
        has_doubt
        and not re.search(
            r"\b(?:don['\u2019]?t\s+include|do\s+not\s+include|exclude|omit)\b", quote, re.I
        )
    )
    has_negation = bool(NEGATION_WORD_RE.search(quote)) and not (
        has_doubt and not has_exclusion and claim.phase == Phase.OPTIONAL
    )
    has_exception = bool(EXCEPTION_RE.search(quote))
    has_future = bool(FUTURE_PHASE_RE.search(quote)) and not bool(
        MAINTENANCE_LATER_RE.search(quote)
    )
    has_optional = bool(OPTIONAL_PHASE_RE.search(quote))

    # Filter out non-scope conditions ("if necessary" on budget negotiability,
    # "before starting" on pre-work builder requests).
    meaningful_conditions = []
    for match in CONDITION_RE.finditer(quote):
        full = match.group(0).strip()
        if re.match(r"^if\s+necessary\b", full, re.I) and NEGOTIABLE_RE.search(quote):
            continue
        if re.match(
            r"^before\s+(?:starting|we\s+start|work\s+starts|beginning)\b", full, re.I
        ) and PREWORK_REQUEST_RE.search(quote):
            continue
        meaningful_conditions.append(full)
    has_condition = bool(meaningful_conditions)

    # 1. Negation / exclusion polarity must never be reversed.
    if (has_negation or has_exclusion) and claim.polarity == Polarity.POSITIVE:
        failures.append("polarity_reversed")
    if not (has_negation or has_exclusion) and claim.polarity == Polarity.NEGATIVE:
        failures.append("negation_fabricated")

    # 2. Exceptions ("except", "unless") must not be silently dropped.
    if has_exception:
        has_except_cond = any(
            cond.condition_type in (ConditionType.EXCEPT, ConditionType.UNLESS)
            for cond in claim.conditions
        )
        if not has_except_cond:
            failures.append("exception_dropped")

    # 3. Conditions ("if", "when", "before", "after", ...) must not be silently dropped.
    if has_condition and not claim.conditions:
        failures.append("condition_dropped")

    # 4. Future / optional / excluded phrases cannot be promoted to CURRENT committed phase.
    if has_exclusion and not has_exception and claim.phase == Phase.CURRENT:
        failures.append("exclusion_promoted_to_current")
    if (has_future or has_optional) and claim.phase == Phase.CURRENT:
        failures.append("phase_promoted_to_current")

    return failures


def _check_object_grounding(claim: RequirementClaim, quote: str) -> list[str]:
    if not claim.object:
        return []
    # Allow structured synthetic descriptors derived directly from quote keywords
    # (e.g. "design direction (modern, clean)", "preferred completion target", "client can update").
    lower_obj = claim.object.lower()
    if lower_obj.startswith(
        (
            "design direction (",
            "preferred completion target",
            "client can ",
            "tell client ",
        )
    ):
        return []
    # Require at least one content token of a multi-word object (or exact token) in quote.
    obj_tokens = [tok for tok in _WORD_RE.findall(lower_obj) if len(tok) > 1]
    quote_lower = quote.lower()
    if obj_tokens and not any(tok in quote_lower for tok in obj_tokens):
        return ["object_ungrounded"]
    return []


def verify_claims_independently(
    *,
    source: SourceRecord,
    candidates: tuple[VerificationCandidate, ...],
    evidence_spans: tuple[EvidenceSpan, ...],
    conflicts: tuple[ConflictRecord, ...] = (),
) -> VerificationResult:
    """Independently verify every candidate against the immutable SourceRecord."""
    span_map = {span.span_id: span for span in evidence_spans}
    unresolved_conflicts_by_claim: dict[str, list[str]] = {}
    all_conflicts_by_claim: dict[str, list[str]] = {}

    for conflict in conflicts:
        for cid in conflict.claim_ids:
            all_conflicts_by_claim.setdefault(cid, []).append(conflict.conflict_id)
            if conflict.status == ConflictStatus.UNRESOLVED:
                unresolved_conflicts_by_claim.setdefault(cid, []).append(conflict.conflict_id)

    assessments: list[ClaimAssessment] = []
    confirmed_ids: list[str] = []
    downgraded_ids: list[str] = []
    rejected_ids: list[str] = []

    for cand in candidates:
        claim = cand.claim
        prov = verify_claim_provenance(claim, source=source, span_map=span_map)

        semantic_failures: list[str] = []
        if not prov.valid:
            semantic_failures.extend(prov.reason_codes)
        else:
            quote = prov.combined_quote
            semantic_failures.extend(_check_owner_preservation(claim, quote))
            semantic_failures.extend(_check_quantities_preserved(claim, quote))
            semantic_failures.extend(_check_dates_preserved(claim, quote))
            semantic_failures.extend(_check_polarity_conditions_and_phase(claim, quote))
            semantic_failures.extend(_check_object_grounding(claim, quote))

        unresolved_ids = unresolved_conflicts_by_claim.get(claim.claim_id, [])
        status, verifier_passed, reason_codes = decide_confirmation_status(
            claim=claim,
            provenance_valid=prov.valid,
            semantic_failures=tuple(dict.fromkeys(semantic_failures)),
            has_unresolved_conflict=bool(unresolved_ids),
            has_ambiguous_reference=cand.has_ambiguous_reference,
            is_vague_timing=cand.is_vague_timing,
            has_processing_failure=cand.has_processing_failure,
            extra_reason_codes=cand.extra_reason_codes,
        )

        # Preserve model/parser extraction_confidence as informational only (never overrides gate).
        assessment = ClaimAssessment(
            claim_id=claim.claim_id,
            extraction_confidence=cand.extraction_confidence,
            confirmation_status=status,
            ambiguity_reason=(
                reason_codes[0] if status.value in {"unclear", "inferred", "rejected"} else None
            ),
            conflict_ids=tuple(all_conflicts_by_claim.get(claim.claim_id, ())),
            route_used=cand.route_used,
            verifier_passed=verifier_passed,
            reason_codes=reason_codes,
        )
        assessments.append(assessment)

        if status.value == "confirmed":
            confirmed_ids.append(claim.claim_id)
        elif status.value == "rejected":
            rejected_ids.append(claim.claim_id)
        else:
            downgraded_ids.append(claim.claim_id)

    return VerificationResult(
        assessments=tuple(assessments),
        confirmed_claim_ids=tuple(confirmed_ids),
        downgraded_claim_ids=tuple(downgraded_ids),
        rejected_claim_ids=tuple(rejected_ids),
    )
