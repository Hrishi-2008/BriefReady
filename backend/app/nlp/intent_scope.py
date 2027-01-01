"""Intent, polarity, phase, modality, condition, and ambiguity extraction."""

import re
from dataclasses import dataclass

from app.nlp.patterns.domain_patterns import (
    AMBIGUOUS_PRONOUN_RE,
    CONDITION_RE,
    EXCEPTION_RE,
    EXCLUSION_PHRASE_RE,
    FUTURE_PHASE_RE,
    MODALITY_PATTERNS,
    NEGATION_WORD_RE,
    OPTIONAL_PHASE_RE,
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
        conditions.append(
            ConditionClause(
                condition_type=_map_condition_type(keyword),
                condition_text=match.group(0).strip(),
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


def analyze_clause_intent(
    clause_text: str,
    *,
    prior_antecedent_count: int = 0,
    has_prior_clause: bool = False,
) -> IntentScopeAnalysis:
    """Classify polarity, phase, modality, conditions, exclusions, and pronoun ambiguity."""
    reason_codes: list[str] = []
    conditions = _extract_conditions(clause_text)

    has_negation = bool(NEGATION_WORD_RE.search(clause_text))
    explicit_exclusion = bool(EXCLUSION_PHRASE_RE.search(clause_text))
    is_future = bool(FUTURE_PHASE_RE.search(clause_text))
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

    is_exclusion = explicit_exclusion and not has_exception
    polarity = Polarity.NEGATIVE if (has_negation or is_exclusion) else Polarity.POSITIVE

    if is_exclusion:
        phase = Phase.EXCLUDED
        reason_codes.append("explicit_exclusion")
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

    # Flag pronoun ambiguity when an anaphoric pronoun has 0 or >=2 candidate antecedents.
    has_pronoun = bool(AMBIGUOUS_PRONOUN_RE.search(clause_text))
    has_ambiguous_reference = False
    if (
        has_pronoun
        and (
            bool(_LEAVE_OUT_RE.search(clause_text))
            or (prior_antecedent_count != 1 and not has_prior_clause)
            or prior_antecedent_count >= 2
        )
        and (prior_antecedent_count == 0 or prior_antecedent_count >= 2)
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
