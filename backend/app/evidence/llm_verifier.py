"""Independent deterministic verifier for single-call LLM extraction items.

Rejects any item whose:
  - exact_quote is not a verbatim substring of the active source text
  - numbers are altered or dropped (for constraints) or fabricated (for any item)
  - numeric qualifiers ("under", "up to", "at least", "over", "around") are dropped/altered
  - temporal qualifiers ("before", "by", "after", "until", "within") are dropped/altered
  - negation polarity is reversed or fabricated
  - type contradicts its exact quote (an exact quote alone does not prove the type is right)
  - owner contradicts explicit client-supply wording
"""

import re
from dataclasses import dataclass
from decimal import Decimal

from app.llm.extraction_schema import ExtractedItemType, LLMExtractedItem
from app.schemas import OwnerType, SourceRecord

_DIGIT_NUM_RE = re.compile(r"\b\d{1,3}(?:,\d{3})*(?:\.\d+)?\b|\b\d+(?:\.\d+)?\b")
_WORD_NUM_MAP: dict[str, str] = {
    "zero": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
    "ten": "10",
    "eleven": "11",
    "twelve": "12",
    "fifteen": "15",
    "twenty": "20",
    "thirty": "30",
    "forty": "40",
    "fifty": "50",
}
_WORD_NUM_RE = re.compile(
    r"\b(" + "|".join(sorted(_WORD_NUM_MAP.keys(), key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)

# Qualifier families paired with numbers.
_QUALIFIER_FAMILIES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("under", re.compile(r"\b(?:under|less\s+than|below)\b|<", re.IGNORECASE)),
    (
        "up_to",
        re.compile(r"\b(?:up\s+to|at\s+most|no\s+more\s+than|max(?:imum)?)\b", re.IGNORECASE),
    ),
    (
        "at_least",
        re.compile(r"\b(?:at\s+least|no\s+less\s+than|min(?:imum)?)\b", re.IGNORECASE),
    ),
    ("over", re.compile(r"\b(?:over|more\s+than|above|exceeding)\b|>", re.IGNORECASE)),
    (
        "approx",
        re.compile(r"\b(?:around|about|approx(?:imately)?|roughly)\b|~", re.IGNORECASE),
    ),
)

_TEMPORAL_PHRASE_RE = re.compile(
    r"\b(?P<prep>before|by|after|until|within)\s+(?:the\s+)?(?P<target>[A-Za-z0-9][A-Za-z0-9_-]*)",
    re.IGNORECASE,
)
_NON_DEADLINE_BEFORE_TARGETS = frozenset({"starting", "beginning", "we", "you", "they", "work"})

_NEGATION_MARKER_RE = re.compile(
    r"\b(?:no|not|never|none|nothing|neither|nor|without|don['\u2019]?t|do\s+not|"
    r"doesn['\u2019]?t|didn['\u2019]?t|won['\u2019]?t|can['\u2019]?t|cannot|"
    r"exclude[sd]?|excluding|omit|skip|leave\s+.+\s+out|out\s+of\s+scope)\b",
    re.IGNORECASE,
)
_DIRECT_EXCLUSION_RE = re.compile(
    r"^\s*(?:no\s+[a-z]|don['\u2019]?t\s+(?:include|add|need|want)|"
    r"do\s+not\s+(?:include|add|need|want)|leave\s+.+\s+out|exclude\s+|omit\s+|"
    r"skip\s+)|out\s+of\s+scope\b",
    re.IGNORECASE,
)
_CAUSAL_SHORTAGE_REQUEST_RE = re.compile(
    r"\b(?:have\s+no|don['\u2019]?t\s+have|do\s+not\s+have|lack(?:ing)?|missing|no\s+[a-z]+)"
    r"\b.{0,50}\b(?:so|therefore|hence)\s+(?:please\s+)?[a-z]+",
    re.IGNORECASE,
)
_EXCEPTION_RE = re.compile(r"\b(?:except|unless)\b", re.IGNORECASE)
_UNCERTAINTY_START_RE = re.compile(
    r"^\s*(?:maybe|perhaps|possibly|might|not\s+sure|unsure|undecided)\b",
    re.IGNORECASE,
)
_UNCERTAINTY_INLINE_RE = re.compile(
    r"\b(?:maybe|perhaps|possibly|not\s+sure\s+whether|unsure\s+whether)\s+"
    r"(?:a\s+|an\s+|the\s+|we\s+need\s+)?([a-z][a-z0-9\s-]{1,30}?)(?:[.,;!?]|$)",
    re.IGNORECASE,
)
_CLIENT_SUPPLY_RE = re.compile(
    r"^\s*(?:i|we)(?:['\u2019]ll|\s+will|\s+shall)?\s+"
    r"(?:send|provide|supply|share|upload|already\s+have)\b",
    re.IGNORECASE,
)
_PURE_CONTEXT_RE = re.compile(
    r"^\s*(?:we|i)\s+(?:run|own|operate|manage|are)\s+(?:a|an|the)\s+[a-z\s-]+[.!]?\s*$",
    re.IGNORECASE,
)
_REQUEST_CUE_RE = re.compile(
    r"\b(?:need|want|should|must|please|build|create|make|add|include|write|support|book|allow)\b",
    re.IGNORECASE,
)
_CONSTRAINT_CUE_RE = re.compile(
    r"(?:₹|\$|€|£|\b(?:inr|usd|eur|gbp|budget|cost|price|spend|spending|ceiling|cap|"
    r"before|by|after|until|within|deadline|launch|due|week|weeks|day|days|month|months|"
    r"asap|soon|today|tomorrow|next|this|monday|tuesday|wednesday|thursday|friday|"
    r"saturday|sunday)\b|\d)",
    re.IGNORECASE,
)
_LABEL_NEGATION_RE = re.compile(
    r"^\s*no\s+|\b(?:don['\u2019]?t|do\s+not|exclude|without|never|omit)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class VerifiedLLMItem:
    """Outcome of deterministically checking one LLM-extracted item against source text."""

    item: LLMExtractedItem
    accepted: bool
    start_char: int | None
    end_char: int | None
    exact_quote: str | None
    reason_codes: tuple[str, ...]


def _extract_normalized_numbers(text: str) -> set[str]:
    nums: set[str] = set()
    for match in _DIGIT_NUM_RE.finditer(text):
        raw = match.group(0).replace(",", "")
        try:
            normalized = format(Decimal(raw).normalize(), "f")
        except Exception:
            normalized = raw
        nums.add(normalized)
    for match in _WORD_NUM_RE.finditer(text):
        nums.add(_WORD_NUM_MAP[match.group(1).lower()])
    return nums


def _detect_qualifier_families(text: str) -> set[str]:
    return {name for name, pattern in _QUALIFIER_FAMILIES if pattern.search(text)}


def _check_numbers_preserved(item: LLMExtractedItem) -> list[str]:
    quote_nums = _extract_normalized_numbers(item.exact_quote)
    label_nums = _extract_normalized_numbers(item.label)
    failures: list[str] = []

    # Never allow fabricated numbers in label that are absent from exact_quote.
    if label_nums - quote_nums:
        failures.append("number_fabricated_or_altered")

    # Constraints (budget, counts, durations) must keep every number present in the quote.
    if item.type == ExtractedItemType.CONSTRAINT and quote_nums and not quote_nums <= label_nums:
        failures.append("number_dropped_from_constraint")

    return failures


def _check_numeric_qualifiers(item: LLMExtractedItem) -> list[str]:
    quote_nums = _extract_normalized_numbers(item.exact_quote)
    if not quote_nums:
        return []
    quote_quals = _detect_qualifier_families(item.exact_quote)
    if not quote_quals:
        return []
    label_quals = _detect_qualifier_families(item.label)
    if (
        item.type in {ExtractedItemType.CONSTRAINT, ExtractedItemType.REQUIREMENT}
        and not quote_quals <= label_quals
    ):
        # Require every numeric qualifier from the quote to be preserved in the label.
        return ["numeric_qualifier_dropped_or_altered"]
    return []


def _check_temporal_qualifiers(item: LLMExtractedItem) -> list[str]:
    if item.type not in {ExtractedItemType.CONSTRAINT, ExtractedItemType.REQUIREMENT}:
        return []
    failures: list[str] = []
    label_low = item.label.lower()
    for match in _TEMPORAL_PHRASE_RE.finditer(item.exact_quote):
        prep = match.group("prep").lower()
        target = match.group("target").lower()
        if prep == "before" and target in _NON_DEADLINE_BEFORE_TARGETS:
            continue
        if item.type == ExtractedItemType.CONSTRAINT:
            if not re.search(rf"\b{re.escape(prep)}\b", label_low):
                failures.append("temporal_qualifier_dropped_or_altered")
                break
            if target not in label_low and not _DIGIT_NUM_RE.fullmatch(target):
                failures.append("temporal_target_dropped")
                break
        elif prep in {"before", "by", "after", "until"} and (
            target in label_low and not re.search(rf"\b{re.escape(prep)}\b", label_low)
        ):
            failures.append("temporal_qualifier_dropped_or_altered")
            break
    return failures


def _check_type_matches_quote(item: LLMExtractedItem) -> list[str]:
    quote = item.exact_quote
    label = item.label
    failures: list[str] = []

    if item.type == ExtractedItemType.EXCLUSION:
        if not _NEGATION_MARKER_RE.search(quote):
            failures.append("type_contradicts_positive_quote")
        elif _CAUSAL_SHORTAGE_REQUEST_RE.search(quote):
            failures.append("type_contradicts_positive_request")

    elif item.type == ExtractedItemType.REQUIREMENT:
        if (
            _DIRECT_EXCLUSION_RE.search(quote)
            and not _EXCEPTION_RE.search(quote)
            and not _CAUSAL_SHORTAGE_REQUEST_RE.search(quote)
        ):
            failures.append("type_contradicts_exclusion")
        if _UNCERTAINTY_START_RE.search(quote):
            failures.append("type_contradicts_uncertainty")
        else:
            inline_unc = _UNCERTAINTY_INLINE_RE.search(quote)
            if inline_unc:
                unc_phrase = inline_unc.group(1).strip().lower()
                unc_tokens = [t for t in re.findall(r"[a-z0-9]+", unc_phrase) if len(t) > 2]
                label_low = label.lower()
                if unc_tokens and all(t in label_low for t in unc_tokens):
                    failures.append("type_contradicts_uncertainty")
        if _PURE_CONTEXT_RE.match(quote) and not _REQUEST_CUE_RE.search(quote):
            failures.append("type_contradicts_context")
        if _LABEL_NEGATION_RE.search(label) and not _NEGATION_MARKER_RE.search(quote):
            failures.append("negation_fabricated_in_label")
        if _CLIENT_SUPPLY_RE.search(quote) and item.owner == OwnerType.BUILDER:
            failures.append("owner_mismatch_client_input")

    elif item.type == ExtractedItemType.CONSTRAINT:
        if not _CONSTRAINT_CUE_RE.search(quote):
            failures.append("type_contradicts_constraint")

    elif item.type == ExtractedItemType.CLIENT_INPUT and item.owner == OwnerType.BUILDER:
        failures.append("owner_mismatch_client_input")

    return failures


def verify_llm_items(
    *,
    source: SourceRecord,
    items: tuple[LLMExtractedItem, ...],
) -> tuple[VerifiedLLMItem, ...]:
    """Verify every LLM-extracted item deterministically against the immutable source text."""
    text = source.approved_text
    results: list[VerifiedLLMItem] = []

    for item in items:
        quote = item.exact_quote
        start = text.find(quote)
        if start < 0:
            results.append(
                VerifiedLLMItem(
                    item=item,
                    accepted=False,
                    start_char=None,
                    end_char=None,
                    exact_quote=None,
                    reason_codes=("quote_not_found",),
                )
            )
            continue

        end = start + len(quote)
        if text[start:end] != quote:
            results.append(
                VerifiedLLMItem(
                    item=item,
                    accepted=False,
                    start_char=None,
                    end_char=None,
                    exact_quote=None,
                    reason_codes=("quote_mismatch",),
                )
            )
            continue

        failures: list[str] = []
        failures.extend(_check_numbers_preserved(item))
        failures.extend(_check_numeric_qualifiers(item))
        failures.extend(_check_temporal_qualifiers(item))
        failures.extend(_check_type_matches_quote(item))

        if failures:
            results.append(
                VerifiedLLMItem(
                    item=item,
                    accepted=False,
                    start_char=start,
                    end_char=end,
                    exact_quote=quote,
                    reason_codes=tuple(dict.fromkeys(failures)),
                )
            )
            continue

        results.append(
            VerifiedLLMItem(
                item=item,
                accepted=True,
                start_char=start,
                end_char=end,
                exact_quote=quote,
                reason_codes=("evidence_verified",),
            )
        )

    return tuple(results)
