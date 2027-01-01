"""Privacy scanner interface and honest Stage 04 adapters.

Presidio is NOT yet installed in this environment, so no adapter in Stage 04
reports full PII scanning as clean. Instead:
- Disabled scanner -> SKIPPED_DISABLED + PRIVACY_SCAN_SKIPPED warning
- Default secret-heuristic adapter -> blocks obvious secret formats, while
  explicitly reporting UNAVAILABLE for full PII detection so callers never
  mistake a heuristic check for a completed Presidio scan.
"""

import re
from enum import StrEnum
from typing import Protocol

from pydantic import Field

from app.schemas.enums import WarningCode
from app.schemas.source import ContractBase


class PrivacyScanStatus(StrEnum):
    """Truthful outcome state of a privacy scan attempt."""

    CLEAN = "clean"
    BLOCKED_SECRET = "blocked_secret"
    SKIPPED_DISABLED = "skipped_disabled"
    UNAVAILABLE = "unavailable"


class PrivacyFinding(ContractBase):
    """Metadata-only finding (never stores the matched sensitive text itself)."""

    category: str = Field(min_length=1, max_length=64)
    start_char: int = Field(ge=0)
    end_char: int = Field(gt=0)
    severity: str = Field(default="high", min_length=1, max_length=16)


class PrivacyScanResult(ContractBase):
    """Result returned by a PrivacyScanner adapter."""

    status: PrivacyScanStatus
    scanner_name: str = Field(min_length=1, max_length=64)
    full_pii_scan_executed: bool = False
    findings: tuple[PrivacyFinding, ...] = ()
    warning_code: WarningCode | None = None
    message: str = Field(min_length=1, max_length=500)


class PrivacyScanner(Protocol):
    """Injectable protocol for host-side secondary privacy checks."""

    def scan(self, text: str) -> PrivacyScanResult:
        """Inspect approved text and return a truthful PrivacyScanResult."""
        ...


# High-signal secret patterns only (never echoes matched text).
_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "private_key_block",
        re.compile(r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----"),
    ),
    (
        "aws_access_key",
        re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    ),
    (
        "github_token",
        re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
    ),
    (
        "api_secret_key",
        re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    ),
    (
        "bearer_token",
        re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{20,}\b"),
    ),
)


class DisabledPrivacyScanner:
    """Reports honestly that privacy scanning is disabled by configuration."""

    def scan(self, text: str) -> PrivacyScanResult:
        return PrivacyScanResult(
            status=PrivacyScanStatus.SKIPPED_DISABLED,
            scanner_name="disabled",
            full_pii_scan_executed=False,
            warning_code=WarningCode.PRIVACY_SCAN_SKIPPED,
            message="Secondary privacy scan is disabled by configuration.",
        )


class BasicSecretPatternScanner:
    """Checks for high-signal secret literals; truthfully reports full PII scan unavailable."""

    def scan(self, text: str) -> PrivacyScanResult:
        findings: list[PrivacyFinding] = []
        for category, pattern in _SECRET_PATTERNS:
            for match in pattern.finditer(text):
                findings.append(
                    PrivacyFinding(
                        category=category,
                        start_char=match.start(),
                        end_char=match.end(),
                    )
                )

        if findings:
            return PrivacyScanResult(
                status=PrivacyScanStatus.BLOCKED_SECRET,
                scanner_name="basic_secret_pattern_guard",
                full_pii_scan_executed=False,
                findings=tuple(findings),
                message=(
                    "Suspected secret or credential detected. Redact sensitive values "
                    "before submitting for review."
                ),
            )

        return PrivacyScanResult(
            status=PrivacyScanStatus.UNAVAILABLE,
            scanner_name="basic_secret_pattern_guard",
            full_pii_scan_executed=False,
            warning_code=WarningCode.PRIVACY_SCAN_UNAVAILABLE,
            message=(
                "Full PII scanner (Presidio) is not installed; only basic secret-pattern "
                "guard executed."
            ),
        )


def build_privacy_scanner(
    *, privacy_scan_enabled: bool, presidio_enabled: bool = False
) -> PrivacyScanner:
    """Select the configured privacy scanner without pretending unavailable engines exist."""
    if not privacy_scan_enabled:
        return DisabledPrivacyScanner()
    if presidio_enabled:
        # Presidio package and recognizer downloads are not yet verified in this environment.
        # Fall back truthfully to BasicSecretPatternScanner (never report CLEAN).
        return BasicSecretPatternScanner()
    return BasicSecretPatternScanner()
