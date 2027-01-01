"""Provider-agnostic single-call LLM extraction client (no regex fallback)."""

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import httpx
from pydantic import ValidationError

from app.llm.extraction_schema import LLMExtractionPayload
from app.schemas import ErrorCode

DEFAULT_PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "extract_request.txt"


class LLMExtractionError(RuntimeError):
    """Raised when the single LLM extraction call fails or returns invalid JSON/schema."""

    def __init__(
        self,
        *,
        error_code: ErrorCode,
        message: str,
        status_code: int = 503,
        retryable: bool = True,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message
        self.status_code = status_code
        self.retryable = retryable


@dataclass(frozen=True)
class LLMCallResult:
    """Validated payload plus privacy-safe call telemetry."""

    payload: LLMExtractionPayload
    duration_ms: float
    input_tokens: int
    output_tokens: int


class LLMExtractorClient:
    """Issues exactly ONE JSON-mode LLM call per project request.

    Supports both:
      - `openai_compatible`: OpenAI, Gemini OpenAI-compat, Groq, OpenRouter, vLLM, LM Studio
      - `ollama`: local Ollama `/api/generate`
    Never falls back to phrase-based extraction on error.
    """

    def __init__(
        self,
        *,
        provider: Literal["openai_compatible", "ollama"] = "openai_compatible",
        base_url: str = "https://api.openai.com/v1",
        api_key: str = "",
        model: str = "",
        timeout_seconds: float = 20.0,
        system_prompt: str | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._provider = provider
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model.strip()
        self._timeout_seconds = timeout_seconds
        self._system_prompt = system_prompt or DEFAULT_PROMPT_PATH.read_text(encoding="utf-8")
        self._transport = transport

    def is_configured(self) -> bool:
        if not self._model:
            return False
        if self._provider == "openai_compatible" and not self._api_key:
            return False
        return bool(self._base_url)

    def extract(self, approved_text: str) -> LLMCallResult:
        """Call the configured LLM once and return a schema-validated payload."""
        if not self._model:
            raise LLMExtractionError(
                error_code=ErrorCode.LLM_UNAVAILABLE,
                message=(
                    "LLM extraction is not configured: set LLM_MODEL (and LLM_API_KEY for "
                    "openai_compatible providers) or configure local Ollama."
                ),
                status_code=503,
                retryable=False,
            )

        if self._provider == "openai_compatible" and not self._api_key:
            raise LLMExtractionError(
                error_code=ErrorCode.LLM_UNAVAILABLE,
                message=(
                    "LLM extraction is not configured: LLM_API_KEY is required when "
                    "LLM_PROVIDER=openai_compatible."
                ),
                status_code=503,
                retryable=False,
            )

        start = time.perf_counter()
        if self._provider == "ollama":
            raw_json_str, in_tok, out_tok = self._call_ollama(approved_text)
        else:
            raw_json_str, in_tok, out_tok = self._call_openai_compatible(approved_text)
        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 3)

        parsed = _parse_strict_payload(raw_json_str)
        return LLMCallResult(
            payload=parsed,
            duration_ms=elapsed_ms,
            input_tokens=in_tok,
            output_tokens=out_tok,
        )

    def _call_ollama(self, approved_text: str) -> tuple[str, int, int]:
        payload = {
            "model": self._model,
            "system": self._system_prompt,
            "prompt": f"Client request:\n{approved_text}",
            "format": "json",
            "stream": False,
            "options": {"temperature": 0.0},
        }
        try:
            with httpx.Client(
                timeout=self._timeout_seconds,
                trust_env=False,
                follow_redirects=False,
                transport=self._transport,
            ) as client:
                response = client.post(f"{self._base_url}/api/generate", json=payload)
        except httpx.TimeoutException as exc:
            raise LLMExtractionError(
                error_code=ErrorCode.PROCESSING_TIMEOUT,
                message="LLM extraction timed out; no brief was generated.",
                status_code=504,
                retryable=True,
            ) from exc
        except httpx.HTTPError as exc:
            raise LLMExtractionError(
                error_code=ErrorCode.LLM_UNAVAILABLE,
                message="Could not reach the configured Ollama server; no brief was generated.",
                status_code=503,
                retryable=True,
            ) from exc

        if response.status_code != 200:
            raise LLMExtractionError(
                error_code=ErrorCode.LLM_UNAVAILABLE,
                message=(f"Ollama returned HTTP {response.status_code}; no brief was generated."),
                status_code=503,
                retryable=True,
            )

        try:
            body = response.json()
        except ValueError as exc:
            raise LLMExtractionError(
                error_code=ErrorCode.LLM_INVALID_OUTPUT,
                message="Ollama returned non-JSON envelope; no brief was generated.",
                status_code=502,
                retryable=True,
            ) from exc

        content = body.get("response") if isinstance(body, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise LLMExtractionError(
                error_code=ErrorCode.LLM_INVALID_OUTPUT,
                message="Ollama returned an empty response; no brief was generated.",
                status_code=502,
                retryable=True,
            )
        in_tok = body.get("prompt_eval_count", 0)
        out_tok = body.get("eval_count", 0)
        return (
            content,
            int(in_tok) if isinstance(in_tok, int) and in_tok >= 0 else 0,
            int(out_tok) if isinstance(out_tok, int) and out_tok >= 0 else 0,
        )

    def _call_openai_compatible(self, approved_text: str) -> tuple[str, int, int]:
        url = f"{self._base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self._model,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": self._system_prompt},
                {"role": "user", "content": f"Client request:\n{approved_text}"},
            ],
        }
        try:
            with httpx.Client(
                timeout=self._timeout_seconds,
                follow_redirects=False,
                transport=self._transport,
            ) as client:
                response = client.post(url, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            raise LLMExtractionError(
                error_code=ErrorCode.PROCESSING_TIMEOUT,
                message="LLM extraction timed out; no brief was generated.",
                status_code=504,
                retryable=True,
            ) from exc
        except httpx.HTTPError as exc:
            raise LLMExtractionError(
                error_code=ErrorCode.LLM_UNAVAILABLE,
                message="Could not reach the configured LLM provider; no brief was generated.",
                status_code=503,
                retryable=True,
            ) from exc

        if response.status_code != 200:
            raise LLMExtractionError(
                error_code=ErrorCode.LLM_UNAVAILABLE,
                message=(
                    f"LLM provider returned HTTP {response.status_code}; no brief was generated."
                ),
                status_code=503,
                retryable=response.status_code >= 500 or response.status_code == 429,
            )

        try:
            body = response.json()
        except ValueError as exc:
            raise LLMExtractionError(
                error_code=ErrorCode.LLM_INVALID_OUTPUT,
                message="LLM provider returned non-JSON response; no brief was generated.",
                status_code=502,
                retryable=True,
            ) from exc

        try:
            content = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMExtractionError(
                error_code=ErrorCode.LLM_INVALID_OUTPUT,
                message="LLM provider response missed message content; no brief was generated.",
                status_code=502,
                retryable=True,
            ) from exc

        if not isinstance(content, str) or not content.strip():
            raise LLMExtractionError(
                error_code=ErrorCode.LLM_INVALID_OUTPUT,
                message="LLM provider returned empty content; no brief was generated.",
                status_code=502,
                retryable=True,
            )

        usage = body.get("usage") if isinstance(body, dict) else None
        in_tok = usage.get("prompt_tokens", 0) if isinstance(usage, dict) else 0
        out_tok = usage.get("completion_tokens", 0) if isinstance(usage, dict) else 0
        return (
            content,
            int(in_tok) if isinstance(in_tok, int) and in_tok >= 0 else 0,
            int(out_tok) if isinstance(out_tok, int) and out_tok >= 0 else 0,
        )


def _parse_strict_payload(raw_text: str) -> LLMExtractionPayload:
    text = raw_text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 3 and lines[-1].strip().startswith("```"):
            text = "\n".join(lines[1:-1]).strip()
    try:
        json.loads(text)
    except ValueError as exc:
        raise LLMExtractionError(
            error_code=ErrorCode.LLM_INVALID_OUTPUT,
            message="LLM returned malformed JSON; no brief was generated.",
            status_code=502,
            retryable=True,
        ) from exc

    try:
        return LLMExtractionPayload.model_validate_json(text)
    except ValidationError as exc:
        raise LLMExtractionError(
            error_code=ErrorCode.LLM_INVALID_OUTPUT,
            message="LLM JSON did not match the strict extraction schema; no brief was generated.",
            status_code=502,
            retryable=True,
        ) from exc
