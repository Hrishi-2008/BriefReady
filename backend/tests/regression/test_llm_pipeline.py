"""Tests for single-call LLM extraction, deterministic verifier, and Test A / Test B.

Note: Unit/contract tests below use httpx.MockTransport (fixture model JSON) so they
run deterministically without an API key or local Ollama server. Live LLM tests run
when LLM_MODEL (and LLM_API_KEY for openai_compatible) are configured in the environment.
"""

import json
import os
from datetime import UTC, datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.evidence.llm_verifier import verify_llm_items
from app.llm.extraction_schema import ExtractedItemType, LLMExtractedItem
from app.llm.extractor_client import LLMExtractorClient
from app.llm_pipeline import run_llm_review_pipeline
from app.main import create_app
from app.schemas import ErrorCode, ErrorResponse, OwnerType, ReviewResponse, SourceRecord

TEST_A_BAKERY = (
    "Hey, I need a website for my bakery with a menu page and a contact page, "
    "maybe a gallery. No online ordering. Budget under \u20b925,000, needed before Diwali. "
    "I'll send pictures."
)

TEST_B_GYM = (
    "We run a gym. Members should be able to book classes. Only staff can access "
    "the admin area. We have no text, so please write it for us."
)

TEST_A_FIXTURE_PAYLOAD = {
    "project_type": "website",
    "business_or_audience": "bakery",
    "items": [
        {
            "type": "requirement",
            "owner": "builder",
            "label": "Website for bakery",
            "exact_quote": "I need a website for my bakery",
        },
        {
            "type": "requirement",
            "owner": "builder",
            "label": "Menu page",
            "exact_quote": "a menu page",
        },
        {
            "type": "requirement",
            "owner": "builder",
            "label": "Contact page",
            "exact_quote": "a contact page",
        },
        {
            "type": "undecided",
            "owner": "unknown",
            "label": "Gallery",
            "exact_quote": "maybe a gallery",
        },
        {
            "type": "exclusion",
            "owner": "builder",
            "label": "No online ordering",
            "exact_quote": "No online ordering.",
        },
        {
            "type": "constraint",
            "owner": "unknown",
            "label": "Budget under \u20b925,000",
            "exact_quote": "Budget under \u20b925,000",
        },
        {
            "type": "constraint",
            "owner": "unknown",
            "label": "Needed before Diwali",
            "exact_quote": "needed before Diwali",
        },
        {
            "type": "client_input",
            "owner": "client",
            "label": "Pictures",
            "exact_quote": "I'll send pictures.",
        },
    ],
}

TEST_B_FIXTURE_PAYLOAD = {
    "project_type": None,
    "business_or_audience": "gym",
    "items": [
        {
            "type": "context",
            "owner": "unknown",
            "label": "Runs a gym",
            "exact_quote": "We run a gym.",
        },
        {
            "type": "requirement",
            "owner": "builder",
            "label": "Class booking for members",
            "exact_quote": "Members should be able to book classes.",
        },
        {
            "type": "requirement",
            "owner": "builder",
            "label": "Staff-only admin area",
            "exact_quote": "Only staff can access the admin area.",
        },
        {
            "type": "context",
            "owner": "client",
            "label": "Client has no text",
            "exact_quote": "We have no text",
        },
        {
            "type": "requirement",
            "owner": "builder",
            "label": "Write site text for the client",
            "exact_quote": "please write it for us.",
        },
    ],
}


def _src(text: str) -> SourceRecord:
    return SourceRecord(
        source_id="src-llm",
        revision_id="rev-1",
        original_text=text,
        approved_text=text,
        created_at=datetime(2027, 1, 1, 12, 0, tzinfo=UTC),
    )


def _mock_client(
    payload: dict[str, object], counter: list[int] | None = None
) -> LLMExtractorClient:
    def handler(_request: httpx.Request) -> httpx.Response:
        if counter is not None:
            counter.append(1)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": json.dumps(payload)}}],
                "usage": {"prompt_tokens": 120, "completion_tokens": 80},
            },
        )

    return LLMExtractorClient(
        provider="openai_compatible",
        base_url="https://example.invalid/v1",
        api_key="test-key",
        model="test-model",
        transport=httpx.MockTransport(handler),
    )


