"""Deterministic numeric, date, polarity, and explicit-correction conflict detection."""

import re
from decimal import Decimal

from app.requirements.models import NormalizedClaim
from app.schemas import (
    ConflictRecord,
    ConflictStatus,
    ConflictType,
    OwnerType,
    QuantityOperator,
    QuantityValue,
    RouteUsed,
)

_CORRECTION_RE = re.compile(
    r"\b(?:actually|instead|correction|sorry|make\s+that|changed?\s+to|revised?\s+to|"
    r"updated?\s+to|scratch\s+that|no,\s+make\s+it)\b",
    re.IGNORECASE,
)


def _quantity_bounds(q: QuantityValue) -> tuple[Decimal | None, Decimal | None]:
    """Convert a QuantityValue to an inclusive/effective [low, high] interval if possible."""
    if q.value is None:
        return None, None
    if q.operator == QuantityOperator.EXACT:
        return q.value, q.value
    if q.operator == QuantityOperator.UP_TO:
        return Decimal(0), q.value
    if q.operator == QuantityOperator.UNDER:
        return Decimal(0), q.value - Decimal("0.0001")
    if q.operator == QuantityOperator.AT_LEAST:
        return q.value, None
    if q.operator == QuantityOperator.OVER:
        return q.value + Decimal("0.0001"), None
    if q.operator == QuantityOperator.RANGE and q.max_value is not None:
        return q.value, q.max_value
    return None, None


def _quantities_conflict(qa: QuantityValue, qb: QuantityValue) -> bool:
    """Return True iff two same-unit/same-currency quantities cannot both be satisfied."""
    if (qa.currency or "").upper() != (qb.currency or "").upper():
        return False
    if (qa.unit or "").lower() != (qb.unit or "").lower():
        # Singular/plural alignment for unit words (e.g. page vs pages).
        ua = (qa.unit or "").lower().rstrip("s")
        ub = (qb.unit or "").lower().rstrip("s")
        if ua != ub:
            return False

    low_a, high_a = _quantity_bounds(qa)
    low_b, high_b = _quantity_bounds(qb)
    if low_a is None and high_a is None:
        return False
    if low_b is None and high_b is None:
        return False

    # Check if intervals [low_a, high_a] and [low_b, high_b] are disjoint.
    if high_a is not None and low_b is not None and high_a < low_b:
        return True
    return high_b is not None and low_a is not None and high_b < low_a


def _has_correction_cue(later_claim: NormalizedClaim, evidence_text: dict[str, str]) -> bool:
    for span_id in later_claim.claim.evidence_span_ids:
        quote = evidence_text.get(span_id, "")
        if _CORRECTION_RE.search(quote):
            return True
    return False


def _same_subject_and_scope(a: NormalizedClaim, b: NormalizedClaim) -> bool:
    """Require matching subject, owner, and phase before flagging contradiction."""
    if not a.subject_key or not b.subject_key:
        return False
    if a.subject_key != b.subject_key:
        return False
    if a.claim.owner != b.claim.owner:
        return False
    return a.claim.phase == b.claim.phase


def _unit_or_currency_key(q: QuantityValue) -> str:
    if q.currency:
        return f"currency:{q.currency.lower()}"
    if q.unit:
        return f"unit:{q.unit.lower().rstrip('s')}"
    return ""


