"""API boundary tests for POST /api/v1/reviews, CORS, limits, and safe errors."""

import json
import logging

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from app.llm.extractor_client import LLMExtractorClient
from app.main import create_app
from app.privacy.adapter import PrivacyScanResult, PrivacyScanStatus
from app.schemas import ErrorCode, ErrorResponse, ProcessingStatus, ReviewResponse, WarningCode


def _fake_llm(text: str = "Build up to five pages. Launch ASAP.") -> LLMExtractorClient:
    payload = {
        "project_type": "website",
        "business_or_audience": None,
        "items": [
            {
                "type": "requirement",
                "owner": "builder",
                "label": text[:80],
                "exact_quote": text,
            }
        ],
    }

    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps(payload)}}]},
        )

    return LLMExtractorClient(
        provider="openai_compatible",
        base_url="https://example.invalid/v1",
        api_key="test-key",
        model="test-model",
        transport=httpx.MockTransport(handler),
    )


def _valid_payload(text: str = "Build up to five pages. Launch ASAP.") -> dict[str, object]:
    return {
        "source_id": "src-101",
        "revision_id": "rev-7",
        "approved_text": text,
    }


def test_post_review_valid_returns_ephemeral_partial_when_presidio_absent() -> None:
    app = create_app(
        settings=Settings(
            app_env="test",
            privacy_scan_enabled=True,
            presidio_enabled=False,
        ),
        llm_extractor=_fake_llm(),
    )
    client = TestClient(app)
    response = client.post(
        "/api/v1/reviews",
        json=_valid_payload(),
        headers={"X-Correlation-ID": "cid-stage4-ok"},
    )

    assert response.status_code == 200
    assert response.headers["x-correlation-id"] == "cid-stage4-ok"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["cache-control"] == "no-store"

    parsed = ReviewResponse.model_validate_json(response.text)
    assert parsed.source_id == "src-101"
    assert parsed.source_revision_id == "rev-7"
    assert parsed.run_id.startswith("run-")
    # Truthful state: full PII scan (Presidio) is not installed yet.
    assert parsed.status == ProcessingStatus.PARTIAL
    assert [w.code for w in parsed.warnings] == [WarningCode.PRIVACY_SCAN_UNAVAILABLE]
    # Stage 13 wires the full pipeline so real claims/deliverables/questions are returned.
    assert len(parsed.claims) >= 1
    assert len(parsed.deliverables) >= 1
    assert len(parsed.questions) >= 1


def test_post_review_clean_scanner_returns_ok() -> None:
    class FakeCleanScanner:
        def scan(self, text: str) -> PrivacyScanResult:
            return PrivacyScanResult(
                status=PrivacyScanStatus.CLEAN,
                scanner_name="fake_clean",
                full_pii_scan_executed=True,
                message="Clean.",
            )

    app = create_app(
        settings=Settings(app_env="test"),
        privacy_scanner=FakeCleanScanner(),
        llm_extractor=_fake_llm(),
    )
    response = TestClient(app).post("/api/v1/reviews", json=_valid_payload())
    assert response.status_code == 200
    parsed = ReviewResponse.model_validate_json(response.text)
    assert parsed.status == ProcessingStatus.OK
    assert parsed.warnings == ()


def test_post_review_rejects_extra_fields_without_echoing_raw_text() -> None:
    secret_marker = "CONFIDENTIAL_CLIENT_PHRASE_XYZ"
    app = create_app(settings=Settings(app_env="test"))
    response = TestClient(app).post(
        "/api/v1/reviews",
        json={**_valid_payload(secret_marker), "extra_field": "bad"},
    )
    assert response.status_code == 422
    err = ErrorResponse.model_validate_json(response.text)
    assert err.error_code == ErrorCode.VALIDATION_ERROR
    assert secret_marker not in response.text


def test_post_review_rejects_oversized_body_with_413() -> None:
    app = create_app(settings=Settings(app_env="test", max_body_bytes=1024))
    big_text = "a" * 2000
    response = TestClient(app).post("/api/v1/reviews", json=_valid_payload(big_text))
    assert response.status_code == 413
    err = ErrorResponse.model_validate_json(response.text)
    assert err.error_code == ErrorCode.PAYLOAD_TOO_LARGE
    assert "x-correlation-id" in response.headers


