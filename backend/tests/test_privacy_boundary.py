"""Privacy boundary tests: truthful adapter status, secret blocking, and log redaction."""

import logging

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.logging import log_safe_event
from app.main import create_app
from app.privacy.adapter import (
    BasicSecretPatternScanner,
    DisabledPrivacyScanner,
    PrivacyScanStatus,
    build_privacy_scanner,
)
from app.schemas import ErrorCode, ErrorResponse, ProcessingStatus, WarningCode


def test_disabled_scanner_never_reports_clean() -> None:
    scanner = DisabledPrivacyScanner()
    result = scanner.scan("Build a portfolio site.")
    assert result.status == PrivacyScanStatus.SKIPPED_DISABLED
    assert result.full_pii_scan_executed is False
    assert result.warning_code == WarningCode.PRIVACY_SCAN_SKIPPED


def test_basic_secret_scanner_reports_unavailable_when_presidio_missing() -> None:
    scanner = build_privacy_scanner(privacy_scan_enabled=True, presidio_enabled=True)
    assert isinstance(scanner, BasicSecretPatternScanner)

    result = scanner.scan("Build a simple five-page website.")
    assert result.status == PrivacyScanStatus.UNAVAILABLE
    assert result.full_pii_scan_executed is False
    assert result.warning_code == WarningCode.PRIVACY_SCAN_UNAVAILABLE


@pytest.mark.parametrize(
    ("secret_text", "expected_category"),
    [
        ("Use key AKIAIOSFODNN7EXAMPLE for S3.", "aws_access_key"),
        ("Token is ghp_1234567890abcdefghij1234567890", "github_token"),
        ("API key sk-proj1234567890abcdefghij12345", "api_secret_key"),
        ("-----BEGIN RSA PRIVATE KEY-----\nabc", "private_key_block"),
        ("Authorization: Bearer abcdefghij0123456789.abcdefghij", "bearer_token"),
    ],
)
def test_api_blocks_suspected_secrets_without_echoing_or_logging(
    secret_text: str,
    expected_category: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    app = create_app(settings=Settings(app_env="test", privacy_scan_enabled=True))
    client = TestClient(app)

    with caplog.at_level(logging.DEBUG, logger="briefready"):
        response = client.post(
            "/api/v1/reviews",
            json={
                "source_id": "src-sec",
                "revision_id": "rev-1",
                "approved_text": secret_text,
            },
        )

    assert response.status_code == 400
    err = ErrorResponse.model_validate_json(response.text)
    assert err.error_code == ErrorCode.PRIVACY_BLOCKED
    assert expected_category in response.text
    # The raw secret text must never appear in HTTP error body or logs.
    assert secret_text not in response.text
    assert secret_text not in caplog.text


def test_disabled_privacy_scan_returns_partial_with_skipped_warning() -> None:
    import json

    import httpx

    from app.llm.extractor_client import LLMExtractorClient

    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "project_type": "website",
                                    "business_or_audience": None,
                                    "items": [],
                                }
                            )
                        }
                    }
                ]
            },
        )

    fake_llm = LLMExtractorClient(
        provider="openai_compatible",
        base_url="https://example.invalid/v1",
        api_key="test-key",
        model="test-model",
        transport=httpx.MockTransport(handler),
    )
    app = create_app(
        settings=Settings(app_env="test", privacy_scan_enabled=False),
        llm_extractor=fake_llm,
    )
    response = TestClient(app).post(
        "/api/v1/reviews",
        json={
            "source_id": "src-off",
            "revision_id": "rev-1",
            "approved_text": "Build a modern website.",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == ProcessingStatus.PARTIAL.value
    assert body["warnings"][0]["code"] == WarningCode.PRIVACY_SCAN_SKIPPED.value


def test_safe_logger_strips_disallowed_fields(caplog: pytest.LogCaptureFixture) -> None:
    logger = logging.getLogger("briefready.test")
    with caplog.at_level(logging.INFO, logger="briefready.test"):
        log_safe_event(
            logger,
            logging.INFO,
            "unit_event",
            correlation_id="cid-1",
            approved_text="DO_NOT_LOG_THIS_TEXT",
            prompt="DO_NOT_LOG_PROMPT",
            model_output="DO_NOT_LOG_OUTPUT",
        )

    assert "cid-1" in caplog.text
    assert "DO_NOT_LOG_THIS_TEXT" not in caplog.text
    assert "DO_NOT_LOG_PROMPT" not in caplog.text
    assert "DO_NOT_LOG_OUTPUT" not in caplog.text
