"""Deterministic regex + Decimal extractors for amounts, quantities, and dates."""

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

import dateparser

from app.nlp.patterns.domain_patterns import (
    CURRENCY_SYMBOL_MAP,
    DATE_PHRASE_RE,
    DURATION_RE,
    QUANTITY_UNITS,
    VAGUE_TIMING_RE,
    WORD_NUMBER_PATTERN,
    WORD_NUMBERS,
)
from app.schemas import QuantityOperator, QuantityValue

_OPERATOR_PREFIX = (
    r"(?P<op>up\s+to|at\s+most|no\s+more\s+than|maximum(?:\s+of)?|max(?:\.)?|"
    r"at\s+least|minimum(?:\s+of)?|min(?:\.)?|no\s+less\s+than|"
    r"under|less\s+than|below|"
    r"over|more\s+than|above|exceeding|"
    r"approx(?:imately)?|about|around|roughly|~|exactly)"
)

_NUM_STR = rf"(?:\d{{1,3}}(?:,\d{{3}})+(?:\.\d+)?|\d+(?:\.\d+)?|{WORD_NUMBER_PATTERN})"
_CURR_STR = r"(?:₹|\$|€|£|INR|USD|EUR|GBP|Rs\.?)"
_UNIT_STR = "|".join(QUANTITY_UNITS)

_CURRENCY_RANGE_RE = re.compile(
    rf"(?P<c1>{_CURR_STR})\s*(?P<v1>\d{{1,3}}(?:,\d{{3}})*(?:\.\d+)?|\d+(?:\.\d+)?)"
    rf"\s*(?:to|-|\u2013|\u2014)\s*"
    rf"(?P<c2>{_CURR_STR})?\s*(?P<v2>\d{{1,3}}(?:,\d{{3}})*(?:\.\d+)?|\d+(?:\.\d+)?)",
    re.IGNORECASE,
)

_CURRENCY_SINGLE_RE = re.compile(
    rf"(?:{_OPERATOR_PREFIX}\s+)?(?P<curr>{_CURR_STR})\s*"
    rf"(?P<val>\d{{1,3}}(?:,\d{{3}})*(?:\.\d+)?|\d+(?:\.\d+)?)",
    re.IGNORECASE,
)

_UNIT_RANGE_RE = re.compile(
    rf"(?:(?P<op>approx(?:imately)?|about|around|roughly|~)\s+)?"
    rf"(?P<v1>{_NUM_STR})\s*(?:to|-|\u2013|\u2014)\s*(?P<v2>{_NUM_STR})\s+(?P<unit>{_UNIT_STR})\b",
    re.IGNORECASE,
)

_UNIT_SINGLE_RE = re.compile(
    rf"(?:{_OPERATOR_PREFIX}\s+)?(?P<val>{_NUM_STR})\s+(?P<unit>{_UNIT_STR})\b",
    re.IGNORECASE,
)

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass(frozen=True)
class ExtractedAmount:
    """Numeric or monetary quantity anchored to character offsets."""

    quantity: QuantityValue
    start_char: int
    end_char: int
    exact_quote: str


@dataclass(frozen=True)
class ExtractedDate:
    """Explicit, relative, or vague timing mention anchored to character offsets."""

    raw_text: str
    normalized_date: date | None
    is_vague: bool
    start_char: int
    end_char: int
    exact_quote: str


def _parse_number(raw: str) -> Decimal | None:
    cleaned = raw.strip().lower().replace(",", "")
    if cleaned in WORD_NUMBERS:
        return Decimal(WORD_NUMBERS[cleaned])
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        return None
    return value if value.is_finite() else None


def _normalize_currency(raw: str) -> str | None:
    return CURRENCY_SYMBOL_MAP.get(raw.strip().lower())


def _normalize_operator(raw: str | None) -> QuantityOperator:
    if not raw:
        return QuantityOperator.EXACT
    norm = re.sub(r"\s+", " ", raw.strip().lower())
    if norm in {"up to", "at most", "no more than", "maximum", "maximum of", "max", "max."}:
        return QuantityOperator.UP_TO
    if norm in {"at least", "minimum", "minimum of", "min", "min.", "no less than"}:
        return QuantityOperator.AT_LEAST
    if norm in {"under", "less than", "below"}:
        return QuantityOperator.UNDER
    if norm in {"over", "more than", "above", "exceeding"}:
        return QuantityOperator.OVER
    if norm in {"approx", "approximately", "about", "around", "roughly", "~"}:
        return QuantityOperator.APPROX
    if norm == "exactly":
        return QuantityOperator.EXACT
    return QuantityOperator.UNKNOWN


def _overlaps(span: tuple[int, int], occupied: list[tuple[int, int]]) -> bool:
    start, end = span
    return any(start < occ_end and end > occ_start for occ_start, occ_end in occupied)


def _normalize_unit(raw: str) -> str:
    return raw.strip().lower()


