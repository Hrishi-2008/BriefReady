"""Ephemeral review lifecycle service connecting privacy gate to the full pipeline."""

import asyncio
import logging
import uuid
from datetime import UTC, datetime

from app.core.config import Settings
from app.core.logging import log_safe_event
from app.decision.routing_types import RoutingPolicy
from app.llm.local_runtime import OllamaConfig, OllamaLocalRuntime
from app.observability.metrics import MetricsCollector
from app.pipeline import run_review_pipeline
from app.privacy.adapter import PrivacyScanner, PrivacyScanStatus
from app.requirements.missing_decisions import load_all_checklists
from app.requirements.models import ChecklistDefinition
from app.schemas import (
    ProcessingStatus,
    ProcessingWarning,
    ReviewRequest,
    ReviewResponse,
    SourceRecord,
)

logger = logging.getLogger("briefready.review")


class PrivacyBlockedError(Exception):
    """Raised when the privacy scanner detects a suspected secret."""

    def __init__(self, categories: tuple[str, ...]) -> None:
        super().__init__("Privacy boundary blocked request due to suspected secret.")
        self.categories = categories


class RequestTooLongError(Exception):
    """Raised when approved_text exceeds runtime MAX_REQUEST_CHARS setting."""

    def __init__(self, max_chars: int) -> None:
        super().__init__(f"approved_text exceeds configured limit of {max_chars} characters.")
        self.max_chars = max_chars


class RateLimitedError(Exception):
    """Raised when bounded concurrent review capacity is saturated."""


class ReviewService:
    """Handles bounds, concurrency limiting, privacy gate, and full ephemeral pipeline runs."""

    def __init__(
        self,
        *,
        settings: Settings,
        privacy_scanner: PrivacyScanner,
        checklists: dict[str, ChecklistDefinition] | None = None,
        ollama_runtime: OllamaLocalRuntime | None = None,
    ) -> None:
        self._settings = settings
        self._privacy_scanner = privacy_scanner
        self._checklists = checklists if checklists is not None else load_all_checklists()
        self._semaphore = asyncio.Semaphore(settings.max_concurrent_reviews)
        self._ollama_runtime = ollama_runtime or OllamaLocalRuntime(
            OllamaConfig(
                enabled=settings.enable_local_llm,
                # Only validate custom OLLAMA_BASE_URL when local LLM is actually enabled.
                base_url=(
                    settings.ollama_base_url
                    if settings.enable_local_llm
                    else "http://127.0.0.1:11434"
                ),
                model=settings.ollama_model if settings.enable_local_llm else "",
            )
        )

    async def create_review(self, request: ReviewRequest, *, correlation_id: str) -> ReviewResponse:
        """Process one approved request strictly in memory within concurrency & timeout bounds."""
        if self._semaphore.locked():
            log_safe_event(
                logger,
                logging.WARNING,
                "review_rate_limited",
                correlation_id=correlation_id,
                source_id=request.source_id,
                revision_id=request.revision_id,
                status_code=429,
            )
            raise RateLimitedError("Review capacity reached; retry shortly.")

        async with self._semaphore:
            return await asyncio.wait_for(
                self._run_ephemeral_review(request, correlation_id=correlation_id),
                timeout=self._settings.request_timeout_seconds,
            )

    async def _run_ephemeral_review(
        self, request: ReviewRequest, *, correlation_id: str
    ) -> ReviewResponse:
        metrics = MetricsCollector()

        if len(request.approved_text) > self._settings.max_request_chars:
            raise RequestTooLongError(self._settings.max_request_chars)

        # Ephemeral SourceRecord exists strictly for the lifetime of this request.
        source = SourceRecord(
            source_id=request.source_id,
            revision_id=request.revision_id,
            original_text=request.approved_text,
            approved_text=request.approved_text,
            created_at=datetime.now(UTC),
            language=request.language,
            masking_spans=request.masking_spans,
        )

        with metrics.stage("privacy_scan"):
            scan_result = self._privacy_scanner.scan(source.approved_text)

        if scan_result.status == PrivacyScanStatus.BLOCKED_SECRET:
            categories = tuple(sorted({finding.category for finding in scan_result.findings}))
            log_safe_event(
                logger,
                logging.WARNING,
                "review_blocked_privacy",
                correlation_id=correlation_id,
                source_id=source.source_id,
                revision_id=source.revision_id,
                privacy_status=scan_result.status.value,
            )
            raise PrivacyBlockedError(categories=categories)

        run_id = f"run-{uuid.uuid4().hex[:16]}"
        initial_warnings: list[ProcessingWarning] = []
        initial_status = ProcessingStatus.OK

        if scan_result.status in (
            PrivacyScanStatus.SKIPPED_DISABLED,
            PrivacyScanStatus.UNAVAILABLE,
        ):
            initial_status = ProcessingStatus.PARTIAL
            if scan_result.warning_code is not None:
                initial_warnings.append(
                    ProcessingWarning(
                        code=scan_result.warning_code,
                        message=scan_result.message,
                    )
                )

        routing_policy = RoutingPolicy(enable_local_llm=self._settings.enable_local_llm)

        response = await asyncio.to_thread(
            run_review_pipeline,
            run_id=run_id,
            source=source,
            reference_date=request.reference_date,
            initial_warnings=tuple(initial_warnings),
            initial_status=initial_status,
            checklists=self._checklists,
            routing_policy=routing_policy,
            ollama_runtime=self._ollama_runtime,
            metrics=metrics,
        )

        log_safe_event(
            logger,
            logging.INFO,
            "review_completed",
            correlation_id=correlation_id,
            run_id=run_id,
            source_id=source.source_id,
            revision_id=source.revision_id,
            processing_status=response.status.value,
            privacy_status=scan_result.status.value,
            warning_count=len(response.warnings),
            duration_ms=response.processing_metrics.total_ms,
        )
        return response
