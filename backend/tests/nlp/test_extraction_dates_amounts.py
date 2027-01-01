"""Golden tests for deterministic regex + Decimal amount and date extraction."""

from datetime import date
from decimal import Decimal

import pytest

from app.nlp.dates_amounts import extract_amounts, extract_dates
from app.schemas import QuantityOperator


@pytest.mark.parametrize(
    ("text", "operator", "value", "max_value", "unit", "currency"),
    [
        ("Build up to five pages.", QuantityOperator.UP_TO, Decimal("5"), None, "pages", None),
        ("Under INR 50,000 total.", QuantityOperator.UNDER, Decimal("50000"), None, None, "INR"),
        (
            "Budget under ₹50,000.50.",
            QuantityOperator.UNDER,
            Decimal("50000.50"),
            None,
            None,
            "INR",
        ),
        ("About $2,000.", QuantityOperator.APPROX, Decimal("2000"), None, None, "USD"),
        ("At least 3 sections.", QuantityOperator.AT_LEAST, Decimal("3"), None, "sections", None),
        ("Over 10 products.", QuantityOperator.OVER, Decimal("10"), None, "products", None),
        ("3 to 5 pages.", QuantityOperator.RANGE, Decimal("3"), Decimal("5"), "pages", None),
        ("two to four weeks.", QuantityOperator.RANGE, Decimal("2"), Decimal("4"), "weeks", None),
        (
            "₹20,000 to ₹50,000.",
            QuantityOperator.RANGE,
            Decimal("20000"),
            Decimal("50000"),
            None,
            "INR",
        ),
    ],
)
def test_extract_amounts_preserves_operators_units_and_decimal(
    text: str,
    operator: QuantityOperator,
    value: Decimal,
    max_value: Decimal | None,
    unit: str | None,
    currency: str | None,
) -> None:
    amounts = extract_amounts(text)
    assert len(amounts) == 1
    item = amounts[0]
    assert item.quantity.operator == operator
    assert item.quantity.value == value
    assert item.quantity.max_value == max_value
    assert item.quantity.unit == unit
    assert item.quantity.currency == currency
    assert text[item.start_char : item.end_char] == item.exact_quote


@pytest.mark.parametrize(
    "text", ["Launch ASAP.", "Build a modern website quickly.", "Need it soon."]
)
def test_vague_timing_stays_unclear_without_guessed_date(text: str) -> None:
    dates = extract_dates(text, reference_date=date(2027, 1, 1))
    assert len(dates) == 1
    assert dates[0].is_vague is True
    assert dates[0].normalized_date is None
    assert text[dates[0].start_char : dates[0].end_char] == dates[0].exact_quote


def test_relative_date_only_resolved_when_reference_date_provided() -> None:
    text = "Launch next Friday."
    without_ref = extract_dates(text, reference_date=None)
    assert len(without_ref) == 1
    assert without_ref[0].is_vague is False
    assert without_ref[0].normalized_date is None

    with_ref = extract_dates(text, reference_date=date(2027, 1, 1))
    assert len(with_ref) == 1
    assert with_ref[0].normalized_date is not None
    assert with_ref[0].normalized_date > date(2027, 1, 1)


def test_iso_date_parses_without_dateparser() -> None:
    text = "Target launch 2027-03-15."
    dates = extract_dates(text, reference_date=None)
    assert len(dates) == 1
    assert dates[0].normalized_date == date(2027, 3, 15)
    assert dates[0].is_vague is False