def _mock_error_client(exc_or_response: Exception | httpx.Response) -> LLMExtractorClient:
    def handler(_request: httpx.Request) -> httpx.Response:
        if isinstance(exc_or_response, Exception):
            raise exc_or_response
        return exc_or_response

    return LLMExtractorClient(
        provider="openai_compatible",
        base_url="https://example.invalid/v1",
        api_key="test-key",
        model="test-model",
        transport=httpx.MockTransport(handler),
    )


def test_test_a_bakery_pipeline_contract() -> None:
    calls: list[int] = []
    resp = run_llm_review_pipeline(
        run_id="r-bakery",
        source=_src(TEST_A_BAKERY),
        llm_extractor=_mock_client(TEST_A_FIXTURE_PAYLOAD, calls),
    )

    assert len(calls) == 1
    assert resp.processing_metrics.llm_invocations == 1
    assert resp.brief.project_overview == "Website for a bakery."

    deliv = " | ".join(d.label.lower() for d in resp.deliverables)
    assert "website" in deliv
    assert "menu page" in deliv
    assert "contact page" in deliv
    assert "gallery" not in deliv
    assert "online ordering" not in deliv
    assert "picture" not in deliv

    unclear = " | ".join(i.text.lower() for i in resp.brief.unclear)
    assert "gallery" in unclear

    constraints = " | ".join(i.text.lower() for i in resp.brief.constraints)
    assert "under \u20b925,000" in constraints
    assert "before diwali" in constraints

    exclusions = " | ".join(i.text.lower() for i in resp.brief.exclusions)
    assert "online ordering" in exclusions

    client_inputs = " | ".join(i.text.lower() for i in resp.brief.client_responsibilities)
    assert "pictures" in client_inputs

    # Must NOT report target launch date or budget as Missing.
    assert not any(d.field_key in {"target_launch_date", "budget_range"} for d in resp.decisions)
    assert resp.warnings == ()


def test_test_b_gym_pipeline_contract() -> None:
    calls: list[int] = []
    resp = run_llm_review_pipeline(
        run_id="r-gym",
        source=_src(TEST_B_GYM),
        llm_extractor=_mock_client(TEST_B_FIXTURE_PAYLOAD, calls),
    )

    assert len(calls) == 1
    assert resp.processing_metrics.llm_invocations == 1

    deliv = " | ".join(d.label.lower() for d in resp.deliverables)
    assert "class booking" in deliv
    assert "admin area" in deliv
    assert "write site text" in deliv
    assert "runs a gym" not in deliv

    scope = " | ".join(i.text.lower() for i in resp.brief.confirmed_scope)
    assert "runs a gym" not in scope

    exclusions = " | ".join(i.text.lower() for i in resp.brief.exclusions)
    assert exclusions == ""

    questions = " | ".join(q.text.lower() for q in resp.questions)
    assert "website" in questions and "app" in questions
    assert "account" in questions
    assert resp.warnings == ()


