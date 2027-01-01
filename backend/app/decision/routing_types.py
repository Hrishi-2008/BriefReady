"""Typed routing outcomes, policy controls, and advisory inference result models."""

from enum import StrEnum

from pydantic import Field

from app.schemas import RouteUsed
from app.schemas.source import ContractBase, SafeId


class RouteOutcome(StrEnum):
    """Per-claim or per-pair routing outcome produced by the decision engine."""

    DETERMINISTIC_ACCEPTED = "deterministic_accepted"
    SEMANTIC_DUPLICATE_REVIEW = "semantic_duplicate_review"
    NLI_CONFLICT_REVIEW = "nli_conflict_review"
    LOCAL_LLM_INTERPRETATION = "local_llm_interpretation"
    MISSING = "missing"
    UNCLEAR = "unclear"
    TECHNICAL_FAILURE = "technical_failure"


class NLILabel(StrEnum):
    """Advisory natural-language inference label for a claim pair."""

    ENTAILMENT = "entailment"
    CONTRADICTION = "contradiction"
    NEUTRAL = "neutral"


class ModelCallStatus(StrEnum):
    """Truthful operational outcome for an optional specialist model call."""

    OK = "ok"
    UNAVAILABLE = "unavailable"
    TIMEOUT = "timeout"
    INVALID_OUTPUT = "invalid_output"
    MEMORY_ERROR = "memory_error"


class RoutingPolicy(ContractBase):
    """Configurable routing bounds (initial trial defaults pending Stage 14 evaluation)."""

    enable_semantic_similarity: bool = False
    enable_nli: bool = False
    enable_local_llm: bool = False
    nli_pair_cap: int = Field(default=6, ge=0, le=50)
    semantic_pair_cap: int = Field(default=10, ge=0, le=50)
    # Starting trial thresholds — tune only against Stage 14 labelled benchmark (never holdout).
    lexical_duplicate_threshold: float = Field(default=78.0, ge=0.0, le=100.0)
    semantic_duplicate_threshold: float = Field(default=0.82, ge=0.0, le=1.0)
    nli_advisory_threshold: float = Field(default=0.75, ge=0.0, le=1.0)


class SemanticSimilarityResult(ContractBase):
    """Advisory embedding-similarity result (never authorizes merging by itself)."""

    status: ModelCallStatus
    score: float | None = Field(default=None, ge=0.0, le=1.0)
    error_code: SafeId | None = None


class NLIResult(ContractBase):
    """Advisory NLI finding for one claim pair (never resolves conflicts by itself)."""

    status: ModelCallStatus
    label: NLILabel | None = None
    score: float | None = Field(default=None, ge=0.0, le=1.0)
    error_code: SafeId | None = None


class ClaimRouteDecision(ContractBase):
    """Routing decision and reason codes for a single candidate claim."""

    claim_id: SafeId
    outcome: RouteOutcome
    route_used: RouteUsed
    reason_codes: tuple[SafeId, ...] = ()
    advisory_note: str | None = Field(default=None, max_length=300)


class PairRouteDecision(ContractBase):
    """Routing outcome for a candidate duplicate or conflict claim pair."""

    claim_id_a: SafeId
    claim_id_b: SafeId
    outcome: RouteOutcome
    route_used: RouteUsed
    reason_codes: tuple[SafeId, ...] = ()
    nli_label: NLILabel | None = None
    advisory_score: float | None = Field(default=None, ge=0.0, le=1.0)
    model_status: ModelCallStatus | None = None


class RoutingResult(ContractBase):
    """Full per-request routing trace, eligible model queues, and safe invocation metrics."""

    claim_decisions: tuple[ClaimRouteDecision, ...] = ()
    pair_decisions: tuple[PairRouteDecision, ...] = ()
    eligible_llm_claim_ids: tuple[SafeId, ...] = ()
    semantic_invocations: int = Field(default=0, ge=0)
    nli_invocations: int = Field(default=0, ge=0)
    warnings: tuple[SafeId, ...] = ()
    routing_ms: float = Field(default=0.0, ge=0.0)
