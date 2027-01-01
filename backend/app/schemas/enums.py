"""Shared strict enumerations for BriefReady domain and API contracts."""

from enum import StrEnum


class ConfirmationStatus(StrEnum):
    """Whether the client's source text supports a claim as a commitment."""

    CONFIRMED = "confirmed"
    INFERRED = "inferred"
    UNCLEAR = "unclear"
    MISSING = "missing"
    REJECTED = "rejected"


class DecisionState(StrEnum):
    """Lifecycle state of a tracked project decision."""

    MISSING = "missing"
    UNCLEAR = "unclear"
    RESOLVED = "resolved"


class Modality(StrEnum):
    """Strength of client intent expressed in a clause."""

    MUST = "must"
    SHOULD = "should"
    MAY = "may"
    PREFER = "prefer"
    UNKNOWN = "unknown"


class Phase(StrEnum):
    """Scope timing or conditionality classification for a claim."""

    CURRENT = "current"
    FUTURE = "future"
    OPTIONAL = "optional"
    CONDITIONAL = "conditional"
    EXCLUDED = "excluded"
    UNKNOWN = "unknown"


class QuantityOperator(StrEnum):
    """Comparison qualifier preserved alongside numeric or monetary values."""

    EXACT = "exact"
    UP_TO = "up_to"
    AT_LEAST = "at_least"
    UNDER = "under"
    OVER = "over"
    APPROX = "approx"
    RANGE = "range"
    UNKNOWN = "unknown"


class OwnerType(StrEnum):
    """Party responsible for fulfilling a requirement or supplying an input."""

    BUILDER = "builder"
    BUILDER_PREWORK = "builder_prework"
    CLIENT = "client"
    SHARED = "shared"
    THIRD_PARTY = "third_party"
    UNKNOWN = "unknown"


class Polarity(StrEnum):
    """Whether a claim or condition affirms or negates an action/feature."""

    POSITIVE = "positive"
    NEGATIVE = "negative"


class ConditionType(StrEnum):
    """Type of logical/temporal condition constraining a requirement."""

    IF = "if"
    UNLESS = "unless"
    BEFORE = "before"
    AFTER = "after"
    EXCEPT = "except"
    WHEN = "when"
    OTHER = "other"


class ProcessingStatus(StrEnum):
    """System processing outcome (kept strictly distinct from client decisions)."""

    OK = "ok"
    PARTIAL = "partial"
    BLOCKED_PRIVACY = "blocked_privacy"
    ERROR = "error"


class RouteUsed(StrEnum):
    """Decision-engine route taken for a claim or claim pair."""

    DETERMINISTIC = "deterministic"
    NLI = "nli"
    LOCAL_LLM = "local_llm"
    UNANSWERED = "unanswered"
    FALLBACK_ERROR = "fallback_error"


class ConflictType(StrEnum):
    """Category of contradiction or revision detected across claims."""

    QUANTITY = "quantity"
    DATE = "date"
    SCOPE = "scope"
    POLARITY = "polarity"
    CORRECTION = "correction"
    SEMANTIC = "semantic"
    UNKNOWN = "unknown"


class ConflictStatus(StrEnum):
    """Resolution status of a conflict record."""

    UNRESOLVED = "unresolved"
    RESOLVED_BY_CORRECTION = "resolved_by_correction"
    DISMISSED = "dismissed"


class EditorType(StrEnum):
    """Origin of a value shown in the review workspace."""

    SYSTEM = "system"
    FREELANCER_EDIT = "freelancer_edit"


class ItemConfirmation(StrEnum):
    """Whether edited text carries client confirmation."""

    CLIENT_CONFIRMED = "client_confirmed"
    NOT_CLIENT_CONFIRMED = "not_client_confirmed"


class WarningCode(StrEnum):
    """Non-fatal system warning codes returned alongside a review response."""

    PRIVACY_SCAN_SKIPPED = "privacy_scan_skipped"
    PRIVACY_SCAN_UNAVAILABLE = "privacy_scan_unavailable"
    OLLAMA_UNAVAILABLE = "ollama_unavailable"
    OLLAMA_TIMEOUT = "ollama_timeout"
    OLLAMA_INVALID_OUTPUT = "ollama_invalid_output"
    NLI_UNAVAILABLE = "nli_unavailable"
    NLI_TIMEOUT = "nli_timeout"
    EMBEDDINGS_UNAVAILABLE = "embeddings_unavailable"
    EVIDENCE_DOWNGRADE = "evidence_downgrade"
    REFERENCE_DATE_MISSING = "reference_date_missing"


class ErrorCode(StrEnum):
    """Stable machine-readable API error codes."""

    VALIDATION_ERROR = "validation_error"
    INVALID_REQUEST = "invalid_request"
    PAYLOAD_TOO_LARGE = "payload_too_large"
    PRIVACY_BLOCKED = "privacy_blocked"
    RATE_LIMITED = "rate_limited"
    PREPROCESSING_ERROR = "preprocessing_error"
    LLM_UNAVAILABLE = "llm_unavailable"
    LLM_INVALID_OUTPUT = "llm_invalid_output"
    PROCESSING_TIMEOUT = "processing_timeout"
    RESPONSE_SCHEMA_INVALID = "response_schema_invalid"
    NOT_FOUND = "not_found"
    INTERNAL_ERROR = "internal_error"
