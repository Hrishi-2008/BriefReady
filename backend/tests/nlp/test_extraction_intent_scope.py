"""Tests for negation, exceptions, conditions, phase, modality, and pronoun ambiguity."""

from app.nlp.intent_scope import analyze_clause_intent
from app.schemas import ConditionType, Modality, Phase, Polarity


def test_no_login_except_staff_preserves_positive_exception() -> None:
    analysis = analyze_clause_intent("No login except for staff.")
    assert analysis.polarity == Polarity.NEGATIVE
    assert analysis.is_exclusion is False
    assert analysis.phase == Phase.CURRENT
    assert len(analysis.conditions) == 1
    assert analysis.conditions[0].condition_type == ConditionType.EXCEPT
    assert analysis.conditions[0].polarity == Polarity.POSITIVE
    assert analysis.conditions[0].scope == "staff"


def test_explicit_exclusions_marked_excluded_and_negative() -> None:
    for text in ("A blog is not required.", "Payments are out of scope.", "Don't include chat."):
        analysis = analyze_clause_intent(text)
        assert analysis.polarity == Polarity.NEGATIVE
        assert analysis.phase == Phase.EXCLUDED
        assert analysis.is_exclusion is True


def test_future_optional_conditional_and_preference() -> None:
    future = analyze_clause_intent("Add analytics in phase 2.")
    assert future.phase == Phase.FUTURE

    optional = analyze_clause_intent("Dark mode is optional and nice to have.")
    assert optional.phase == Phase.OPTIONAL

    conditional = analyze_clause_intent("Add blog if budget allows later.")
    assert conditional.phase in (Phase.FUTURE, Phase.OPTIONAL, Phase.CONDITIONAL)

    only_cond = analyze_clause_intent("Show prices when the user clicks details.")
    assert only_cond.phase == Phase.CONDITIONAL
    assert only_cond.conditions[0].condition_type == ConditionType.WHEN

    pref = analyze_clause_intent("We prefer a clean layout.")
    assert pref.modality == Modality.PREFER


def test_ambiguous_pronoun_detection() -> None:
    single = analyze_clause_intent("Leave it out.", prior_antecedent_count=1, has_prior_clause=True)
    assert single.has_ambiguous_reference is False

    none_found = analyze_clause_intent(
        "Leave it out.", prior_antecedent_count=0, has_prior_clause=False
    )
    assert none_found.has_ambiguous_reference is True

    multiple = analyze_clause_intent(
        "Leave it out.", prior_antecedent_count=2, has_prior_clause=True
    )
    assert multiple.has_ambiguous_reference is True
