"""FastAPI application factory for the BriefReady backend API."""

import logging
import re
import uuid
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.reviews import router as reviews_router
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging, log_safe_event
from app.llm.extractor_client import LLMExtractionError, LLMExtractorClient
from app.pipeline import EvidenceCoverageError, PipelinePreprocessingError
from app.privacy.adapter import PrivacyScanner, build_privacy_scanner
from app.schemas import ErrorCode, ErrorFieldDetail, ErrorResponse
from app.schemas.source import ContractBase
from app.services.review_service import (
    PrivacyBlockedError,
    RateLimitedError,
    RequestTooLongError,
    ReviewService,
)

logger = logging.getLogger("briefready.api")
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")


class HealthResponse(ContractBase):
    """Response payload for the liveness health check endpoint."""

    status: str
    service: str
    version: str


def _resolve_correlation_id(raw_header: str | None) -> str:
    if raw_header and _SAFE_ID_RE.match(raw_header):
        return raw_header
    return f"req-{uuid.uuid4().hex[:16]}"


def _error_json_response(
    *,
    status_code: int,
    error_code: ErrorCode,
    message: str,
    correlation_id: str,
    retryable: bool = False,
    details: tuple[ErrorFieldDetail, ...] = (),
) -> JSONResponse:
    body = ErrorResponse(
        error_code=error_code,
        message=message,
        correlation_id=correlation_id,
        retryable=retryable,
        details=details,
    )
    return JSONResponse(status_code=status_code, content=body.model_dump(mode="json"))


