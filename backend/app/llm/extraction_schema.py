"""Strict JSON contract returned by the single LLM extraction call per request."""

from enum import StrEnum

from pydantic import Field, field_validator

from app.schemas.enums import OwnerType
from app.schemas.source import ContractBase


class ExtractedItemType(StrEnum):
    """Canonical classification types returned by the extraction LLM."""

    REQUIREMENT = "requirement"
    CONSTRAINT = "constraint"
    EXCLUSION = "exclusion"
    CLIENT_INPUT = "client_input"
    CONTEXT = "context"
    UNDECIDED = "undecided"


class LLMExtractedItem(ContractBase):
    """One atomic item extracted from the request with a verbatim source quote."""

    type: ExtractedItemType
    owner: OwnerType
    label: str = Field(min_length=1, max_length=200)
    exact_quote: str = Field(min_length=1, max_length=2_000)

    @field_validator("label", "exact_quote")
    @classmethod
    def reject_blank_strings(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Value must not be blank.")
        return stripped


class LLMExtractionPayload(ContractBase):
    """Top-level strict JSON payload from the single per-request LLM extraction call."""

    project_type: str | None = Field(default=None, max_length=120)
    business_or_audience: str | None = Field(default=None, max_length=120)
    items: tuple[LLMExtractedItem, ...] = Field(default=(), max_length=100)

    @field_validator("project_type", "business_or_audience")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None
