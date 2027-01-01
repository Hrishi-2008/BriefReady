"""Structured requirement claim, assessment, and conflict contracts."""

from datetime import date
from decimal import Decimal

from pydantic import Field, field_validator, model_validator

from app.schemas.enums import (
    ConditionType,
    ConfirmationStatus,
    ConflictStatus,
    ConflictType,
    Modality,
    OwnerType,
    Phase,
    Polarity,
    QuantityOperator,
    RouteUsed,
)
from app.schemas.source import MAX_REQUEST_CHARS, ContractBase, SafeId


class QuantityValue(ContractBase):
    """Exact numeric or monetary expression preserving raw wording and qualifier."""

    raw_text: str = Field(min_length=1, max_length=200)
    operator: QuantityOperator = QuantityOperator.UNKNOWN
    value: Decimal | None = None
    max_value: Decimal | None = None
    unit: str | None = Field(default=None, min_length=1, max_length=64)
    currency: str | None = Field(default=None, min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")

    @field_validator("value", "max_value", mode="before")
    @classmethod
    def validate_decimal_strict(cls, raw: object) -> object:
        """Accept Decimal or exact numeric string/int; reject bool and float."""
        if raw is None:
            return None
        if isinstance(raw, bool):
            raise ValueError("Boolean values are not valid numeric quantities.")
        if isinstance(raw, float):
            raise ValueError("Use Decimal or string instead of float to preserve exact precision.")
        if isinstance(raw, (int, str)):
            try:
                parsed = Decimal(str(raw))
            except Exception as exc:
                raise ValueError("Value must be a valid finite decimal.") from exc
            if not parsed.is_finite():
                raise ValueError("Quantity value must be finite.")
            return parsed
        if isinstance(raw, Decimal):
            if not raw.is_finite():
                raise ValueError("Quantity value must be finite.")
            return raw
        raise ValueError("Unsupported type for Decimal quantity field.")

    @model_validator(mode="after")
    def validate_range_consistency(self) -> "QuantityValue":
        if not self.raw_text.strip():
            raise ValueError("raw_text must not be blank.")
        if self.operator == QuantityOperator.RANGE:
            if self.value is None or self.max_value is None:
                raise ValueError("RANGE operator requires both value and max_value.")
            if self.max_value < self.value:
                raise ValueError("max_value must be greater than or equal to value.")
        elif self.max_value is not None:
            raise ValueError("max_value is only allowed when operator is RANGE.")
        return self


class ConditionClause(ContractBase):
    """Structured condition, exception, or temporal constraint attached to a claim."""

    condition_type: ConditionType
    condition_text: str = Field(min_length=1, max_length=MAX_REQUEST_CHARS)
    polarity: Polarity = Polarity.POSITIVE
    scope: str | None = Field(default=None, min_length=1, max_length=500)


class RequirementClaim(ContractBase):
    """Normalized candidate requirement linked to exact source evidence spans."""

    claim_id: SafeId
    source_id: SafeId
    revision_id: SafeId
    actor: str | None = Field(default=None, min_length=1, max_length=200)
    action: str = Field(min_length=1, max_length=300)
    object: str | None = Field(default=None, min_length=1, max_length=500)
    quantity: QuantityValue | None = None
    raw_date_text: str | None = Field(default=None, min_length=1, max_length=200)
    normalized_date: date | None = None
    phase: Phase = Phase.UNKNOWN
    modality: Modality = Modality.UNKNOWN
    polarity: Polarity = Polarity.POSITIVE
    conditions: tuple[ConditionClause, ...] = Field(default=(), max_length=50)
    owner: OwnerType = OwnerType.UNKNOWN
    open_details: tuple[str, ...] = Field(default=(), max_length=20)
    normalized_key: str | None = Field(default=None, min_length=1, max_length=500)
    evidence_span_ids: tuple[SafeId, ...] = Field(min_length=1, max_length=50)
    depends_on_claim_ids: tuple[SafeId, ...] = Field(default=(), max_length=50)

    @model_validator(mode="after")
    def validate_claim_fields(self) -> "RequirementClaim":
        if not self.action.strip():
            raise ValueError("action must not be blank.")
        if len(set(self.evidence_span_ids)) != len(self.evidence_span_ids):
            raise ValueError("evidence_span_ids must not contain duplicates.")
        if self.claim_id in self.depends_on_claim_ids:
            raise ValueError("A claim cannot depend on itself.")
        return self


class ClaimAssessment(ContractBase):
    """Verification result keeping extraction confidence separate from confirmation status."""

    claim_id: SafeId
    extraction_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    confirmation_status: ConfirmationStatus
    ambiguity_reason: str | None = Field(default=None, min_length=1, max_length=500)
    conflict_ids: tuple[SafeId, ...] = Field(default=(), max_length=50)
    route_used: RouteUsed = RouteUsed.DETERMINISTIC
    verifier_passed: bool = False
    reason_codes: tuple[SafeId, ...] = Field(default=(), max_length=32)

    @field_validator("extraction_confidence", mode="before")
    @classmethod
    def reject_bool_confidence(cls, raw: object) -> object:
        if isinstance(raw, bool):
            raise ValueError("Boolean values are not valid extraction confidence scores.")
        return raw

    @model_validator(mode="after")
    def validate_confirmation_gate(self) -> "ClaimAssessment":
        if self.confirmation_status == ConfirmationStatus.CONFIRMED and not self.verifier_passed:
            raise ValueError("A claim cannot be marked confirmed unless verifier_passed is True.")
        return self


class ConflictRecord(ContractBase):
    """Tracked contradiction, scope clash, or explicit client correction across claims."""

    conflict_id: SafeId
    conflict_type: ConflictType
    status: ConflictStatus = ConflictStatus.UNRESOLVED
    claim_ids: tuple[SafeId, ...] = Field(min_length=2, max_length=20)
    summary: str = Field(min_length=1, max_length=1_000)
    route_used: RouteUsed = RouteUsed.DETERMINISTIC
    winning_claim_id: SafeId | None = None
    reason_codes: tuple[SafeId, ...] = Field(default=(), max_length=32)

    @model_validator(mode="after")
    def validate_conflict_members(self) -> "ConflictRecord":
        if len(set(self.claim_ids)) != len(self.claim_ids):
            raise ValueError("conflict claim_ids must be distinct.")
        if self.winning_claim_id is not None:
            if self.status != ConflictStatus.RESOLVED_BY_CORRECTION:
                raise ValueError(
                    "winning_claim_id may only be set when status is resolved_by_correction."
                )
            if self.winning_claim_id not in self.claim_ids:
                raise ValueError("winning_claim_id must belong to claim_ids.")
        return self
