"""Tests for safe normalization and conservative RapidFuzz duplicate detection."""

from decimal import Decimal

from app.requirements.duplicate_detection import (
    merge_safe_duplicates,
    propose_duplicate_candidates,
)
from app.requirements.normalization import normalize_claims
from app.schemas import (
    ConditionClause,
    ConditionType,
    OwnerType,
    Phase,
    Polarity,
    QuantityOperator,
    QuantityValue,
    RequirementClaim,
)


def _claim(
    cid: str,
    span_id: str,
    *,
    actor: str = "builder",
    action: str = "build",
    obj: str = "contact form",
    owner: OwnerType = OwnerType.BUILDER,
    phase: Phase = Phase.CURRENT,
    polarity: Polarity = Polarity.POSITIVE,
    quantity: QuantityValue | None = None,
    conditions: tuple[ConditionClause, ...] = (),
) -> RequirementClaim:
    return RequirementClaim(
        claim_id=cid,
        source_id="src-1",
        revision_id="rev-1",
        actor=actor,
        action=action,
        object=obj,
        owner=owner,
        phase=phase,
        polarity=polarity,
        quantity=quantity,
        conditions=conditions,
        evidence_span_ids=(span_id,),
    )


def test_identical_meaning_paraphrases_merge_and_preserve_all_spans() -> None:
    c1 = _claim("clm-1", "sp-1", action="build", obj="a contact form")
    c2 = _claim("clm-2", "sp-2", action="create", obj="the contact form")
    normalized = normalize_claims((c1, c2))
    candidates = propose_duplicate_candidates(normalized)

    assert len(candidates) == 1
    assert candidates[0].safe_to_merge is True
    assert candidates[0].similarity_score == 100.0

    merged = merge_safe_duplicates(normalized, candidates)
    assert len(merged) == 1
    assert merged[0].evidence_span_ids == ("sp-1", "sp-2")


def test_customer_vs_staff_login_never_merges_despite_high_similarity() -> None:
    c1 = _claim("clm-1", "sp-1", action="add", obj="customer login")
    c2 = _claim("clm-2", "sp-2", action="add", obj="staff login")
    normalized = normalize_claims((c1, c2))
    candidates = propose_duplicate_candidates(normalized, similarity_threshold=50.0)

    assert len(candidates) == 1
    assert candidates[0].safe_to_merge is False
    assert "object_or_scope_mismatch" in candidates[0].block_reasons

    merged = merge_safe_duplicates(normalized, candidates)
    assert len(merged) == 2


def test_different_owner_phase_condition_or_quantity_blocks_merge() -> None:
    q5 = QuantityValue(
        raw_text="up to 5 pages", operator=QuantityOperator.UP_TO, value=Decimal("5"), unit="pages"
    )
    q7 = QuantityValue(
        raw_text="up to 7 pages", operator=QuantityOperator.UP_TO, value=Decimal("7"), unit="pages"
    )
    cond_staff = (
        ConditionClause(
            condition_type=ConditionType.EXCEPT,
            condition_text="except staff",
            polarity=Polarity.POSITIVE,
            scope="staff",
        ),
    )

    pairs = [
        (_claim("a1", "s1", owner=OwnerType.BUILDER), _claim("a2", "s2", owner=OwnerType.CLIENT)),
        (_claim("b1", "s1", phase=Phase.CURRENT), _claim("b2", "s2", phase=Phase.FUTURE)),
        (_claim("c1", "s1", obj="login"), _claim("c2", "s2", obj="login", conditions=cond_staff)),
        (
            _claim("d1", "s1", obj="pages", quantity=q5),
            _claim("d2", "s2", obj="pages", quantity=q7),
        ),
    ]
    for first, second in pairs:
        norm = normalize_claims((first, second))
        cands = propose_duplicate_candidates(norm, similarity_threshold=50.0)
        assert len(cands) == 1
        assert cands[0].safe_to_merge is False
        assert len(merge_safe_duplicates(norm, cands)) == 2
