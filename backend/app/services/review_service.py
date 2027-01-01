"""Ephemeral Stage 04 review lifecycle service (no persistence, no NLP yet)."""

import asyncio
import logging
import time
import uuid
from datetime import UTC, datetime

from app.core.config import Settings
from app.core.logging import log_safe_event
from app.privacy.adapter import PrivacyScanner, PrivacyScanStatus
from app.schemas import (
    ProcessingMetrics,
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


class ReviewService:
    """Handles validation bounds, privacy scanning, and ephemeral response assembly."""

    def __init__(self, *, settings: Settings, privacy_scanner: PrivacyScanner) -> None:
        self._settings = settings
        self._privacy_scanner = privacy_scanner

    async def create_review(self, request: ReviewRequest, *, correlation_id: str) -> ReviewResponse:
        """Process one approved request strictly in memory within the request timeout."""
        return await asyncio.wait_for(
            self._run_ephemeral_review(request, correlation_id=correlation_id),
            timeout=self._settings.request_timeout_seconds,
        )

    async def _run_ephemeral_review(
        self, request: ReviewRequest, *, correlation_id: str
    ) -> ReviewResponse:
        start = time.perf_counter()

        if len(request.approved_text) > self._settings.max_request_chars:
            raise RequestTooLongError(self._settings.max_request_chars)

        # Ephemeral SourceRecord exists strictly for the lifetime of this coroutine.
        source = SourceRecord(
            source_id=request.source_id,
            revision_id=request.revision_id,
            original_text=request.approved_text,
            approved_text=request.approved_text,
            created_at=datetime.now(UTC),
            language=request.language,
            masking_spans=request.masking_spans,
        )

        scan_start = time.perf_counter()
        scan_result = self._privacy_scanner.scan(source.approved_text)
        scan_ms = round((time.perf_counter() - scan_start) * 1000.0, 3)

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
                duration_ms=scan_ms,
            )
            raise PrivacyBlockedError(categories=categories)

        run_id = f"run-{uuid.uuid4().hex[:16]}"
        warnings: list[ProcessingWarning] = []
        processing_status = ProcessingStatus.OK

        if scan_result.status in (
            PrivacyScanStatus.SKIPPED_DISABLED,
            PrivacyScanStatus.UNAVAILABLE,
        ):
            # Truthful status: never claim full privacy verification succeeded when skipped/absent.
            processing_status = ProcessingStatus.PARTIAL
            if scan_result.warning_code is not None:
                warnings.append(
                    ProcessingWarning(
                        code=scan_result.warning_code,
                        message=scan_result.message,
                    )
                )

        total_ms = round((time.perf_counter() - start) * 1000.0, 3)

        response = ReviewResponse(
            run_id=run_id,
            source_id=source.source_id,
            source_revision_id=source.revision_id,
            status=processing_status,
            warnings=tuple(warnings),
            processing_metrics=ProcessingMetrics(
                total_ms=total_ms,
                stage_timings_ms={"privacy_scan": scan_ms},
            ),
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
            duration_ms=total_ms,
        )
        return response
