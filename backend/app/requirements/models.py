"""Typed internal models for Stage 07 requirement intelligence."""

from dataclasses import dataclass

from pydantic import Field, model_validator

from app.schemas import ConflictRecord, DecisionRecord, RequirementClaim
from app.schemas.source import ContractBase, SafeId


class DuplicateCandidate(ContractBase):
    """Lexical similarity proposal ONLY — never permission to auto-merge."""

    candidate_id: SafeId
    claim_id_a: SafeId
    claim_id_b: SafeId
    similarity_score: float = Field(ge=0.0, le=100.0)
    safe_to_merge: bool
    block_reasons: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_distinct_claims(self) -> "DuplicateCandidate":
        if self.claim_id_a == self.claim_id_b:
            raise ValueError("DuplicateCandidate claim IDs must be distinct.")
        return self


class ChecklistItemSpec(ContractBase):
    """One validated entry inside a versioned YAML project checklist."""

    field_key: SafeId
    question: str = Field(min_length=1, max_length=500)
    reason: str = Field(min_length=1, max_length=500)
    match_keywords: tuple[str, ...] = Field(min_length=1, max_length=50)
    suppression_keywords: tuple[str, ...] = Field(default=(), max_length=50)
    scope_impact: float = Field(default=0.5, ge=0.0, le=1.0)
    cost_impact: float = Field(default=0.5, ge=0.0, le=1.0)
    timing_impact: float = Field(default=0.5, ge=0.0, le=1.0)
    depends_on: tuple[SafeId, ...] = Field(default=(), max_length=20)


class ChecklistDefinition(ContractBase):
    """Validated versioned YAML project-type checklist."""

    checklist_id: SafeId
    version: str = Field(min_length=1, max_length=32)
    project_type: SafeId
    description: str = Field(min_length=1, max_length=500)
    detection_keywords: tuple[str, ...] = Field(default=(), max_length=50)
    items: tuple[ChecklistItemSpec, ...] = Field(min_length=1, max_length=100)


class DependencyEdge(ContractBase):
    """Explicitly supported prerequisite link between two extracted claims."""

    from_claim_id: SafeId
    to_claim_id: SafeId
    relation: str = Field(min_length=1, max_length=64)
    reason: str = Field(min_length=1, max_length=300)

    @model_validator(mode="after")
    def validate_not_self_edge(self) -> "DependencyEdge":
        if self.from_claim_id == self.to_claim_id:
            raise ValueError("DependencyEdge cannot reference the same claim on both ends.")
        return self


class DependencyMap(ContractBase):
    """Explicit ownership partition and dependency edges (never infers new work)."""

    builder_claim_ids: tuple[SafeId, ...] = ()
    client_claim_ids: tuple[SafeId, ...] = ()
    other_claim_ids: tuple[SafeId, ...] = ()
    edges: tuple[DependencyEdge, ...] = ()


@dataclass(frozen=True)
class NormalizedClaim:
    """RequirementClaim paired with matching-only normalized keys (source quote untouched)."""

    claim: RequirementClaim
    normalized_action: str
    normalized_object: str
    subject_key: str
    matching_text: str
    deterministic_merge_key: str
    order_index: int


@dataclass(frozen=True)
class RequirementIntelligenceResult:
    """Aggregated deterministic output of Stage 07 requirement intelligence."""

    normalized_claims: tuple[NormalizedClaim, ...]
    merged_claims: tuple[RequirementClaim, ...]
    duplicate_candidates: tuple[DuplicateCandidate, ...]
    conflicts: tuple[ConflictRecord, ...]
    selected_checklist_id: str
    missing_decisions: tuple[DecisionRecord, ...]
    dependency_map: DependencyMap
