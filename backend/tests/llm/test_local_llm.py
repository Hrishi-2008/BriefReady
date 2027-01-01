"""Tests for host-only Ollama runtime, bounded batching, and all failure modes."""

import json

import httpx
import pytest
from pydantic import ValidationError

from app.llm.clause_interpreter import build_clause_batch_context, interpret_clauses_batch
from app.llm.local_runtime import OllamaConfig, OllamaLocalRuntime
from app.nlp.extractor import extract_candidates
from app.nlp.preprocessing import preprocess_text
from app.schemas import ConfirmationStatus, WarningCode


def _make_sample(text: str = "Build five pages. We have a shop and a blog. Leave it out."):
    doc = preprocess_text(source_id="src-llm", revision_id="rev-1", text=text)
    extracted = extract_candidates(doc)
    claims = tuple(c.claim for c in extracted.candidates)
    return doc.source_index, claims


@pytest.mark.parametrize(
    "bad_url",
    [
        "https://api.openai.com",
        "http://8.8.8.8:11434",
        "https://ollama.cloud.example",
        "ftp://127.0.0.1:11434",
    ],
)
def test_ollama_config_rejects_public_or_non_http_urls(bad_url: str) -> None:
    with pytest.raises(ValidationError):
        OllamaConfig(enabled=True, base_url=bad_url, model="test-model")


@pytest.mark.parametrize("good_url", ["http://127.0.0.1:11434", "http://localhost:11434"])
def test_ollama_config_accepts_loopback_urls(good_url: str) -> None:
    cfg = OllamaConfig(enabled=True, base_url=good_url, model="test-model")
    assert cfg.base_url == good_url


def test_empty_eligible_ids_and_disabled_runtime_make_zero_http_calls() -> None:
    source_index, claims = _make_sample()
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(500)

    runtime = OllamaLocalRuntime(
        OllamaConfig(enabled=False, model="test-model"),
        transport=httpx.MockTransport(handler),
    )
    empty_res = interpret_clauses_batch(
        eligible_claim_ids=(),
        claims=claims,
        source_index=source_index,
        runtime=runtime,
    )
    assert empty_res.llm_invocations == 0
    assert calls == 0

    disabled_res = interpret_clauses_batch(
        eligible_claim_ids=(claims[-1].claim_id,),
        claims=claims,
        source_index=source_index,
        runtime=runtime,
    )
    assert disabled_res.llm_invocations == 0
    assert calls == 0
    assert disabled_res.warning_code == WarningCode.OLLAMA_UNAVAILABLE
    assert disabled_res.outcomes[0].status == ConfirmationStatus.UNCLEAR


def test_compact_context_excludes_unrelated_clauses() -> None:
    text = (
        "Add a contact form. Keep the brand blue. "
        "We have a shop and a blog. Leave it out. "
        "Unrelated footer text stays out."
    )
    source_index, claims = _make_sample(text)
    target_id = claims[3].claim_id  # "Leave it out."
    contexts = build_clause_batch_context(
        eligible_claim_ids=(target_id,),
        claims=claims,
        source_index=source_index,
    )
    assert len(contexts) == 1
    assert contexts[0].disputed_quote == "Leave it out."
    assert "Add a contact form." not in contexts[0].neighboring_quotes


def test_valid_batch_makes_one_call_and_never_confirms() -> None:
    source_index, claims = _make_sample()
    eligible = (claims[1].claim_id, claims[2].claim_id)
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        body = json.loads(request.content.decode("utf-8"))
        assert body["format"] == "json"
        assert body["stream"] is False
        assert body["options"]["temperature"] == 0.0
        payload = {
            "items": [
                {
                    "claim_id": claims[1].claim_id,
                    "interpretation": "Client mentions having both a shop and a blog.",
                    "exact_quote": "We have a shop and a blog.",
                    "uncertainty_reason": None,
                    "unresolved_reference": None,
                    "clarify_required": False,
                },
                {
                    "claim_id": claims[2].claim_id,
                    "interpretation": "Client asks to exclude 'it', unclear whether shop or blog.",
                    "exact_quote": "Leave it out.",
                    "uncertainty_reason": "Two possible antecedents exist.",
                    "unresolved_reference": "it",
                    "clarify_required": True,
                },
            ]
        }
        return httpx.Response(
            200,
            json={"response": json.dumps(payload), "prompt_eval_count": 120, "eval_count": 85},
        )

    runtime = OllamaLocalRuntime(
        OllamaConfig(enabled=True, model="local-bench-model"),
        transport=httpx.MockTransport(handler),
    )
    res = interpret_clauses_batch(
        eligible_claim_ids=eligible,
        claims=claims,
        source_index=source_index,
        runtime=runtime,
    )
    assert calls == 1
    assert res.llm_invocations == 1
    assert res.warning_code is None
    assert res.input_tokens == 120
    assert res.output_tokens == 85
    # Never CONFIRMED directly from LLM.
    assert res.outcomes[0].status == ConfirmationStatus.INFERRED
    assert res.outcomes[1].status == ConfirmationStatus.UNCLEAR