def test_post_review_rejects_text_over_runtime_max_request_chars_with_413() -> None:
    app = create_app(settings=Settings(app_env="test", max_request_chars=25, max_body_bytes=4096))
    response = TestClient(app).post("/api/v1/reviews", json=_valid_payload("x" * 26))
    assert response.status_code == 413
    err = ErrorResponse.model_validate_json(response.text)
    assert err.error_code == ErrorCode.PAYLOAD_TOO_LARGE


def test_post_review_timeout_returns_504_typed_error() -> None:
    app = create_app(settings=Settings(app_env="test", request_timeout_seconds=0.01))

    async def _timeout_review(*_args: object, **_kwargs: object) -> ReviewResponse:
        raise TimeoutError()

    app.state.review_service.create_review = _timeout_review  # type: ignore[method-assign]
    response = TestClient(app).post("/api/v1/reviews", json=_valid_payload())
    assert response.status_code == 504
    err = ErrorResponse.model_validate_json(response.text)
    assert err.error_code == ErrorCode.PROCESSING_TIMEOUT
    assert err.retryable is True


def test_cors_allows_configured_origin_and_forbids_wildcard_in_production() -> None:
    app = create_app(
        settings=Settings(app_env="production", allowed_origins="https://briefready.example")
    )
    client = TestClient(app)

    allowed = client.options(
        "/api/v1/reviews",
        headers={
            "Origin": "https://briefready.example",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert allowed.headers.get("access-control-allow-origin") == "https://briefready.example"

    disallowed = client.options(
        "/api/v1/reviews",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert disallowed.headers.get("access-control-allow-origin") is None

    with pytest.raises(ValidationError):
        Settings(app_env="production", allowed_origins="*")


def test_unsafe_correlation_id_is_replaced() -> None:
    app = create_app(settings=Settings(app_env="test"), llm_extractor=_fake_llm())
    response = TestClient(app).post(
        "/api/v1/reviews",
        json=_valid_payload(),
        headers={"X-Correlation-ID": "bad id with spaces!"},
    )
    assert response.status_code == 200
    cid = response.headers["x-correlation-id"]
    assert cid.startswith("req-")


def test_unhandled_exception_returns_safe_500_without_leaking_details() -> None:
    app = create_app(settings=Settings(app_env="test"))

    async def _boom(*_args: object, **_kwargs: object) -> ReviewResponse:
        raise RuntimeError("sensitive internal stack secret")

    app.state.review_service.create_review = _boom  # type: ignore[method-assign]
    response = TestClient(app, raise_server_exceptions=False).post(
        "/api/v1/reviews", json=_valid_payload()
    )
    assert response.status_code == 500
    err = ErrorResponse.model_validate_json(response.text)
    assert err.error_code == ErrorCode.INTERNAL_ERROR
    assert "sensitive internal stack secret" not in response.text


def test_revision_ids_are_preserved_without_cross_request_persistence(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {"project_type": None, "business_or_audience": None, "items": []}
                            )
                        }
                    }
                ]
            },
        )

    fake = LLMExtractorClient(
        provider="openai_compatible",
        base_url="https://example.invalid/v1",
        api_key="test-key",
        model="test-model",
        transport=httpx.MockTransport(handler),
    )
    app = create_app(settings=Settings(app_env="test"), llm_extractor=fake)
    client = TestClient(app)

    with caplog.at_level(logging.INFO, logger="briefready"):
        r1 = client.post("/api/v1/reviews", json=_valid_payload("Request A confidential text"))
        r2 = client.post(
            "/api/v1/reviews",
            json={
                "source_id": "src-101",
                "revision_id": "rev-8",
                "approved_text": "Request B different text",
            },
        )

    assert r1.status_code == 200 and r2.status_code == 200
    d1, d2 = r1.json(), r2.json()
    assert d1["run_id"] != d2["run_id"]
    assert d1["source_revision_id"] == "rev-7"
    assert d2["source_revision_id"] == "rev-8"
    assert "Request A confidential text" not in caplog.text
    assert "Request B different text" not in caplog.text
