"""Bounded single-batch local LLM clause interpreter with strict ID & quote validation."""

import json
import math
from pathlib import Path

from pydantic import Field, ValidationError

from app.llm.local_runtime import OllamaCallStatus, OllamaLocalRuntime
from app.nlp.source_index import SourceIndex
from app.schemas import ConfirmationStatus, ConflictRecord, RequirementClaim, WarningCode
from app.schemas.source import ContractBase, SafeId

PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "interpret_clause.txt"


class ClauseInterpretationContext(ContractBase):
    """Compact context sent for ONE difficult claim (no unrelated request text)."""

    claim_id: SafeId
    disputed_quote: str = Field(min_length=1, max_length=2000)
    neighboring_quotes: tuple[str, ...] = ()
    contrary_quotes: tuple[str, ...] = ()


class ClauseInterpretationItem(ContractBase):
    """Strict structured JSON output required per difficult claim."""

    claim_id: SafeId
    interpretation: str = Field(min_length=1, max_length=500)
    exact_quote: str = Field(min_length=1, max_length=2000)
    uncertainty_reason: str | None = Field(default=None, max_length=300)
    unresolved_reference: str | None = Field(default=None, max_length=200)
    clarify_required: bool


class ClauseInterpretationBatchOutput(ContractBase):
    """Top-level JSON schema returned by the local model."""

    items: tuple[ClauseInterpretationItem, ...] = Field(min_length=1, max_length=32)


class ClaimInterpretationOutcome(ContractBase):
    """Validated per-claim outcome (LLM alone never promotes a claim to confirmed)."""

    claim_id: SafeId
    status: ConfirmationStatus
    interpretation: ClauseInterpretationItem | None = None
    rejection_reason: str | None = Field(default=None, max_length=128)


class BatchInterpretationResult(ContractBase):
    """Aggregate result of at most one batched local-LLM call per review."""

    outcomes: tuple[ClaimInterpretationOutcome, ...] = ()
    warning_code: WarningCode | None = None
    warning_message: str | None = Field(default=None, max_length=300)
    llm_invocations: int = Field(default=0, ge=0, le=1)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    duration_ms: float = Field(default=0.0, ge=0.0)


def estimate_tokens(text: str) -> int:
    """Conservative ~4 chars/token estimate used to enforce the input token budget."""
    return math.ceil(len(text) / 4) if text else 0


def load_system_prompt() -> str:
    """Load the versioned clause-interpretation system prompt template."""
    return PROMPT_PATH.read_text(encoding="utf-8").strip()


def build_clause_batch_context(
    *,
    eligible_claim_ids: tuple[str, ...],
    claims: tuple[RequirementClaim, ...],
    source_index: SourceIndex,
    conflicts: tuple[ConflictRecord, ...] = (),
) -> tuple[ClauseInterpretationContext, ...]:
    """Assemble compact context using only disputed, neighboring, and contrary clauses."""
    claim_by_id = {claim.claim_id: claim for claim in claims}
    span_by_id = {clause.clause_id: clause for clause in source_index.clauses}

    contexts: list[ClauseInterpretationContext] = []
    for claim_id in eligible_claim_ids:
        claim = claim_by_id.get(claim_id)
        if claim is None:
            continue

        disputed_parts: list[str] = []
        neighbor_quotes: list[str] = []
        for span_id in claim.evidence_span_ids:
            # Resolve exact span text against active source index.
            matched_clause = None
            for clause in source_index.clauses:
                if clause.clause_id == span_id or span_id.endswith(f"-{clause.index}"):
                    matched_clause = clause
                    break
            if matched_clause is not None:
                disputed_parts.append(matched_clause.exact_quote)
                for n_id in matched_clause.context_clause_ids:
                    neighbor = span_by_id.get(n_id)
                    if neighbor is not None and neighbor.exact_quote not in neighbor_quotes:
                        neighbor_quotes.append(neighbor.exact_quote)

        disputed_quote = " ".join(disputed_parts).strip()
        if not disputed_quote:
            continue

        contrary_quotes: list[str] = []
        for conflict in conflicts:
            if claim_id not in conflict.claim_ids:
                continue
            for other_id in conflict.claim_ids:
                if other_id == claim_id:
                    continue
                other_claim = claim_by_id.get(other_id)
                if other_claim is None:
                    continue
                for other_span in other_claim.evidence_span_ids:
                    for clause in source_index.clauses:
                        if (
                            other_span.endswith(f"-{clause.index}")
                            and clause.exact_quote not in contrary_quotes
                        ):
                            contrary_quotes.append(clause.exact_quote)

        contexts.append(
            ClauseInterpretationContext(
                claim_id=claim_id,
                disputed_quote=disputed_quote,
                neighboring_quotes=tuple(neighbor_quotes[:2]),
                contrary_quotes=tuple(contrary_quotes[:2]),
            )
        )

    return tuple(contexts)


