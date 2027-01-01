"""Stage 13 end-to-end pipeline integration and failure-path hardening tests."""

import json
import logging
from datetime import UTC, datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.decision.routing_types import RoutingPolicy
from app.llm.extractor_client import LLMExtractorClient
from app.llm.local_runtime import OllamaConfig, OllamaLocalRuntime
from app.main import create_app
from app.pipeline import PipelinePreprocessingError, run_review_pipeline
from app.schemas import (
    ConfirmationStatus,
    ErrorCode,
    ErrorResponse,
    ProcessingStatus,
    ReviewResponse,
    SourceRecord,
    WarningCode,
)


def test_full_api_demo_request_end_to_end_and_no_raw_text_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    text = (
        "Build up to five pages. We have a shop. Leave it out. "
        "Launch ASAP. We will send the photos."
    )
    fake_payload = {
        "project_type": "website",
        "business_or_audience": None,
        "items": [
            {
                "type": "requirement",
                "owner": "builder",
                "label": "Build up to five pages",
                "exact_quote": "Build up to five pages.",
            },
            {
                "type": "context",
                "owner": "unknown",
                "label": "Has a shop",
                "exact_quote": "We have a shop.",
            },
            {
                "type": "exclusion",
                "owner": "builder",
                "label": "Leave it out",
                "exact_quote": "Leave it out.",
            },
            {
                "type": "undecided",
                "owner": "unknown",
                "label": "Launch ASAP",
                "exact_quote": "Launch ASAP.",
            },
            {
                "type": "client_input",
                "owner": "client",
                "label": "Photos",
                "exact_quote": "We will send the photos.",
            },
        ],
    }

    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps(fake_payload)}}]},
        )

    fake_llm = LLMExtractorClient(
        provider="openai_compatible",
        base_url="https://example.invalid/v1",
        api_key="test-key",
        model="test-model",
        transport=httpx.MockTransport(handler),
    )
    app = create_app(settings=Settings(app_env="test"), llm_extractor=fake_llm)

    with caplog.at_level(logging.INFO, logger="briefready"):
        response = TestClient(app).post(
            "/api/v1/reviews",
            json={
                "source_id": "src-e2e",
                "revision_id": "rev-1",
                "approved_text": text,
            },
        )

    assert response.status_code == 200
    parsed = ReviewResponse.model_validate_json(response.text)

    # Single-call LLM extraction ran with zero NLI invocations.
    assert parsed.processing_metrics.nli_invocations == 0
    assert parsed.processing_metrics.llm_invocations == 1
    assert parsed.processing_metrics.extracted_claims == 5
    assert "llm_extract" in parsed.processing_metrics.stage_timings_ms
    assert "verify" in parsed.processing_metrics.stage_timings_ms
    assert "assemble" in parsed.processing_metrics.stage_timings_ms

    # Grounded outputs properly separated.
    assert len(parsed.deliverables) == 1
    assert "up to five pages" in parsed.deliverables[0].label.lower()
    assert any("photos" in item.text.lower() for item in parsed.brief.client_responsibilities)
    assert any("leave it out" in item.text.lower() for item in parsed.brief.exclusions)
    assert not any("payment" in q.text.lower() for q in parsed.questions)

    # Privacy-safe logs never contain raw request text.
    assert "Build up to five pages" not in caplog.text
    assert "We will send the photos" not in caplog.text