def test_unreachable_and_timeout_do_not_retry() -> None:
    source_index, claims = _make_sample()
    target = (claims[-1].claim_id,)
    timeout_calls = 0

    def timeout_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal timeout_calls
        timeout_calls += 1
        raise httpx.ReadTimeout("slow")

    res_timeout = interpret_clauses_batch(
        eligible_claim_ids=target,
        claims=claims,
        source_index=source_index,
        runtime=OllamaLocalRuntime(
            OllamaConfig(enabled=True, model="m"),
            transport=httpx.MockTransport(timeout_handler),
        ),
    )
    assert timeout_calls == 1
    assert res_timeout.warning_code == WarningCode.OLLAMA_TIMEOUT
    assert res_timeout.outcomes[0].status == ConfirmationStatus.UNCLEAR

    def down_handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    res_down = interpret_clauses_batch(
        eligible_claim_ids=target,
        claims=claims,
        source_index=source_index,
        runtime=OllamaLocalRuntime(
            OllamaConfig(enabled=True, model="m"),
            transport=httpx.MockTransport(down_handler),
        ),
    )
    assert res_down.warning_code == WarningCode.OLLAMA_UNAVAILABLE
    assert res_down.outcomes[0].status == ConfirmationStatus.UNCLEAR


def test_malformed_json_unknown_id_and_fabricated_quote_are_rejected() -> None:
    source_index, claims = _make_sample()
    target = (claims[-1].claim_id,)

    bad_json_res = interpret_clauses_batch(
        eligible_claim_ids=target,
        claims=claims,
        source_index=source_index,
        runtime=OllamaLocalRuntime(
            OllamaConfig(enabled=True, model="m"),
            transport=httpx.MockTransport(
                lambda _req: httpx.Response(200, json={"response": "not-json{["})
            ),
        ),
    )
    assert bad_json_res.warning_code == WarningCode.OLLAMA_INVALID_OUTPUT
    assert bad_json_res.outcomes[0].status == ConfirmationStatus.UNCLEAR

    tampered = {
        "items": [
            {
                "claim_id": "clm-hallucinated",
                "interpretation": "Invented item",
                "exact_quote": "Leave it out.",
                "uncertainty_reason": None,
                "unresolved_reference": None,
                "clarify_required": False,
            },
            {
                "claim_id": claims[-1].claim_id,
                "interpretation": "Altered quote",
                "exact_quote": "Exclude the entire payment shop.",
                "uncertainty_reason": None,
                "unresolved_reference": None,
                "clarify_required": False,
            },
        ]
    }
    tampered_res = interpret_clauses_batch(
        eligible_claim_ids=target,
        claims=claims,
        source_index=source_index,
        runtime=OllamaLocalRuntime(
            OllamaConfig(enabled=True, model="m"),
            transport=httpx.MockTransport(
                lambda _req: httpx.Response(200, json={"response": json.dumps(tampered)})
            ),
        ),
    )
    assert tampered_res.warning_code == WarningCode.OLLAMA_INVALID_OUTPUT
    assert tampered_res.outcomes[0].status == ConfirmationStatus.UNCLEAR
    assert tampered_res.outcomes[0].rejection_reason == "quote_not_in_active_source"


def test_input_budget_exceeded_stops_before_http_call() -> None:
    source_index, claims = _make_sample("Build a website. " + "details " * 200)
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200)

    res = interpret_clauses_batch(
        eligible_claim_ids=(claims[-1].claim_id,),
        claims=claims,
        source_index=source_index,
        runtime=OllamaLocalRuntime(
            OllamaConfig(enabled=True, model="m", input_token_budget=128),
            transport=httpx.MockTransport(handler),
        ),
    )
    assert calls == 0
    assert res.llm_invocations == 0
    assert res.warning_code == WarningCode.OLLAMA_INVALID_OUTPUT
    assert res.outcomes[0].rejection_reason == "input_token_budget_exceeded"
