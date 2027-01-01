"""Configurable deterministic question prioritisation weights."""

from pydantic import Field

from app.schemas.source import ContractBase


class PriorityWeights(ContractBase):
    """Weights for P(q) = w_s * S + w_c * C + w_t * T + w_u * U.

    This is a deterministic prioritisation score (NOT a probability).
    """

    scope: float = Field(default=0.35, ge=0.0)
    cost: float = Field(default=0.30, ge=0.0)
    timing: float = Field(default=0.25, ge=0.0)
    uncertainty: float = Field(default=0.10, ge=0.0)


DEFAULT_PRIORITY_WEIGHTS = PriorityWeights()


def compute_priority_score(
    *,
    scope_impact: float,
    cost_impact: float,
    timing_impact: float,
    uncertainty_impact: float,
    weights: PriorityWeights = DEFAULT_PRIORITY_WEIGHTS,
) -> float:
    """Compute weighted deterministic priority score rounded cleanly."""
    score = (
        weights.scope * scope_impact
        + weights.cost * cost_impact
        + weights.timing * timing_impact
        + weights.uncertainty * uncertainty_impact
    )
    return round(max(0.0, score), 4)
