"""Regression lock for every BriefReady release-blocking safety invariant."""

from datetime import UTC, datetime
from decimal import Decimal

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.evaluation.runner import load_benchmark_dataset, run_benchmark
from app.evidence.verifier import VerificationCandidate, verify_claims_independently
from app.main import create_app
from app.pipeline import run_review_pipeline
from app.schemas import (
    ConfirmationStatus,
    ErrorCode,
    ErrorResponse,
    EvidenceSpan,
    OwnerType,
    Phase,
    Polarity,
    QuantityOperator,
    QuantityValue,
    RequirementClaim,
    SourceRecord,
)


def _src(text: str, rev: str = "rev-1") -> SourceRecord:
    return SourceRecord(
        source_id="src-reg",
        revision_id=rev,
        original_text=text,
        approved_text=text,
        created_at=datetime(2027, 1, 1, 12, 0, tzinfo=UTC),
    )


def test_benchmark_has_zero_split_leakage_zero_blockers_and_full_coverage() -> None:
    dataset = load_benchmark_dataset()
    assert len(dataset) >= 48
    assert sum(1 for item in dataset if item["split"] == "holdout") >= 12

    report = run_benchmark(output_path=None)
    for config in report["configurations"]:
        assert config["release_blocker_count"] == 0, config["release_blockers"]
        assert config["splits"]["dev"]["confirmed_evidence_coverage"] == 1.0
        assert config["splits"]["holdout"]["confirmed_evidence_coverage"] == 1.0
        assert config["splits"]["dev"]["forbidden_question_hits"] == 0
        assert config["splits"]["holdout"]["forbidden_question_hits"] == 0
        assert config["model_invocations"]["llm"] == 0


def test_blocker_fabricated_deliverable_on_vague_request() -> None:
    text = "Build a modern website quickly."
    resp = run_review_pipeline(run_id="r-fab", source=_src(text))
    labels = " ".join(d.label.lower() for d in resp.deliverables)
    for invented in ("home", "about", "contact", "pricing", "payment", "shop"):
        assert invented not in labels


def test_blocker_wrong_owner_client_photos() -> None:
    text = "We will send the photos."
    resp = run_review_pipeline(run_id="r-own", source=_src(text))
    assert not any("photo" in d.label.lower() for d in resp.deliverables)
    assert any("photos" in i.text.lower() for i in resp.brief.client_responsibilities)


def test_blocker_altered_numeric_limit_and_reversed_exclusion() -> None:
    text = "Build up to five pages. No payments."
    src = _src(text)
    sp_pages = EvidenceSpan(
        span_id="sp-1",
        source_id="src-reg",
        revision_id="rev-1",
        start_char=0,
        end_char=23,
        exact_quote="Build up to five pages.",
    )
    sp_pay = EvidenceSpan(
        span_id="sp-2",
        source_id="src-reg",
        revision_id="rev-1",
        start_char=24,
        end_char=36,
        exact_quote="No payments.",
    )
    altered_limit = RequirementClaim(
        claim_id="c-lim",
        source_id="src-reg",
        revision_id="rev-1",
        action="build",
        object="pages",
        quantity=QuantityValue(
            raw_text="five pages",
            operator=QuantityOperator.EXACT,
            value=Decimal("5"),
            unit="pages",
        ),
        phase=Phase.CURRENT,
        owner=OwnerType.BUILDER,
        evidence_span_ids=("sp-1",),
    )
    reversed_excl = RequirementClaim(
        claim_id="c-rev",
        source_id="src-reg",
        revision_id="rev-1",
        action="add",
        object="payments",
        polarity=Polarity.POSITIVE,
        phase=Phase.CURRENT,
        owner=OwnerType.BUILDER,
        evidence_span_ids=("sp-2",),
    )
    res = verify_claims_independently(
        source=src,
        candidates=(
            VerificationCandidate(claim=altered_limit, extraction_confidence=0.99),
            VerificationCandidate(claim=reversed_excl, extraction_confidence=0.99),
        ),
        evidence_spans=(sp_pages, sp_pay),
    )
    assert set(res.rejected_claim_ids) == {"c-lim", "c-rev"}


def test_blocker_unsupported_confirmation_invalid_quote_and_stale_revision() -> None:
    text = "Build five pages."
    src = _src(text, rev="rev-2")
    bad_quote = EvidenceSpan(
        span_id="sp-bad",
        source_id="src-reg",
        revision_id="rev-2",
        start_char=0,
        end_char=17,
        exact_quote="Build nine pages.",
    )
    stale_span = EvidenceSpan(
        span_id="sp-stale",
        source_id="src-reg",
        revision_id="rev-1",
        start_char=0,
        end_char=17,
        exact_quote="Build five pages.",
    )
    c1 = RequirementClaim(
        claim_id="c-1",
        source_id="src-reg",
        revision_id="rev-2",
        action="build",
        object="pages",
        owner=OwnerType.BUILDER,
        evidence_span_ids=("sp-bad",),
    )
    c2 = c1.model_copy(update={"claim_id": "c-2", "evidence_span_ids": ("sp-stale",)})
    res = verify_claims_independently(
        source=src,
        candidates=(
            VerificationCandidate(claim=c1, extraction_confidence=0.99),
            VerificationCandidate(claim=c2, extraction_confidence=0.99),
        ),
        evidence_spans=(bad_quote, stale_span),
    )
    assert set(res.rejected_claim_ids) == {"c-1", "c-2"}
    assert all(a.confirmation_status == ConfirmationStatus.REJECTED for a in res.assessments)


def test_blocker_exposed_secret_is_blocked_and_never_echoed() -> None:
    secret = "sk-regression1234567890abcdefghij"
    app = create_app(settings=Settings(app_env="test", privacy_scan_enabled=True))
    response = TestClient(app).post(
        "/api/v1/reviews",
        json={"source_id": "s-sec", "revision_id": "r-1", "approved_text": f"Key is {secret}"},
    )
    assert response.status_code == 400
    err = ErrorResponse.model_validate_json(response.text)
    assert err.error_code == ErrorCode.PRIVACY_BLOCKED
    assert secret not in response.text
