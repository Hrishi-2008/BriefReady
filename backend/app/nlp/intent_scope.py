"""Intent, polarity, phase, modality, condition, and ambiguity extraction."""

import re
from dataclasses import dataclass

from app.nlp.patterns.domain_patterns import (
    AMBIGUOUS_PRONOUN_RE,
    BUDGET_RE,
    CONDITION_RE,
    DOUBT_RE,
    EXCEPTION_RE,
    EXCLUSION_PHRASE_RE,
    FUTURE_PHASE_RE,
    MAINTENANCE_LATER_RE,
    MODALITY_PATTERNS,
    NEGATION_WORD_RE,
    NEGOTIABLE_RE,
    OPTIONAL_PHASE_RE,
    PREWORK_REQUEST_RE,
)
from app.schemas import ConditionClause, ConditionType, Modality, Phase, Polarity

_CONDITION_TYPE_MAP: dict[str, ConditionType] = {
    "if": ConditionType.IF,
    "unless": ConditionType.UNLESS,
    "before": ConditionType.BEFORE,
    "after": ConditionType.AFTER,
    "except": ConditionType.EXCEPT,
    "except for": ConditionType.EXCEPT,
    "when": ConditionType.WHEN,
}

_LEAVE_OUT_RE = re.compile(
    r"\b(?:leave\s+(?:it|them|this|that)\s+out|skip\s+(?:it|this|that)|drop\s+(?:it|this|that))\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class IntentScopeAnalysis:
    """Structured intent/scope interpretation for one clause."""

    polarity: Polarity
    phase: Phase
    modality: Modality
    conditions: tuple[ConditionClause, ...]
    is_exclusion: bool
    has_ambiguous_reference: bool
    reason_codes: tuple[str, ...]


def _map_condition_type(keyword: str) -> ConditionType:
    norm = re.sub(r"\s+", " ", keyword.strip().lower())
    return _CONDITION_TYPE_MAP.get(norm, ConditionType.OTHER)


def _extract_conditions(text: str) -> tuple[ConditionClause, ...]:
    conditions: list[ConditionClause] = []

    for match in EXCEPTION_RE.finditer(text):
        keyword = match.group(1)
        scope = match.group(2).strip()
        conditions.append(
            ConditionClause(
                condition_type=_map_condition_type(keyword),
                condition_text=match.group(0).strip(),
                # An exception reverses the enclosing negation ("no login except staff").
                polarity=Polarity.POSITIVE if NEGATION_WORD_RE.search(text) else Polarity.NEGATIVE,
                scope=scope if scope else None,
            )
        )

    for match in CONDITION_RE.finditer(text):
        keyword = match.group(1)
        scope = match.group(2).strip()
        full_cond = match.group(0).strip()
        # "if necessary" after a negotiability phrase ("we can discuss it if necessary")
        # is budget flexibility, not a conditional build requirement.
        if re.match(r"^if\s+necessary\b", full_cond, re.IGNORECASE) and NEGOTIABLE_RE.search(text):
            continue
        # "before starting" inside a pre-work request is timing of the builder question,
        # not a conditional website requirement.
        if re.match(
            r"^before\s+(?:starting|we\s+start|work\s+starts|beginning)\b",
            full_cond,
            re.IGNORECASE,
        ) and PREWORK_REQUEST_RE.search(text):
            continue
        conditions.append(
            ConditionClause(
                condition_type=_map_condition_type(keyword),
                condition_text=full_cond,
                polarity=Polarity.POSITIVE,
                scope=scope if scope else None,
            )
        )

    return tuple(conditions)


def _detect_modality(text: str) -> Modality:
    for name, pattern in MODALITY_PATTERNS:
        if pattern.search(text):
            return Modality(name)
    return Modality.UNKNOWN


_SELF_RESOLVING_SUBJECT_IT_RE = re.compile(
    r"^\s*(?:it|this)\s+(?:should|must|needs?\s+to|has\s+to|will|can|could)\b",
    re.IGNORECASE,
)
_DISCUSS_IT_BUDGET_RE = re.compile(
    r"\b(?:discuss|adjust|review|increase|stretch|revisit)\s+it\b",
    re.IGNORECASE,
)
_NEED_IT_BY_DATE_RE = re.compile(
    r"\b(?:need|want|launch|deliver|finish|complete)\s+it\s+(?:by|on|before|within|in|asap)\b",
    re.IGNORECASE,
)
_DONT_INCLUDE_IT_RE = re.compile(
    r"\b(?:leave\s+(?:it|them|this|that)\s+out|skip\s+(?:it|this|that)|"
    r"drop\s+(?:it|this|that)|don['\u2019]?t\s+(?:include|add)\s+(?:it|them|this|that)|"
    r"do\s+not\s+(?:include|add)\s+(?:it|them|this|that))\b",
    re.IGNORECASE,
)


def analyze_clause_intent(
    clause_text: str,
    *,
    prior_antecedent_count: int = 0,
    has_prior_clause: bool = False,
) -> IntentScopeAnalysis:
    """Classify polarity, phase, modality, conditions, exclusions, and pronoun ambiguity."""
    reason_codes: list[str] = []
    conditions = _extract_conditions(clause_text)

    has_doubt = bool(DOUBT_RE.search(clause_text))
    has_negation = bool(NEGATION_WORD_RE.search(clause_text)) and not (
        has_doubt
        and not re.search(
            r"\b(?:don['\u2019]?t\s+include|do\s+not\s+include|exclude|omit|no\s+)\b",
            clause_text,
            re.I,
        )
    )
    explicit_exclusion = bool(EXCLUSION_PHRASE_RE.search(clause_text))
    # Maintenance phrasing ("easy to update later") is NOT a future launch phase.
    is_maintenance_later = bool(MAINTENANCE_LATER_RE.search(clause_text))
    is_future = bool(FUTURE_PHASE_RE.search(clause_text)) and not is_maintenance_later
    is_optional = bool(OPTIONAL_PHASE_RE.search(clause_text))
    has_exception = any(
        cond.condition_type in (ConditionType.EXCEPT, ConditionType.UNLESS) for cond in conditions
    )
    has_condition = any(
        cond.condition_type
        in (
            ConditionType.IF,
            ConditionType.WHEN,
            ConditionType.BEFORE,
            ConditionType.AFTER,
            ConditionType.OTHER,
        )
        for cond in conditions
    )

    is_exclusion = explicit_exclusion and not has_exception and not has_doubt
    polarity = Polarity.NEGATIVE if (has_negation or is_exclusion) else Polarity.POSITIVE

    if is_exclusion:
        phase = Phase.EXCLUDED
        reason_codes.append("explicit_exclusion")
    elif has_doubt:
        phase = Phase.OPTIONAL
        reason_codes.append("client_uncertainty")
    elif is_future:
        phase = Phase.FUTURE
        reason_codes.append("future_phase")
    elif is_optional:
        phase = Phase.OPTIONAL
        reason_codes.append("optional_scope")
    elif has_condition and not has_negation:
        phase = Phase.CONDITIONAL
        reason_codes.append("conditional_scope")
    else:
        phase = Phase.CURRENT

    if has_exception:
        reason_codes.append("exception_present")
    if has_negation and not is_exclusion:
        reason_codes.append("negation_present")

    modality = _detect_modality(clause_text)
    if modality == Modality.PREFER:
        reason_codes.append("preference_wording")

    # Pronoun rule (§2.3): a pronoun alone NEVER makes a claim Unclear.
    # Resolve obvious project/budget references cleanly; flag ambiguity only for
    # genuinely ambiguous anaphoric exclusions/commands with 0 or >=2 plausible antecedents.
    has_pronoun = bool(AMBIGUOUS_PRONOUN_RE.search(clause_text))
    has_ambiguous_reference = False
    is_self_resolving = (
        bool(_SELF_RESOLVING_SUBJECT_IT_RE.match(clause_text))
        or (bool(_DISCUSS_IT_BUDGET_RE.search(clause_text)) and bool(BUDGET_RE.search(clause_text)))
        or bool(_NEED_IT_BY_DATE_RE.search(clause_text))
    )
    is_anaphoric_exclusion = bool(_DONT_INCLUDE_IT_RE.search(clause_text)) or bool(
        _LEAVE_OUT_RE.search(clause_text)
    )
    if has_pronoun and is_anaphoric_exclusion and not is_self_resolving:
        if prior_antecedent_count == 0 or prior_antecedent_count >= 2:
            has_ambiguous_reference = True
            reason_codes.append("ambiguous_reference")
    elif (
        has_pronoun
        and not is_self_resolving
        and not has_prior_clause
        and prior_antecedent_count == 0
        and re.search(r"^\s*(?:it|they|them|this|that)\b", clause_text, re.I)
    ):
        has_ambiguous_reference = True
        reason_codes.append("ambiguous_reference")

    return IntentScopeAnalysis(
        polarity=polarity,
        phase=phase,
        modality=modality,
        conditions=conditions,
        is_exclusion=is_exclusion,
        has_ambiguous_reference=has_ambiguous_reference,
        reason_codes=tuple(reason_codes),
    )
