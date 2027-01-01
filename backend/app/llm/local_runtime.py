"""Host-only HTTPX client for local Ollama inference (no retries, no cloud fallback)."""

import ipaddress
import time
from enum import StrEnum
from urllib.parse import urlparse

import httpx
from pydantic import Field, field_validator

from app.schemas import WarningCode
from app.schemas.source import ContractBase


class OllamaCallStatus(StrEnum):
    """Truthful operational outcome for one bounded Ollama batch request."""

    OK = "ok"
    DISABLED = "disabled"
    UNAVAILABLE = "unavailable"
    TIMEOUT = "timeout"
    INVALID_OUTPUT = "invalid_output"
    BUDGET_EXCEEDED = "budget_exceeded"


class OllamaConfig(ContractBase):
    """Strict local-only Ollama runtime configuration."""

    enabled: bool = False
    base_url: str = "http://127.0.0.1:11434"
    # No unverified model tag is forced as default; require explicit choice after benchmarking.
    model: str = Field(default="", max_length=128)
    connect_timeout_seconds: float = Field(default=2.0, gt=0.0, le=30.0)
    read_timeout_seconds: float = Field(default=8.0, gt=0.0, le=60.0)
    total_timeout_seconds: float = Field(default=8.0, gt=0.0, le=60.0)
    input_token_budget: int = Field(default=2048, ge=128, le=8192)
    output_token_budget: int = Field(default=512, ge=64, le=2048)

    @field_validator("base_url")
    @classmethod
    def enforce_local_or_private_host(cls, raw_url: str) -> str:
        """Prevent accidental routing to public/cloud endpoints."""
        parsed = urlparse(raw_url.strip())
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("Ollama base_url must be a valid http(s) URL with a host.")

        host = parsed.hostname.lower()
        if host == "localhost":
            return raw_url.rstrip("/")

        try:
            addr = ipaddress.ip_address(host)
        except ValueError as exc:
            raise ValueError(
                "Ollama base_url must target localhost, loopback, or a private IP address; "
                "public/cloud endpoints are forbidden."
            ) from exc

        if not (addr.is_loopback or addr.is_private):
            raise ValueError(
                "Ollama base_url must target loopback or a private network address only."
            )
        return raw_url.rstrip("/")


class OllamaGenerateResult(ContractBase):
    """Low-level response envelope returned by OllamaLocalRuntime."""

    status: OllamaCallStatus
    raw_text: str | None = None
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    duration_ms: float = Field(default=0.0, ge=0.0)
    warning_code: WarningCode | None = None
    error_reason: str | None = Field(default=None, max_length=200)


class OllamaLocalRuntime:
    """Backend-only HTTPX client issuing at most one non-retried JSON call per batch."""

    def __init__(
        self,
        config: OllamaConfig,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._config = config
        self._transport = transport

    @property
    def config(self) -> OllamaConfig:
        return self._config

    def generate_json(self, *, system_prompt: str, user_prompt: str) -> OllamaGenerateResult:
        """Call local Ollama /api/generate with strict timeouts, no retries, and no proxies."""
        start = time.perf_counter()

        if not self._config.enabled:
            return OllamaGenerateResult(
                status=OllamaCallStatus.DISABLED,
                duration_ms=0.0,
                warning_code=WarningCode.OLLAMA_UNAVAILABLE,
                error_reason="ollama_disabled",
            )

        if not self._config.model.strip():
            return OllamaGenerateResult(
                status=OllamaCallStatus.UNAVAILABLE,
                duration_ms=0.0,
                warning_code=WarningCode.OLLAMA_UNAVAILABLE,
                error_reason="ollama_model_not_configured",
            )

        timeout = httpx.Timeout(
            connect=self._config.connect_timeout_seconds,
            read=self._config.read_timeout_seconds,
            write=self._config.read_timeout_seconds,
            pool=self._config.total_timeout_seconds,
        )
        payload = {
            "model": self._config.model,
            "system": system_prompt,
            "prompt": user_prompt,
            "format": "json",
            "stream": False,
            "options": {
                "temperature": 0.0,
                "num_ctx": self._config.input_token_budget + self._config.output_token_budget,
                "num_predict": self._config.output_token_budget,
            },
        }

        try:
            # trust_env=False stops HTTP(S)_PROXY env vars from redirecting local traffic.
            # follow_redirects=False blocks redirect-based SSRF / cloud fallback.
            with httpx.Client(
                timeout=timeout,
                trust_env=False,
                follow_redirects=False,
                transport=self._transport,
            ) as client:
                response = client.post(f"{self._config.base_url}/api/generate", json=payload)
        except httpx.TimeoutException:
            return OllamaGenerateResult(
                status=OllamaCallStatus.TIMEOUT,
                duration_ms=round((time.perf_counter() - start) * 1000.0, 3),
                warning_code=WarningCode.OLLAMA_TIMEOUT,
                error_reason="ollama_request_timeout",
            )
        except (httpx.ConnectError, httpx.NetworkError, OSError):
            return OllamaGenerateResult(
                status=OllamaCallStatus.UNAVAILABLE,
                duration_ms=round((time.perf_counter() - start) * 1000.0, 3),
                warning_code=WarningCode.OLLAMA_UNAVAILABLE,
                error_reason="ollama_unreachable",
            )
        except httpx.HTTPError:
            return OllamaGenerateResult(
                status=OllamaCallStatus.UNAVAILABLE,
                duration_ms=round((time.perf_counter() - start) * 1000.0, 3),
                warning_code=WarningCode.OLLAMA_UNAVAILABLE,
                error_reason="ollama_http_error",
            )

        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 3)
        if response.status_code != 200:
            return OllamaGenerateResult(
                status=OllamaCallStatus.UNAVAILABLE,
                duration_ms=elapsed_ms,
                warning_code=WarningCode.OLLAMA_UNAVAILABLE,
                error_reason=f"ollama_http_{response.status_code}",
            )

        try:
            envelope = response.json()
        except ValueError:
            return OllamaGenerateResult(
                status=OllamaCallStatus.INVALID_OUTPUT,
                duration_ms=elapsed_ms,
                warning_code=WarningCode.OLLAMA_INVALID_OUTPUT,
                error_reason="ollama_envelope_not_json",
            )

        raw_text = envelope.get("response") if isinstance(envelope, dict) else None
        if not isinstance(raw_text, str) or not raw_text.strip():
            return OllamaGenerateResult(
                status=OllamaCallStatus.INVALID_OUTPUT,
                duration_ms=elapsed_ms,
                warning_code=WarningCode.OLLAMA_INVALID_OUTPUT,
                error_reason="ollama_empty_response",
            )

        input_tokens = envelope.get("prompt_eval_count", 0)
        output_tokens = envelope.get("eval_count", 0)
        return OllamaGenerateResult(
            status=OllamaCallStatus.OK,
            raw_text=raw_text,
            input_tokens=int(input_tokens)
            if isinstance(input_tokens, int) and input_tokens >= 0
            else 0,
            output_tokens=(
                int(output_tokens) if isinstance(output_tokens, int) and output_tokens >= 0 else 0
            ),
            duration_ms=elapsed_ms,
        )
