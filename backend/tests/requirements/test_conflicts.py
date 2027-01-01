"""Tests for deterministic numeric, date, polarity, and explicit-correction conflicts."""

from datetime import date
from decimal import Decimal

from app.requirements.conflict_detection import detect_conflicts
from app.requirements.normalization import normalize_claims
from app.schemas import (
    ConflictStatus,
    ConflictType,
    OwnerType,
    Phase,
    Polarity,
    QuantityOperator,
    QuantityValue,
    RequirementClaim,
)


def _qty_claim(
    cid: str,
    span_id: str,
    raw: str,
    op: QuantityOperator,
    val: str,
    *,
    obj: str = "pages",
    unit: str | None = "pages",
    currency: str | None = None,
    phase: Phase = Phase.CURRENT,
    owner: OwnerType = OwnerType.BUILDER,
) -> RequirementClaim:
    return RequirementClaim(
        claim_id=cid,
        source_id="src-1",
        revision_id="rev-1",
        action="build",
        object=obj,
        quantity=QuantityValue(
            raw_text=raw,
            operator=op,
            value=Decimal(val),
            unit=unit,
            currency=currency,
        ),
        phase=phase,
        owner=owner,
        evidence_span_ids=(span_id,),
    )


def test_unresolved_numeric_conflict_preserves_both_claims() -> None:
    c1 = _qty_claim("clm-1", "sp-1", "up to 5 pages", QuantityOperator.UP_TO, "5")
    c2 = _qty_claim("clm-2", "sp-2", "at least 8 pages", QuantityOperator.AT_LEAST, "8")
    conflicts = detect_conflicts(
        normalize_claims((c1, c2)),
        evidence_text_by_span={"sp-1": "Build up to 5 pages.", "sp-2": "Need at least 8 pages."},
    )
    assert len(conflicts) == 1
    assert conflicts[0].conflict_type == ConflictType.QUANTITY
    assert conflicts[0].status == ConflictStatus.UNRESOLVED
    assert conflicts[0].claim_ids == ("clm-1", "clm-2")
    assert conflicts[0].winning_claim_id is None


def test_explicit_correction_links_winner_and_keeps_both_spans() -> None:
    c1 = _qty_claim("clm-1", "sp-1", "five pages", QuantityOperator.EXACT, "5")
    c2 = _qty_claim("clm-2", "sp-2", "seven pages", QuantityOperator.EXACT, "7")
    conflicts = detect_conflicts(
        normalize_claims((c1, c2)),
        evidence_text_by_span={"sp-1": "Five pages.", "sp-2": "Actually, make that seven pages."},
    )
    assert len(conflicts) == 1
    assert conflicts[0].conflict_type == ConflictType.CORRECTION
    assert conflicts[0].status == ConflictStatus.RESOLVED_BY_CORRECTION
    assert conflicts[0].winning_claim_id == "clm-2"
    assert conflicts[0].claim_ids == ("clm-1", "clm-2")


def test_different_phase_or_unit_is_not_a_conflict() -> None:
    current_5 = _qty_claim("c1", "s1", "5 pages", QuantityOperator.EXACT, "5", phase=Phase.CURRENT)
    future_10 = _qty_claim("c2", "s2", "10 pages", QuantityOperator.EXACT, "10", phase=Phase.FUTURE)
    budget = _qty_claim(
        "c3",
        "s3",
        "INR 50,000",
        QuantityOperator.UNDER,
        "50000",
        obj="budget",
        unit=None,
        currency="INR",
    )
    conflicts = detect_conflicts(normalize_claims((current_5, future_10, budget)))
    assert conflicts == ()


def test_date_conflict_and_polarity_conflict() -> None:
    d1 = RequirementClaim(
        claim_id="d1",
        source_id="src-1",
        revision_id="rev-1",
        action="launch",
        object="site",
        normalized_date=date(2027, 2, 1),
        phase=Phase.CURRENT,
        owner=OwnerType.BUILDER,
        evidence_span_ids=("sd1",),
    )
    d2 = d1.model_copy(
        update={
            "claim_id": "d2",
            "normalized_date": date(2027, 3, 1),
            "evidence_span_ids": ("sd2",),
        }
    )
    date_conflicts = detect_conflicts(normalize_claims((d1, d2)))
    assert len(date_conflicts) == 1
    assert date_conflicts[0].conflict_type == ConflictType.DATE

    p_yes = RequirementClaim(
        claim_id="p1",
        source_id="src-1",
        revision_id="rev-1",
        action="add",
        object="payments",
        polarity=Polarity.POSITIVE,
        phase=Phase.CURRENT,
        owner=OwnerType.BUILDER,
        evidence_span_ids=("sp1",),
    )
    p_no = p_yes.model_copy(
        update={"claim_id": "p2", "polarity": Polarity.NEGATIVE, "evidence_span_ids": ("sp2",)}
    )
    pol_conflicts = detect_conflicts(normalize_claims((p_yes, p_no)))
    assert len(pol_conflicts) == 1
    assert pol_conflicts[0].conflict_type == ConflictType.POLARITY
