"""Optional specialist model protocols and truthful unavailable default adapters.

Heavy ML packages (`torch`, `transformers`, `sentence-transformers`) are NOT installed
because Stage 07 deterministic benchmarks have not yet demonstrated a recurring gap
that justifies them. Real adapters can implement these protocols once justified.
"""

from typing import Protocol

from app.decision.routing_types import (
    ModelCallStatus,
    NLIResult,
    SemanticSimilarityResult,
)


class SemanticSimilarityProvider(Protocol):
    """Optional lazy provider scoring similarity between two normalized claim texts."""

    def score_pair(self, text_a: str, text_b: str) -> SemanticSimilarityResult:
        """Return an advisory similarity score in [0, 1] or a truthful failure status."""
        ...


class NLIProvider(Protocol):
    """Optional lazy provider evaluating logical relationship for one claim pair."""

    def classify_pair(self, premise: str, hypothesis: str) -> NLIResult:
        """Return an advisory entailment/contradiction/neutral signal or failure status."""
        ...


class UnavailableSemanticSimilarityProvider:
    """Truthful fallback reporting that no embedding model is installed/enabled."""

    def score_pair(self, text_a: str, text_b: str) -> SemanticSimilarityResult:
        return SemanticSimilarityResult(
            status=ModelCallStatus.UNAVAILABLE,
            score=None,
            error_code="semantic_model_unavailable",
        )


class UnavailableNLIProvider:
    """Truthful fallback reporting that no NLI model is installed/enabled."""

    def classify_pair(self, premise: str, hypothesis: str) -> NLIResult:
        return NLIResult(
            status=ModelCallStatus.UNAVAILABLE,
            label=None,
            score=None,
            error_code="nli_model_unavailable",
        )
