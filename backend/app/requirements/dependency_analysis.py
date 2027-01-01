"""Explicit ownership partitioning and source-supported dependency mapping."""

import re

from app.requirements.models import DependencyEdge, DependencyMap
from app.schemas import OwnerType, RequirementClaim

_SEQUENTIAL_BLOCKER_RE = re.compile(
    r"\b(?:once|after|when)\s+(?:we|the\s+client|you)\s+"
    r"(?:send|provide|supply|share|upload|approve|confirm)\b",
    re.IGNORECASE,
)


def build_dependency_map(
    claims: tuple[RequirementClaim, ...],
    *,
    evidence_text_by_span: dict[str, str] | None = None,
) -> DependencyMap:
    """Separate builder vs client ownership and capture only explicit prerequisite edges."""
    evidence_map = evidence_text_by_span or {}

    builder_ids: list[str] = []
    client_ids: list[str] = []
    other_ids: list[str] = []

    claim_by_id = {claim.claim_id: claim for claim in claims}
    edges: list[DependencyEdge] = []
    seen_edges: set[tuple[str, str]] = set()

    for claim in claims:
        if claim.owner == OwnerType.BUILDER:
            builder_ids.append(claim.claim_id)
        elif claim.owner == OwnerType.CLIENT:
            client_ids.append(claim.claim_id)
        else:
            other_ids.append(claim.claim_id)

        # Preserve explicit depends_on_claim_ids already attached to a claim.
        for dep_id in claim.depends_on_claim_ids:
            if dep_id in claim_by_id and (dep_id, claim.claim_id) not in seen_edges:
                seen_edges.add((dep_id, claim.claim_id))
                edges.append(
                    DependencyEdge(
                        from_claim_id=dep_id,
                        to_claim_id=claim.claim_id,
                        relation="explicit_dependency",
                        reason="Claim explicitly declares dependency on prerequisite claim.",
                    )
                )

    # Detect explicit sequential client-input blockers (e.g., "after we send photos").
    for builder_claim in claims:
        if builder_claim.owner != OwnerType.BUILDER:
            continue
        combined_text = " ".join(
            evidence_map.get(sp_id, "") for sp_id in builder_claim.evidence_span_ids
        )
        if not _SEQUENTIAL_BLOCKER_RE.search(combined_text):
            continue
        for client_id in client_ids:
            client_claim = claim_by_id[client_id]
            client_obj = (client_claim.object or "").lower()
            if (
                client_obj
                and client_obj in combined_text.lower()
                and (client_id, builder_claim.claim_id) not in seen_edges
            ):
                seen_edges.add((client_id, builder_claim.claim_id))
                edges.append(
                    DependencyEdge(
                        from_claim_id=client_id,
                        to_claim_id=builder_claim.claim_id,
                        relation="client_input_blocker",
                        reason=f"Builder task explicitly awaits client input '{client_obj}'.",
                    )
                )

    return DependencyMap(
        builder_claim_ids=tuple(builder_ids),
        client_claim_ids=tuple(client_ids),
        other_claim_ids=tuple(other_ids),
        edges=tuple(edges),
    )