class SecurityHeadersAndCorrelationMiddleware:
    """Attaches safe correlation ID and HTTP security headers to every response."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers_map = {k.lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        correlation_id = _resolve_correlation_id(headers_map.get(b"x-correlation-id"))
        state = scope.setdefault("state", {})
        state["correlation_id"] = correlation_id
        path: str = scope.get("path", "")

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                raw_headers: list[tuple[bytes, bytes]] = list(message.get("headers", []))
                raw_headers.extend(
                    [
                        (b"x-correlation-id", correlation_id.encode("ascii")),
                        (b"x-content-type-options", b"nosniff"),
                        (b"x-frame-options", b"DENY"),
                        (b"referrer-policy", b"no-referrer"),
                    ]
                )
                if path.startswith("/api/"):
                    raw_headers.append((b"cache-control", b"no-store"))
                message["headers"] = raw_headers
            await send(message)

        await self.app(scope, receive, send_with_headers)


class BodySizeLimitMiddleware:
    """Enforces a strict byte ceiling on HTTP request bodies before JSON parsing."""

    def __init__(self, app: ASGIApp, *, max_body_bytes: int) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("method") not in {"POST", "PUT", "PATCH"}:
            await self.app(scope, receive, send)
            return

        state: dict[str, Any] = scope.setdefault("state", {})
        correlation_id = state.get("correlation_id") or f"req-{uuid.uuid4().hex[:16]}"
        headers_map = {k.lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}

        content_length_raw = headers_map.get(b"content-length")
        if content_length_raw is not None:
            try:
                content_length = int(content_length_raw)
            except ValueError:
                response = _error_json_response(
                    status_code=400,
                    error_code=ErrorCode.INVALID_REQUEST,
                    message="Invalid Content-Length header.",
                    correlation_id=correlation_id,
                )
                await response(scope, receive, send)
                return
            if content_length > self.max_body_bytes:
                await self._reject_too_large(scope, receive, send, correlation_id)
                return

        chunks: list[bytes] = []
        total_bytes = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            total_bytes += len(chunk)
            if total_bytes > self.max_body_bytes:
                await self._reject_too_large(scope, receive, send, correlation_id)
                return
            chunks.append(chunk)
            if not message.get("more_body", False):
                break

        full_body = b"".join(chunks)
        sent = False

        async def replay_receive() -> Message:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": full_body, "more_body": False}
            return {"type": "http.disconnect"}

        await self.app(scope, replay_receive, send)

    async def _reject_too_large(
        self, scope: Scope, receive: Receive, send: Send, correlation_id: str
    ) -> None:
        log_safe_event(
            logger,
            logging.WARNING,
            "request_body_too_large",
            correlation_id=correlation_id,
            error_code=ErrorCode.PAYLOAD_TOO_LARGE.value,
            status_code=413,
            path=scope.get("path", ""),
        )
        response = _error_json_response(
            status_code=413,
            error_code=ErrorCode.PAYLOAD_TOO_LARGE,
            message=f"Request body exceeds maximum allowed size of {self.max_body_bytes} bytes.",
            correlation_id=correlation_id,
        )
        await response(scope, receive, send)


def create_app(
    *,
    settings: Settings | None = None,
    privacy_scanner: PrivacyScanner | None = None,
    llm_extractor: LLMExtractorClient | None = None,
) -> FastAPI:
    """Create and configure the BriefReady FastAPI application."""
    cfg = settings or get_settings()
    configure_logging(cfg.log_level)

    scanner = privacy_scanner or build_privacy_scanner(
        privacy_scan_enabled=cfg.privacy_scan_enabled,
        presidio_enabled=cfg.presidio_enabled,
    )

    application = FastAPI(
        title="BriefReady API",
        version="0.1.0",
        description="Single-call LLM extraction with deterministic evidence verification API.",
    )
    application.state.settings = cfg
    application.state.review_service = ReviewService(
        settings=cfg,
        privacy_scanner=scanner,
        llm_extractor=llm_extractor,
    )

    # Order matters (last added = outermost): SecurityHeaders -> CORS -> BodySizeLimit.
    application.add_middleware(BodySizeLimitMiddleware, max_body_bytes=cfg.max_body_bytes)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.allowed_origins_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "X-Correlation-ID"],
        expose_headers=["X-Correlation-ID"],
    )
    application.add_middleware(SecurityHeadersAndCorrelationMiddleware)

    @application.get("/health", response_model=HealthResponse, tags=["system"])
    def health_check() -> HealthResponse:
        """Return service liveness metadata without accessing external resources."""
        return HealthResponse(status="ok", service="briefready-api", version=application.version)

    @application.exception_handler(PrivacyBlockedError)
    async def handle_privacy_blocked(request: Request, exc: PrivacyBlockedError) -> JSONResponse:
        cid = getattr(request.state, "correlation_id", _resolve_correlation_id(None))
        details = tuple(
            ErrorFieldDetail(field="approved_text", issue=f"suspected secret category: {cat}")
            for cat in exc.categories
        )
        return _error_json_response(
            status_code=400,
            error_code=ErrorCode.PRIVACY_BLOCKED,
            message=(
                "Suspected secret or credential detected. Redact sensitive values before "
                "submitting for review."
            ),
            correlation_id=cid,
            details=details,
        )

    @application.exception_handler(RequestTooLongError)
    async def handle_request_too_long(request: Request, exc: RequestTooLongError) -> JSONResponse:
        cid = getattr(request.state, "correlation_id", _resolve_correlation_id(None))
        return _error_json_response(
            status_code=413,
            error_code=ErrorCode.PAYLOAD_TOO_LARGE,
            message=f"approved_text exceeds configured limit of {exc.max_chars} characters.",
            correlation_id=cid,
        )

    @application.exception_handler(RateLimitedError)
    async def handle_rate_limited(request: Request, _exc: RateLimitedError) -> JSONResponse:
        cid = getattr(request.state, "correlation_id", _resolve_correlation_id(None))
        return _error_json_response(
            status_code=429,
            error_code=ErrorCode.RATE_LIMITED,
            message="Too many concurrent reviews. Please retry shortly.",
            correlation_id=cid,
            retryable=True,
        )

    @application.exception_handler(LLMExtractionError)
    async def handle_llm_extraction_error(
        request: Request, exc: LLMExtractionError
    ) -> JSONResponse:
        cid = getattr(request.state, "correlation_id", _resolve_correlation_id(None))
        log_safe_event(
            logger,
            logging.ERROR,
            "llm_extraction_error",
            correlation_id=cid,
            error_code=exc.error_code.value,
            status_code=exc.status_code,
        )
        return _error_json_response(
            status_code=exc.status_code,
            error_code=exc.error_code,
            message=exc.message,
            correlation_id=cid,
            retryable=exc.retryable,
        )

    @application.exception_handler(PipelinePreprocessingError)
    async def handle_preprocessing_error(
        request: Request, _exc: PipelinePreprocessingError
    ) -> JSONResponse:
        cid = getattr(request.state, "correlation_id", _resolve_correlation_id(None))
        log_safe_event(
            logger,
            logging.ERROR,
            "preprocessing_error",
            correlation_id=cid,
            error_code=ErrorCode.PREPROCESSING_ERROR.value,
            status_code=500,
        )
        return _error_json_response(
            status_code=500,
            error_code=ErrorCode.PREPROCESSING_ERROR,
            message="Linguistic preprocessing failed; no brief was generated.",
            correlation_id=cid,
            retryable=True,
        )

    @application.exception_handler(EvidenceCoverageError)
    async def handle_coverage_error(request: Request, _exc: EvidenceCoverageError) -> JSONResponse:
        cid = getattr(request.state, "correlation_id", _resolve_correlation_id(None))
        log_safe_event(
            logger,
            logging.ERROR,
            "evidence_coverage_error",
            correlation_id=cid,
            error_code=ErrorCode.RESPONSE_SCHEMA_INVALID.value,
            status_code=500,
        )
        return _error_json_response(
            status_code=500,
            error_code=ErrorCode.RESPONSE_SCHEMA_INVALID,
            message="Generated brief failed evidence integrity checks.",
            correlation_id=cid,
            retryable=False,
        )

    @application.exception_handler(TimeoutError)
    async def handle_timeout(request: Request, _exc: TimeoutError) -> JSONResponse:
        cid = getattr(request.state, "correlation_id", _resolve_correlation_id(None))
        log_safe_event(
            logger,
            logging.ERROR,
            "request_timeout",
            correlation_id=cid,
            error_code=ErrorCode.PROCESSING_TIMEOUT.value,
            status_code=504,
        )
        return _error_json_response(
            status_code=504,
            error_code=ErrorCode.PROCESSING_TIMEOUT,
            message="Review processing exceeded the configured timeout.",
            correlation_id=cid,
            retryable=True,
        )

    @application.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        cid = getattr(request.state, "correlation_id", _resolve_correlation_id(None))
        # Omit raw `input` values so request text or secrets are never echoed back.
        details = tuple(
            ErrorFieldDetail(
                field=".".join(str(part) for part in err.get("loc", ())) or "body",
                issue=str(err.get("msg", "invalid value"))[:500],
            )
            for err in exc.errors()[:50]
        )
        log_safe_event(
            logger,
            logging.WARNING,
            "request_validation_failed",
            correlation_id=cid,
            error_code=ErrorCode.VALIDATION_ERROR.value,
            status_code=422,
        )
        return _error_json_response(
            status_code=422,
            error_code=ErrorCode.VALIDATION_ERROR,
            message="Request payload failed strict schema validation.",
            correlation_id=cid,
            details=details,
        )

    @application.exception_handler(HTTPException)
    async def handle_http_exception(request: Request, exc: HTTPException) -> JSONResponse:
        cid = getattr(request.state, "correlation_id", _resolve_correlation_id(None))
        code = ErrorCode.NOT_FOUND if exc.status_code == 404 else ErrorCode.INVALID_REQUEST
        return _error_json_response(
            status_code=exc.status_code,
            error_code=code,
            message=str(exc.detail)[:500],
            correlation_id=cid,
        )

    @application.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, _exc: Exception) -> JSONResponse:
        cid = getattr(request.state, "correlation_id", _resolve_correlation_id(None))
        log_safe_event(
            logger,
            logging.ERROR,
            "internal_error",
            correlation_id=cid,
            error_code=ErrorCode.INTERNAL_ERROR.value,
            status_code=500,
        )
        return _error_json_response(
            status_code=500,
            error_code=ErrorCode.INTERNAL_ERROR,
            message="An unexpected internal error occurred.",
            correlation_id=cid,
            retryable=True,
        )

    application.include_router(reviews_router)
    return application


app = create_app()
