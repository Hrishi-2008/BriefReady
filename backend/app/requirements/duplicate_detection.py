"""Conservative duplicate candidate detection using deterministic keys + RapidFuzz."""

from rapidfuzz import fuzz

from app.requirements.models import DuplicateCandidate, NormalizedClaim
from app.schemas import RequirementClaim


def _compare_merge_safety(a: NormalizedClaim, b: NormalizedClaim) -> tuple[bool, tuple[str, ...]]:
    """Verify full agreement across actor, action, scope, owner, phase, conditions, quantity."""
    ca, cb = a.claim, b.claim
    reasons: list[str] = []

    if (ca.actor or "").strip().lower() != (cb.actor or "").strip().lower():
        reasons.append("actor_mismatch")
    if ca.owner != cb.owner:
        reasons.append("owner_mismatch")
    if a.normalized_action != b.normalized_action:
        reasons.append("action_mismatch")
    if a.subject_key != b.subject_key:
        reasons.append("object_or_scope_mismatch")
    if ca.phase != cb.phase:
        reasons.append("phase_mismatch")
    if ca.polarity != cb.polarity:
        reasons.append("polarity_mismatch")

    cond_a = sorted(
        (c.condition_type.value, c.polarity.value, (c.scope or c.condition_text).strip().lower())
        for c in ca.conditions
    )
    cond_b = sorted(
        (c.condition_type.value, c.polarity.value, (c.scope or c.condition_text).strip().lower())
        for c in cb.conditions
    )
    if cond_a != cond_b:
        reasons.append("conditions_mismatch")

    if ca.quantity != cb.quantity:
        # Compare structured numeric meaning rather than raw phrasing.
        qa, qb = ca.quantity, cb.quantity
        if (
            qa is None
            or qb is None
            or qa.operator != qb.operator
            or qa.value != qb.value
            or qa.max_value != qb.max_value
            or qa.unit != qb.unit
            or qa.currency != qb.currency
        ):
            reasons.append("quantity_mismatch")

    if ca.normalized_date != cb.normalized_date or (
        ca.normalized_date is None
        and cb.normalized_date is None
        and (ca.raw_date_text or "").lower() != (cb.raw_date_text or "").lower()
    ):
        reasons.append("date_mismatch")

    return (len(reasons) == 0), tuple(reasons)


def propose_duplicate_candidates(
    normalized_claims: tuple[NormalizedClaim, ...],
    *,
    similarity_threshold: float = 78.0,
) -> tuple[DuplicateCandidate, ...]:
    """Propose candidate duplicate pairs via RapidFuzz; never merge on similarity alone."""
    proposals: list[DuplicateCandidate] = []
    pair_idx = 0

    for i in range(len(normalized_claims)):
        for j in range(i + 1, len(normalized_claims)):
            a = normalized_claims[i]
            b = normalized_claims[j]
            if not a.matching_text or not b.matching_text:
                continue

            if a.deterministic_merge_key == b.deterministic_merge_key:
                score = 100.0
            else:
                score = float(fuzz.token_set_ratio(a.matching_text, b.matching_text))

            if score < similarity_threshold:
                continue

            safe, block_reasons = _compare_merge_safety(a, b)
            proposals.append(
                DuplicateCandidate(
                    candidate_id=f"dup-{pair_idx}",
                    claim_id_a=a.claim.claim_id,
                    claim_id_b=b.claim.claim_id,
                    similarity_score=round(score, 2),
                    safe_to_merge=safe,
                    block_reasons=block_reasons,
                )
            )
            pair_idx += 1

    return tuple(proposals)


def merge_safe_duplicates(
    normalized_claims: tuple[NormalizedClaim, ...],
    candidates: tuple[DuplicateCandidate, ...],
) -> tuple[RequirementClaim, ...]:
    """Merge ONLY candidates marked safe_to_merge, retaining all original evidence_span_ids."""
    parent: dict[str, str] = {nc.claim.claim_id: nc.claim.claim_id for nc in normalized_claims}
    claim_by_id = {nc.claim.claim_id: nc.claim for nc in normalized_claims}

    def find(cid: str) -> str:
        while parent[cid] != cid:
            parent[cid] = parent[parent[cid]]
            cid = parent[cid]
        return cid

    for cand in candidates:
        if not cand.safe_to_merge:
            continue
        ra, rb = find(cand.claim_id_a), find(cand.claim_id_b)
        if ra != rb:
            # Keep the earlier claim ID as canonical representative.
            parent[rb] = ra

    groups: dict[str, list[RequirementClaim]] = {}
    for nc in normalized_claims:
        root = find(nc.claim.claim_id)
        groups.setdefault(root, []).append(nc.claim)

    merged: list[RequirementClaim] = []
    for root, members in groups.items():
        base = claim_by_id[root]
        if len(members) == 1:
            merged.append(base)
            continue

        all_spans: list[str] = []
        seen_spans: set[str] = set()
        all_deps: list[str] = []
        for member in members:
            for sp_id in member.evidence_span_ids:
                if sp_id not in seen_spans:
                    seen_spans.add(sp_id)
                    all_spans.append(sp_id)
            for dep in member.depends_on_claim_ids:
                if dep != base.claim_id and dep not in all_deps:
                    all_deps.append(dep)

        merged.append(
            base.model_copy(
                update={
                    "evidence_span_ids": tuple(all_spans),
                    "depends_on_claim_ids": tuple(all_deps),
                }
            )
        )

    return tuple(merged)