@pytest.mark.parametrize(
    ("text", "item", "expected_reason"),
    [
        # Quote not found verbatim in source.
        (
            TEST_A_BAKERY,
            LLMExtractedItem(
                type=ExtractedItemType.REQUIREMENT,
                owner=OwnerType.BUILDER,
                label="Checkout page",
                exact_quote="add a checkout page",
            ),
            "quote_not_found",
        ),
        # Number altered.
        (
            TEST_A_BAKERY,
            LLMExtractedItem(
                type=ExtractedItemType.CONSTRAINT,
                owner=OwnerType.UNKNOWN,
                label="Budget under \u20b920,000",
                exact_quote="Budget under \u20b925,000",
            ),
            "number_fabricated_or_altered",
        ),
        # Number dropped from constraint.
        (
            TEST_A_BAKERY,
            LLMExtractedItem(
                type=ExtractedItemType.CONSTRAINT,
                owner=OwnerType.UNKNOWN,
                label="Budget limit",
                exact_quote="Budget under \u20b925,000",
            ),
            "number_dropped_from_constraint",
        ),
        # "under" dropped from constraint.
        (
            TEST_A_BAKERY,
            LLMExtractedItem(
                type=ExtractedItemType.CONSTRAINT,
                owner=OwnerType.UNKNOWN,
                label="Budget \u20b925,000",
                exact_quote="Budget under \u20b925,000",
            ),
            "numeric_qualifier_dropped_or_altered",
        ),
        # "under" flipped to "over".
        (
            TEST_A_BAKERY,
            LLMExtractedItem(
                type=ExtractedItemType.CONSTRAINT,
                owner=OwnerType.UNKNOWN,
                label="Budget over \u20b925,000",
                exact_quote="Budget under \u20b925,000",
            ),
            "numeric_qualifier_dropped_or_altered",
        ),
        # "before" dropped from deadline.
        (
            TEST_A_BAKERY,
            LLMExtractedItem(
                type=ExtractedItemType.CONSTRAINT,
                owner=OwnerType.UNKNOWN,
                label="Needed on Diwali",
                exact_quote="needed before Diwali",
            ),
            "temporal_qualifier_dropped_or_altered",
        ),
        # Exact quote alone does NOT prove the type is right: exclusion labelled requirement.
        (
            TEST_A_BAKERY,
            LLMExtractedItem(
                type=ExtractedItemType.REQUIREMENT,
                owner=OwnerType.BUILDER,
                label="Online ordering",
                exact_quote="No online ordering.",
            ),
            "type_contradicts_exclusion",
        ),
        # Exact quote alone does NOT prove the type is right: positive request labelled exclusion.
        (
            TEST_B_GYM,
            LLMExtractedItem(
                type=ExtractedItemType.EXCLUSION,
                owner=OwnerType.BUILDER,
                label="Write text for client",
                exact_quote="We have no text, so please write it for us.",
            ),
            "type_contradicts_positive_request",
        ),
        # Exact quote with no negation labelled exclusion.
        (
            TEST_B_GYM,
            LLMExtractedItem(
                type=ExtractedItemType.EXCLUSION,
                owner=OwnerType.BUILDER,
                label="Write text",
                exact_quote="please write it for us.",
            ),
            "type_contradicts_positive_quote",
        ),
        # Tentative item labelled confirmed requirement.
        (
            TEST_A_BAKERY,
            LLMExtractedItem(
                type=ExtractedItemType.REQUIREMENT,
                owner=OwnerType.BUILDER,
                label="Gallery",
                exact_quote="maybe a gallery",
            ),
            "type_contradicts_uncertainty",
        ),
        # Background context labelled requirement.
        (
            TEST_B_GYM,
            LLMExtractedItem(
                type=ExtractedItemType.REQUIREMENT,
                owner=OwnerType.BUILDER,
                label="Gym",
                exact_quote="We run a gym.",
            ),
            "type_contradicts_context",
        ),
        # Client supply assigned to builder.
        (
            TEST_A_BAKERY,
            LLMExtractedItem(
                type=ExtractedItemType.REQUIREMENT,
                owner=OwnerType.BUILDER,
                label="Send pictures",
                exact_quote="I'll send pictures.",
            ),
            "owner_mismatch_client_input",
        ),
        # Feature labelled constraint.
        (
            TEST_B_GYM,
            LLMExtractedItem(
                type=ExtractedItemType.CONSTRAINT,
                owner=OwnerType.BUILDER,
                label="Class booking",
                exact_quote="Members should be able to book classes.",
            ),
            "type_contradicts_constraint",
        ),
    ],
)
def test_verifier_rejects_bad_quote_qualifier_or_type(
    text: str, item: LLMExtractedItem, expected_reason: str
) -> None:
    results = verify_llm_items(source=_src(text), items=(item,))
    assert len(results) == 1
    assert results[0].accepted is False
    assert expected_reason in results[0].reason_codes


def test_every_confirmed_builder_requirement_reaches_checklist() -> None:
    resp = run_llm_review_pipeline(
        run_id="r-inv",
        source=_src(TEST_B_GYM),
        llm_extractor=_mock_client(TEST_B_FIXTURE_PAYLOAD),
    )
    claim_by_id = {c.claim_id: c for c in resp.claims}
    builder_req_ids = {
        c.claim_id
        for c in resp.claims
        if c.action == "requirement" and c.owner == OwnerType.BUILDER
    }
    checklist_ids = {d.claim_id for d in resp.deliverables}
    assert builder_req_ids == checklist_ids
    assert all(claim_by_id[cid].evidence_span_ids for cid in checklist_ids)


