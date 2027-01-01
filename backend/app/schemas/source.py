"""Source text, masking metadata, and Unicode evidence-span contracts."""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

# Hard character ceiling for approved request text (aligned with .env.example).
MAX_REQUEST_CHARS = 20_000
MAX_ID_LENGTH = 64

# Safe identifier format: alphanumeric start, up to 64 chars of [A-Za-z0-9._:-].
SafeId = Annotated[
    str,
    StringConstraints(
        strip_whitespace=False,
        min_length=1,
        max_length=MAX_ID_LENGTH,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$",
    ),
]

# Short language tag (e.g. "en", "en-IN").
LanguageTag = Annotated[
    str,
    StringConstraints(
        strip_whitespace=False,
        min_length=2,
        max_length=16,
        pattern=r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$",
    ),
]


class ContractBase(BaseModel):
    """Base contract model enforcing strict typing, immutability, and no extra fields."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class MaskingSpan(ContractBase):
    """Client-side redaction span mapping between masked and original text."""

    start_char: int = Field(ge=0, le=MAX_REQUEST_CHARS)
    end_char: int = Field(gt=0, le=MAX_REQUEST_CHARS)
    label: SafeId

    @model_validator(mode="after")
    def validate_bounds(self) -> "MaskingSpan":
        if self.end_char <= self.start_char:
            raise ValueError("end_char must be strictly greater than start_char.")
        return self


class SourceRecord(ContractBase):
    """Immutable snapshot of a single approved request revision."""

    source_id: SafeId
    revision_id: SafeId
    original_text: str = Field(min_length=1, max_length=MAX_REQUEST_CHARS)
    approved_text: str = Field(min_length=1, max_length=MAX_REQUEST_CHARS)
    created_at: datetime
    language: LanguageTag = "en"
    masking_spans: tuple[MaskingSpan, ...] = Field(default=(), max_length=200)

    @model_validator(mode="after")
    def validate_text_and_masking(self) -> "SourceRecord":
        if not self.original_text.strip():
            raise ValueError("original_text must not be blank or whitespace-only.")
        if not self.approved_text.strip():
            raise ValueError("approved_text must not be blank or whitespace-only.")
        if self.created_at.tzinfo is None:
            raise ValueError("created_at must include timezone information.")
        _validate_non_overlapping_spans(self.masking_spans, len(self.approved_text))
        return self


class EvidenceSpan(ContractBase):
    """Exact substring anchor in Unicode code-point offsets against the active revision."""

    span_id: SafeId
    source_id: SafeId
    revision_id: SafeId
    start_char: int = Field(ge=0, le=MAX_REQUEST_CHARS)
    end_char: int = Field(gt=0, le=MAX_REQUEST_CHARS)
    exact_quote: str = Field(min_length=1, max_length=MAX_REQUEST_CHARS)
    clause_id: SafeId | None = None

    @model_validator(mode="after")
    def validate_offset_consistency(self) -> "EvidenceSpan":
        if self.end_char <= self.start_char:
            raise ValueError("end_char must be strictly greater than start_char.")
        expected_len = self.end_char - self.start_char
        if len(self.exact_quote) != expected_len:
            raise ValueError(
                f"exact_quote length ({len(self.exact_quote)}) must equal "
                f"end_char - start_char ({expected_len}) in Unicode code points."
            )
        return self

    def matches_source(self, source: SourceRecord) -> bool:
        """Return True iff this span matches the source ID, revision ID, and exact slice."""
        if self.source_id != source.source_id or self.revision_id != source.revision_id:
            return False
        if self.end_char > len(source.approved_text):
            return False
        return source.approved_text[self.start_char : self.end_char] == self.exact_quote


def _validate_non_overlapping_spans(spans: tuple[MaskingSpan, ...], text_length: int) -> None:
    """Validate that masking spans stay inside text bounds and do not overlap."""
    ordered = sorted(spans, key=lambda span: (span.start_char, span.end_char))
    prev_end = 0
    for span in ordered:
        if span.end_char > text_length:
            raise ValueError(
                f"MaskingSpan end_char ({span.end_char}) exceeds text length ({text_length})."
            )
        if span.start_char < prev_end:
            raise ValueError("Masking spans must not overlap.")
        prev_end = span.end_char