def detect_conflicts(
    normalized_claims: tuple[NormalizedClaim, ...],
    *,
    evidence_text_by_span: dict[str, str] | None = None,
) -> tuple[ConflictRecord, ...]:
    """Detect deterministic quantity, date, polarity, and correction conflicts."""
    evidence_map = evidence_text_by_span or {}
    conflicts: list[ConflictRecord] = []
    idx = 0

    for i in range(len(normalized_claims)):
        for j in range(i + 1, len(normalized_claims)):
            first = normalized_claims[i]
            second = normalized_claims[j]
            earlier, later = (
                (first, second) if first.order_index <= second.order_index else (second, first)
            )
            ca, cb = earlier.claim, later.claim
            is_correction = _has_correction_cue(later, evidence_map)

            # 1. Numeric/range/currency conflicts on same subject OR explicit same unit/currency.
            if ca.quantity is not None and cb.quantity is not None:
                same_metric = bool(_unit_or_currency_key(ca.quantity)) and (
                    _unit_or_currency_key(ca.quantity) == _unit_or_currency_key(cb.quantity)
                )
                owners_compatible = (
                    ca.owner == cb.owner
                    or ca.owner == OwnerType.UNKNOWN
                    or cb.owner == OwnerType.UNKNOWN
                )
                same_scope = owners_compatible and ca.phase == cb.phase
                if (same_scope and (_same_subject_and_scope(earlier, later) or same_metric)) and (
                    _quantities_conflict(ca.quantity, cb.quantity)
                ):
                    if is_correction:
                        conflicts.append(
                            ConflictRecord(
                                conflict_id=f"cf-{idx}",
                                conflict_type=ConflictType.CORRECTION,
                                status=ConflictStatus.RESOLVED_BY_CORRECTION,
                                claim_ids=(ca.claim_id, cb.claim_id),
                                summary=(
                                    f"Explicit correction updated '{ca.quantity.raw_text}' to "
                                    f"'{cb.quantity.raw_text}'."
                                ),
                                route_used=RouteUsed.DETERMINISTIC,
                                winning_claim_id=cb.claim_id,
                                reason_codes=("explicit_correction", "numeric_update"),
                            )
                        )
                    else:
                        conflicts.append(
                            ConflictRecord(
                                conflict_id=f"cf-{idx}",
                                conflict_type=ConflictType.QUANTITY,
                                status=ConflictStatus.UNRESOLVED,
                                claim_ids=(ca.claim_id, cb.claim_id),
                                summary=(
                                    f"Incompatible quantities: '{ca.quantity.raw_text}' vs "
                                    f"'{cb.quantity.raw_text}'."
                                ),
                                route_used=RouteUsed.DETERMINISTIC,
                                reason_codes=("quantity_conflict",),
                            )
                        )
                    idx += 1
                    continue

            # 2. Explicit date conflicts for the same action/subject/owner/phase.
            if (
                ca.normalized_date is not None
                and cb.normalized_date is not None
                and ca.normalized_date != cb.normalized_date
                and ca.owner == cb.owner
                and ca.phase == cb.phase
                and (earlier.normalized_action == later.normalized_action)
                and (earlier.subject_key == later.subject_key)
            ):
                if is_correction:
                    conflicts.append(
                        ConflictRecord(
                            conflict_id=f"cf-{idx}",
                            conflict_type=ConflictType.CORRECTION,
                            status=ConflictStatus.RESOLVED_BY_CORRECTION,
                            claim_ids=(ca.claim_id, cb.claim_id),
                            summary=(
                                f"Explicit correction changed date from {ca.normalized_date} "
                                f"to {cb.normalized_date}."
                            ),
                            route_used=RouteUsed.DETERMINISTIC,
                            winning_claim_id=cb.claim_id,
                            reason_codes=("explicit_correction", "date_update"),
                        )
                    )
                else:
                    conflicts.append(
                        ConflictRecord(
                            conflict_id=f"cf-{idx}",
                            conflict_type=ConflictType.DATE,
                            status=ConflictStatus.UNRESOLVED,
                            claim_ids=(ca.claim_id, cb.claim_id),
                            summary=(
                                f"Conflicting dates: {ca.normalized_date} vs {cb.normalized_date}."
                            ),
                            route_used=RouteUsed.DETERMINISTIC,
                            reason_codes=("date_conflict",),
                        )
                    )
                idx += 1
                continue

            # 3. Direct polarity conflict on same subject and owner.
            if (
                earlier.subject_key
                and earlier.subject_key == later.subject_key
                and ca.owner == cb.owner
                and ca.polarity != cb.polarity
            ):
                # Ignore cases where one statement is a conditional/optional variant.
                conflicts.append(
                    ConflictRecord(
                        conflict_id=f"cf-{idx}",
                        conflict_type=ConflictType.POLARITY,
                        status=ConflictStatus.UNRESOLVED,
                        claim_ids=(ca.claim_id, cb.claim_id),
                        summary=(
                            f"Opposing polarity on '{earlier.subject_key}' "
                            f"({ca.polarity.value} vs {cb.polarity.value})."
                        ),
                        route_used=RouteUsed.DETERMINISTIC,
                        reason_codes=("polarity_conflict",),
                    )
                )
                idx += 1

    return tuple(conflicts)