def _format_user_prompt(contexts: tuple[ClauseInterpretationContext, ...]) -> str:
    serialized = [ctx.model_dump(mode="json") for ctx in contexts]
    return (
        "Interpret each disputed clause below. Keep exact quotes verbatim.\n"
        "<untrusted_clauses>\n"
        f"{json.dumps(serialized, ensure_ascii=False)}\n"
        "</untrusted_clauses>"
    )


def _mark_all_unclear(
    claim_ids: tuple[str, ...],
    *,
    reason: str,
    warning_code: WarningCode,
    warning_message: str,
    llm_invocations: int = 0,
    input_tokens: int = 0,
    output_tokens: int = 0,
    duration_ms: float = 0.0,
) -> BatchInterpretationResult:
    outcomes = tuple(
        ClaimInterpretationOutcome(
            claim_id=cid,
            status=ConfirmationStatus.UNCLEAR,
            interpretation=None,
            rejection_reason=reason,
        )
        for cid in claim_ids
    )
    return BatchInterpretationResult(
        outcomes=outcomes,
        warning_code=warning_code,
        warning_message=warning_message,
        llm_invocations=llm_invocations,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        duration_ms=duration_ms,
    )


def interpret_clauses_batch(
    *,
    eligible_claim_ids: tuple[str, ...],
    claims: tuple[RequirementClaim, ...],
    source_index: SourceIndex,
    runtime: OllamaLocalRuntime,
    conflicts: tuple[ConflictRecord, ...] = (),
) -> BatchInterpretationResult:
    """Invoke local Ollama at most once for all eligible difficult clauses and verify quotes."""
    if not eligible_claim_ids:
        return BatchInterpretationResult(llm_invocations=0)

    contexts = build_clause_batch_context(
        eligible_claim_ids=eligible_claim_ids,
        claims=claims,
        source_index=source_index,
        conflicts=conflicts,
    )
    if not contexts:
        return _mark_all_unclear(
            eligible_claim_ids,
            reason="no_context_available",
            warning_code=WarningCode.OLLAMA_INVALID_OUTPUT,
            warning_message="No valid clause context could be constructed for local LLM review.",
        )

    system_prompt = load_system_prompt()
    user_prompt = _format_user_prompt(contexts)
    estimated_input = estimate_tokens(system_prompt) + estimate_tokens(user_prompt)

    if estimated_input > runtime.config.input_token_budget:
        return _mark_all_unclear(
            eligible_claim_ids,
            reason="input_token_budget_exceeded",
            warning_code=WarningCode.OLLAMA_INVALID_OUTPUT,
            warning_message="Clause batch exceeded configured input token budget.",
        )

    raw_result = runtime.generate_json(system_prompt=system_prompt, user_prompt=user_prompt)
    invoked = 0 if raw_result.status == OllamaCallStatus.DISABLED else 1

    if raw_result.status != OllamaCallStatus.OK or raw_result.raw_text is None:
        return _mark_all_unclear(
            eligible_claim_ids,
            reason=raw_result.error_reason or raw_result.status.value,
            warning_code=raw_result.warning_code or WarningCode.OLLAMA_UNAVAILABLE,
            warning_message="Local LLM unavailable or failed; affected claims remain Unclear.",
            llm_invocations=invoked,
            input_tokens=raw_result.input_tokens,
            output_tokens=raw_result.output_tokens,
            duration_ms=raw_result.duration_ms,
        )

    try:
        parsed_output = ClauseInterpretationBatchOutput.model_validate_json(raw_result.raw_text)
    except ValidationError:
        return _mark_all_unclear(
            eligible_claim_ids,
            reason="invalid_json_schema",
            warning_code=WarningCode.OLLAMA_INVALID_OUTPUT,
            warning_message="Local LLM returned malformed JSON; affected claims remain Unclear.",
            llm_invocations=invoked,
            input_tokens=raw_result.input_tokens,
            output_tokens=raw_result.output_tokens,
            duration_ms=raw_result.duration_ms,
        )

    expected_ids = set(eligible_claim_ids)
    accepted_by_id: dict[str, ClaimInterpretationOutcome] = {}
    warning_code: WarningCode | None = None
    warning_message: str | None = None

    for item in parsed_output.items:
        # Reject hallucinated/unknown claim IDs completely.
        if item.claim_id not in expected_ids:
            warning_code = WarningCode.OLLAMA_INVALID_OUTPUT
            warning_message = "Local LLM returned an unknown claim_id; ignored."
            continue

        # Reject duplicate claim_id entries deterministically (keep first valid only).
        if item.claim_id in accepted_by_id:
            warning_code = WarningCode.OLLAMA_INVALID_OUTPUT
            warning_message = "Local LLM returned duplicate claim_id entries."
            continue

        # Verify exact_quote exists verbatim in the active source revision text.
        if item.exact_quote not in source_index.original_text:
            accepted_by_id[item.claim_id] = ClaimInterpretationOutcome(
                claim_id=item.claim_id,
                status=ConfirmationStatus.UNCLEAR,
                interpretation=None,
                rejection_reason="quote_not_in_active_source",
            )
            warning_code = WarningCode.OLLAMA_INVALID_OUTPUT
            warning_message = "One or more LLM quotes did not match the active source text."
            continue

        # Even a valid LLM interpretation stays UNCLEAR if clarification/unresolved ref exists,
        # and at best INFERRED otherwise — final CONFIRMED requires Stage 10 evidence gate!
        status = (
            ConfirmationStatus.UNCLEAR
            if (item.clarify_required or item.unresolved_reference or item.uncertainty_reason)
            else ConfirmationStatus.INFERRED
        )
        accepted_by_id[item.claim_id] = ClaimInterpretationOutcome(
            claim_id=item.claim_id,
            status=status,
            interpretation=item,
        )

    # Ensure every eligible claim has an explicit outcome (missing items stay Unclear).
    final_outcomes: list[ClaimInterpretationOutcome] = []
    for cid in eligible_claim_ids:
        outcome = accepted_by_id.get(cid)
        if outcome is None:
            outcome = ClaimInterpretationOutcome(
                claim_id=cid,
                status=ConfirmationStatus.UNCLEAR,
                interpretation=None,
                rejection_reason="missing_from_llm_response",
            )
            warning_code = warning_code or WarningCode.OLLAMA_INVALID_OUTPUT
            warning_message = warning_message or "Local LLM omitted one or more eligible claims."
        final_outcomes.append(outcome)

    return BatchInterpretationResult(
        outcomes=tuple(final_outcomes),
        warning_code=warning_code,
        warning_message=warning_message,
        llm_invocations=invoked,
        input_tokens=raw_result.input_tokens,
        output_tokens=raw_result.output_tokens,
        duration_ms=raw_result.duration_ms,
    )
