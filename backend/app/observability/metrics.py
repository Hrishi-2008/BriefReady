"""Lightweight per-request stage timing and count recorder (never stores raw text)."""

import time
from collections.abc import Iterator
from contextlib import contextmanager

from app.schemas import ProcessingMetrics


class MetricsCollector:
    """Collects non-sensitive durations and integer counters for one review run."""

    def __init__(self) -> None:
        self._start = time.perf_counter()
        self._stage_timings_ms: dict[str, float] = {}
        self.extracted_claims = 0
        self.duplicate_candidates = 0
        self.conflict_pairs = 0
        self.nli_invocations = 0
        self.llm_invocations = 0
        self.llm_input_tokens = 0
        self.llm_output_tokens = 0

    @contextmanager
    def stage(self, name: str) -> Iterator[None]:
        """Measure elapsed wall-clock milliseconds for a named pipeline stage."""
        t0 = time.perf_counter()
        try:
            yield
        finally:
            self._stage_timings_ms[name] = round((time.perf_counter() - t0) * 1000.0, 3)

    def record_stage_ms(self, name: str, elapsed_ms: float) -> None:
        """Record an externally measured stage duration safely."""
        self._stage_timings_ms[name] = round(max(0.0, elapsed_ms), 3)

    def build(self) -> ProcessingMetrics:
        """Freeze collected timings and counts into a strict ProcessingMetrics model."""
        total_ms = round((time.perf_counter() - self._start) * 1000.0, 3)
        return ProcessingMetrics(
            total_ms=total_ms,
            stage_timings_ms=dict(self._stage_timings_ms),
            extracted_claims=self.extracted_claims,
            duplicate_candidates=self.duplicate_candidates,
            conflict_pairs=self.conflict_pairs,
            nli_invocations=self.nli_invocations,
            llm_invocations=self.llm_invocations,
            llm_input_tokens=self.llm_input_tokens,
            llm_output_tokens=self.llm_output_tokens,
        )