def test_api_returns_error_not_partial_brief_when_llm_fails() -> None:
    payload = {
        "source_id": "src-fail",
        "revision_id": "rev-1",
        "approved_text": TEST_A_BAKERY,
    }

    # 1. Unconfigured model -> 503 llm_unavailable.
    unconfigured = create_app(
        settings=Settings(app_env="test", llm_model="", llm_api_key=""),
    )
    r1 = TestClient(unconfigured).post("/api/v1/reviews", json=payload)
    assert r1.status_code == 503
    assert ErrorResponse.model_validate_json(r1.text).error_code == ErrorCode.LLM_UNAVAILABLE

    # 2. Unreachable provider -> 503 llm_unavailable.
    unreachable = create_app(
        settings=Settings(app_env="test"),
        llm_extractor=_mock_error_client(httpx.ConnectError("boom")),
    )
    r2 = TestClient(unreachable).post("/api/v1/reviews", json=payload)
    assert r2.status_code == 503
    assert ErrorResponse.model_validate_json(r2.text).error_code == ErrorCode.LLM_UNAVAILABLE

    # 3. Timeout -> 504 processing_timeout.
    timed_out = create_app(
        settings=Settings(app_env="test"),
        llm_extractor=_mock_error_client(httpx.ReadTimeout("slow")),
    )
    r3 = TestClient(timed_out).post("/api/v1/reviews", json=payload)
    assert r3.status_code == 504
    assert ErrorResponse.model_validate_json(r3.text).error_code == ErrorCode.PROCESSING_TIMEOUT

    # 4. Malformed JSON -> 502 llm_invalid_output.
    bad_json = create_app(
        settings=Settings(app_env="test"),
        llm_extractor=_mock_error_client(
            httpx.Response(200, json={"choices": [{"message": {"content": "not json"}}]})
        ),
    )
    r4 = TestClient(bad_json).post("/api/v1/reviews", json=payload)
    assert r4.status_code == 502
    assert ErrorResponse.model_validate_json(r4.text).error_code == ErrorCode.LLM_INVALID_OUTPUT

    # 5. Schema-invalid JSON -> 502 llm_invalid_output.
    bad_schema = create_app(
        settings=Settings(app_env="test"),
        llm_extractor=_mock_error_client(
            httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {"items": [{"type": "invalid_type", "owner": "builder"}]}
                                )
                            }
                        }
                    ]
                },
            )
        ),
    )
    r5 = TestClient(bad_schema).post("/api/v1/reviews", json=payload)
    assert r5.status_code == 502
    assert ErrorResponse.model_validate_json(r5.text).error_code == ErrorCode.LLM_INVALID_OUTPUT


def test_api_returns_validated_response_with_injected_llm() -> None:
    app = create_app(
        settings=Settings(app_env="test"),
        llm_extractor=_mock_client(TEST_A_FIXTURE_PAYLOAD),
    )
    res = TestClient(app).post(
        "/api/v1/reviews",
        json={"source_id": "s-ok", "revision_id": "r-1", "approved_text": TEST_A_BAKERY},
    )
    assert res.status_code == 200
    parsed = ReviewResponse.model_validate_json(res.text)
    assert parsed.processing_metrics.llm_invocations == 1
    assert len(parsed.deliverables) == 3


@pytest.mark.skipif(
    not os.getenv("LLM_MODEL")
    or (
        os.getenv("LLM_PROVIDER", "openai_compatible") == "openai_compatible"
        and not os.getenv("LLM_API_KEY")
    ),
    reason="Live LLM not configured (set LLM_MODEL and LLM_API_KEY, or LLM_PROVIDER=ollama).",
)
def test_live_llm_bakery_and_gym() -> None:
    client = LLMExtractorClient(
        provider=os.getenv("LLM_PROVIDER", "openai_compatible"),  # type: ignore[arg-type]
        base_url=os.getenv("LLM_BASE_URL", "https://api.openai.com/v1"),
        api_key=os.getenv("LLM_API_KEY", ""),
        model=os.getenv("LLM_MODEL", ""),
    )
    for name, text in (("bakery", TEST_A_BAKERY), ("gym", TEST_B_GYM)):
        resp = run_llm_review_pipeline(
            run_id=f"live-{name}", source=_src(text), llm_extractor=client
        )
        assert resp.processing_metrics.llm_invocations == 1
        assert len(resp.deliverables) >= 2