def extract_amounts(text: str, *, offset_base: int = 0) -> tuple[ExtractedAmount, ...]:
    """Extract monetary and unit quantities deterministically using Decimal."""
    results: list[ExtractedAmount] = []
    occupied: list[tuple[int, int]] = []

    for match in _CURRENCY_RANGE_RE.finditer(text):
        v1 = _parse_number(match.group("v1"))
        v2 = _parse_number(match.group("v2"))
        curr = _normalize_currency(match.group("c1"))
        if v1 is None or v2 is None or curr is None or v2 < v1:
            continue
        span = (match.start(), match.end())
        occupied.append(span)
        raw = match.group(0)
        results.append(
            ExtractedAmount(
                quantity=QuantityValue(
                    raw_text=raw,
                    operator=QuantityOperator.RANGE,
                    value=v1,
                    max_value=v2,
                    currency=curr,
                ),
                start_char=offset_base + span[0],
                end_char=offset_base + span[1],
                exact_quote=raw,
            )
        )

    for match in _CURRENCY_SINGLE_RE.finditer(text):
        span = (match.start(), match.end())
        if _overlaps(span, occupied):
            continue
        val = _parse_number(match.group("val"))
        curr = _normalize_currency(match.group("curr"))
        if val is None or curr is None:
            continue
        occupied.append(span)
        raw = match.group(0)
        results.append(
            ExtractedAmount(
                quantity=QuantityValue(
                    raw_text=raw,
                    operator=_normalize_operator(match.group("op")),
                    value=val,
                    currency=curr,
                ),
                start_char=offset_base + span[0],
                end_char=offset_base + span[1],
                exact_quote=raw,
            )
        )

    for match in _UNIT_RANGE_RE.finditer(text):
        span = (match.start(), match.end())
        if _overlaps(span, occupied):
            continue
        v1 = _parse_number(match.group("v1"))
        v2 = _parse_number(match.group("v2"))
        if v1 is None or v2 is None or v2 < v1:
            continue
        occupied.append(span)
        raw = match.group(0)
        results.append(
            ExtractedAmount(
                quantity=QuantityValue(
                    raw_text=raw,
                    operator=QuantityOperator.RANGE,
                    value=v1,
                    max_value=v2,
                    unit=_normalize_unit(match.group("unit")),
                ),
                start_char=offset_base + span[0],
                end_char=offset_base + span[1],
                exact_quote=raw,
            )
        )

    for match in _UNIT_SINGLE_RE.finditer(text):
        span = (match.start(), match.end())
        if _overlaps(span, occupied):
            continue
        val = _parse_number(match.group("val"))
        if val is None:
            continue
        occupied.append(span)
        raw = match.group(0)
        results.append(
            ExtractedAmount(
                quantity=QuantityValue(
                    raw_text=raw,
                    operator=_normalize_operator(match.group("op")),
                    value=val,
                    unit=_normalize_unit(match.group("unit")),
                ),
                start_char=offset_base + span[0],
                end_char=offset_base + span[1],
                exact_quote=raw,
            )
        )

    results.sort(key=lambda item: item.start_char)
    return tuple(results)


def extract_dates(
    text: str,
    *,
    reference_date: date | None = None,
    offset_base: int = 0,
) -> tuple[ExtractedDate, ...]:
    """Extract vague and explicit dates; invoke dateparser ONLY with explicit reference_date."""
    results: list[ExtractedDate] = []
    occupied: list[tuple[int, int]] = []

    for match in DATE_PHRASE_RE.finditer(text):
        span = (match.start(), match.end())
        if _overlaps(span, occupied):
            continue
        raw = match.group(0)
        normalized: date | None = None

        if _ISO_DATE_RE.match(raw):
            try:
                normalized = date.fromisoformat(raw)
            except ValueError:
                normalized = None
        elif reference_date is not None:
            # Strip leading prepositions so dateparser resolves cleanly.
            parse_input = re.sub(r"^(?:on|by|before|after)\s+", "", raw, flags=re.IGNORECASE)
            parsed = dateparser.parse(
                parse_input,
                settings={
                    "RELATIVE_BASE": datetime(
                        reference_date.year, reference_date.month, reference_date.day
                    ),
                    "PREFER_DATES_FROM": "future",
                    "RETURN_AS_TIMEZONE_AWARE": False,
                },
            )
            if parsed is not None:
                normalized = parsed.date()

        occupied.append(span)
        results.append(
            ExtractedDate(
                raw_text=raw,
                normalized_date=normalized,
                is_vague=False,
                start_char=offset_base + span[0],
                end_char=offset_base + span[1],
                exact_quote=raw,
            )
        )

    # Relative durations ("within 3 weeks", "ideally within 10 days") are stated targets
    # without inventing a calendar date, and take precedence over vague words like "ASAP".
    for match in DURATION_RE.finditer(text):
        span = (match.start(), match.end())
        if _overlaps(span, occupied):
            continue
        raw = match.group(0)
        occupied.append(span)
        results.append(
            ExtractedDate(
                raw_text=raw,
                normalized_date=None,
                is_vague=False,
                start_char=offset_base + span[0],
                end_char=offset_base + span[1],
                exact_quote=raw,
            )
        )

    has_concrete_timing = any(not item.is_vague for item in results)

    if not has_concrete_timing:
        for match in VAGUE_TIMING_RE.finditer(text):
            span = (match.start(), match.end())
            if _overlaps(span, occupied):
                continue
            raw = match.group(0)
            occupied.append(span)
            results.append(
                ExtractedDate(
                    raw_text=raw,
                    normalized_date=None,
                    is_vague=True,
                    start_char=offset_base + span[0],
                    end_char=offset_base + span[1],
                    exact_quote=raw,
                )
            )

    results.sort(key=lambda item: item.start_char)
    return tuple(results)