def test_ollama_unavailable_preserves_deterministic_confirmed_claims() -> None:
    text = "Build up to five pages. We have a shop and a blog. Leave it out."
    source = SourceRecord(
        source_id="src-fallback",
        revision_id="rev-1",
        original_text=text,
        approved_text=text,
        created_at=datetime(2027, 1, 1, 12, 0, tzinfo=UTC),
    )

    def unreachable(_req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    runtime = OllamaLocalRuntime(
        OllamaConfig(enabled=True, model="local-bench"),
        transport=httpx.MockTransport(unreachable),
    )
    resp = run_review_pipeline(
        run_id="run-oll-off",
        source=source,
        routing_policy=RoutingPolicy(enable_local_llm=True),
        ollama_runtime=runtime,
    )

    assert resp.status == ProcessingStatus.PARTIAL
    assert any(w.code == WarningCode.OLLAMA_UNAVAILABLE for w in resp.warnings)
    # Deterministic builder deliverable still returned intact.
    assert len(resp.deliverables) == 1
    assert "up to five pages" in resp.deliverables[0].constraints
    # Only the ambiguous clause stayed UNCLEAR.
    assessment_by_id = {a.claim_id: a for a in resp.assessments}
    assert assessment_by_id[resp.claims[-1].claim_id].confirmation_status == (
        ConfirmationStatus.UNCLEAR
    )


def test_preprocessing_error_returns_typed_500_not_fake_brief() -> None:
    app = create_app(settings=Settings(app_env="test"))

    async def _fail_preprocess(*_args: object, **_kwargs: object) -> ReviewResponse:
        raise PipelinePreprocessingError("spacy unavailable")

    app.state.review_service.create_review = _fail_preprocess  # type: ignore[method-assign]
    response = TestClient(app, raise_server_exceptions=False).post(
        "/api/v1/reviews",
        json={"source_id": "s1", "revision_id": "r1", "approved_text": "Build a site."},
    )
    assert response.status_code == 500
    err = ErrorResponse.model_validate_json(response.text)
    assert err.error_code == ErrorCode.PREPROCESSING_ERROR


def test_concurrency_saturation_returns_429() -> None:
    app = create_app(settings=Settings(app_env="test", max_concurrent_reviews=1))
    service = app.state.review_service
    # Simulate the single concurrency slot already occupied.
    service._semaphore._value = 0

    response = TestClient(app).post(
        "/api/v1/reviews",
        json={"source_id": "s1", "revision_id": "r1", "approved_text": "Build a site."},
    )
    assert response.status_code == 429
    err = ErrorResponse.model_validate_json(response.text)
    assert err.error_code == ErrorCode.RATE_LIMITED
    assert err.retryable is True


def test_relative_date_without_reference_emits_warning_and_no_guessed_date() -> None:
    text = "Launch next Friday."
    fake_payload = {
        "project_type": None,
        "business_or_audience": None,
        "items": [
            {
                "type": "constraint",
                "owner": "unknown",
                "label": "Launch next Friday",
                "exact_quote": "Launch next Friday.",
            }
        ],
    }

    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps(fake_payload)}}]},
        )

    fake_llm = LLMExtractorClient(
        provider="openai_compatible",
        base_url="https://example.invalid/v1",
        api_key="test-key",
        model="test-model",
        transport=httpx.MockTransport(handler),
    )
    app = create_app(settings=Settings(app_env="test"), llm_extractor=fake_llm)
    response = TestClient(app).post(
        "/api/v1/reviews",
        json={"source_id": "src-rel", "revision_id": "rev-1", "approved_text": text},
    )
    assert response.status_code == 200
    parsed = ReviewResponse.model_validate_json(response.text)
    assert any("next friday" in q.text.lower() for q in parsed.questions)
    assert all(claim.normalized_date is None for claim in parsed.claims)


def test_pipeline_parses_source_exactly_once() -> None:
    calls = 0

    class FakeSent:
        def __init__(self, start_char: int, end_char: int) -> None:
            self.start_char = start_char
            self.end_char = end_char

    class FakeDoc:
        def __init__(self, text: str) -> None:
            self.sents = [FakeSent(0, len(text))]

        def __iter__(self):
            return iter(())

    def spy_parser(text: str) -> FakeDoc:
        nonlocal calls
        calls += 1
        return FakeDoc(text)

    source = SourceRecord(
        source_id="src-once",
        revision_id="rev-1",
        original_text="Build five pages.",
        approved_text="Build five pages.",
        created_at=datetime(2027, 1, 1, 12, 0, tzinfo=UTC),
    )
    _ = run_review_pipeline(run_id="run-once", source=source, parser=spy_parser)
    assert calls == 1
