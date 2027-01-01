"""Decision, deliverable, clarification-question, and review-edit contracts."""

from datetime import datetime

from pydantic import Field, field_validator, model_validator

from app.schemas.enums import DecisionState, EditorType, ItemConfirmation
from app.schemas.source import MAX_REQUEST_CHARS, ContractBase, SafeId


class DecisionRecord(ContractBase):
    """Missing, unclear, or resolved project decision (never creates confirmed scope)."""

    decision_id: SafeId
    field_key: SafeId
    state: DecisionState
    reason: str = Field(min_length=1, max_length=1_000)
    source_checklist: SafeId | None = None
    related_claim_ids: tuple[SafeId, ...] = Field(default=(), max_length=50)
    suggested_question: str | None = Field(default=None, min_length=1, max_length=500)

    @model_validator(mode="after")
    def validate_question_state(self) -> "DecisionRecord":
        if self.state != DecisionState.RESOLVED and self.suggested_question is None:
            raise ValueError("Unresolved decisions must include a suggested_question.")
        return self


class DeliverableItem(ContractBase):
    """Builder-owned, current, unconditional deliverable derived from a confirmed claim."""

    deliverable_id: SafeId
    claim_id: SafeId
    label: str = Field(min_length=1, max_length=500)
    constraints: tuple[str, ...] = Field(default=(), max_length=20)
    evidence_span_ids: tuple[SafeId, ...] = Field(min_length=1, max_length=50)
    editor_type: EditorType = EditorType.SYSTEM
    confirmation_status: ItemConfirmation = ItemConfirmation.CLIENT_CONFIRMED

    @model_validator(mode="after")
    def validate_edit_provenance(self) -> "DeliverableItem":
        if (
            self.editor_type == EditorType.FREELANCER_EDIT
            and self.confirmation_status != ItemConfirmation.NOT_CLIENT_CONFIRMED
        ):
            raise ValueError("Freelancer-edited deliverables must be marked not_client_confirmed.")
        return self


class ClarificationQuestion(ContractBase):
    """Deduplicated, prioritised question targeting an unresolved decision or conflict."""

    question_id: SafeId
    text: str = Field(min_length=1, max_length=500)
    decision_ids: tuple[SafeId, ...] = Field(default=(), max_length=20)
    conflict_ids: tuple[SafeId, ...] = Field(default=(), max_length=20)
    claim_ids: tuple[SafeId, ...] = Field(default=(), max_length=20)
    priority_score: float = Field(ge=0.0)
    scope_impact: float = Field(default=0.0, ge=0.0, le=1.0)
    cost_impact: float = Field(default=0.0, ge=0.0, le=1.0)
    timing_impact: float = Field(default=0.0, ge=0.0, le=1.0)
    uncertainty_impact: float = Field(default=0.0, ge=0.0, le=1.0)
    is_blocking_conflict: bool = False
    surface_immediately: bool = False

    @field_validator(
        "priority_score",
        "scope_impact",
        "cost_impact",
        "timing_impact",
        "uncertainty_impact",
        mode="before",
    )
    @classmethod
    def reject_bool_scores(cls, raw: object) -> object:
        if isinstance(raw, bool):
            raise ValueError("Boolean values are not valid prioritisation scores.")
        return raw

    @model_validator(mode="after")
    def validate_has_anchor(self) -> "ClarificationQuestion":
        if not self.decision_ids and not self.conflict_ids and not self.claim_ids:
            raise ValueError(
                "ClarificationQuestion must reference at least one decision, conflict, or claim."
            )
        if not self.text.strip():
            raise ValueError("Question text must not be blank.")
        return self


class ReviewEdit(ContractBase):
    """Browser-side working copy edit tagged separately from client-confirmed evidence."""

    edit_id: SafeId
    target_id: SafeId
    old_value: str = Field(max_length=MAX_REQUEST_CHARS)
    new_value: str = Field(max_length=MAX_REQUEST_CHARS)
    editor_type: EditorType
    confirmation_status: ItemConfirmation
    source_revision_id: SafeId
    timestamp: datetime

    @model_validator(mode="after")
    def validate_provenance(self) -> "ReviewEdit":
        if self.timestamp.tzinfo is None:
            raise ValueError("timestamp must include timezone information.")
        if (
            self.editor_type == EditorType.FREELANCER_EDIT
            and self.confirmation_status != ItemConfirmation.NOT_CLIENT_CONFIRMED
        ):
            raise ValueError("Freelancer edits must never carry client_confirmed status.")
        return self
