"""Safe requirement normalization preserving exact original claims and source quotes."""

import re

from app.nlp.source_index import normalize_for_matching
from app.requirements.models import NormalizedClaim
from app.schemas import RequirementClaim

_ARTICLE_RE = re.compile(r"\b(?:a|an|the|my|our|your|requested|existing)\b", re.IGNORECASE)
_SPACE_RE = re.compile(r"\s+")

# Canonical verb aliases used ONLY for matching/comparison keys.
_ACTION_SYNONYMS: dict[str, str] = {
    "make": "build",
    "create": "build",
    "develop": "build",
    "construct": "build",
    "implement": "build",
    "supply": "provide",
    "share": "send",
    "upload": "send",
    "give": "send",
    "omit": "exclude",
    "skip": "exclude",
    "drop": "exclude",
}


def _canonicalize_phrase(raw: str | None) -> str:
    if not raw:
        return ""
    norm = normalize_for_matching(raw)
    norm = _ARTICLE_RE.sub(" ", norm)
    return _SPACE_RE.sub(" ", norm).strip()


def _canonicalize_action(raw: str) -> str:
    norm = _canonicalize_phrase(raw)
    return _ACTION_SYNONYMS.get(norm, norm)


def _singularize_simple(token: str) -> str:
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def _subject_key_for(claim: RequirementClaim, norm_object: str) -> str:
    """Build a subject key for conflict comparison without conflating distinct scopes."""
    if norm_object:
        tokens = [_singularize_simple(tok) for tok in norm_object.split()]
        return " ".join(tokens)
    if claim.quantity is not None:
        if claim.quantity.currency:
            return f"budget:{claim.quantity.currency.lower()}"
        if claim.quantity.unit:
            return _singularize_simple(claim.quantity.unit.lower())
    return ""


def normalize_claim(claim: RequirementClaim, *, order_index: int = 0) -> NormalizedClaim:
    """Produce matching-only normalized keys without modifying the original RequirementClaim."""
    norm_action = _canonicalize_action(claim.action)
    norm_object = _canonicalize_phrase(claim.object)
    subject_key = _subject_key_for(claim, norm_object)

    matching_parts = [part for part in (norm_action, norm_object) if part]
    matching_text = " ".join(matching_parts)

    conditions_sig = "|".join(
        sorted(
            f"{c.condition_type.value}:{c.polarity.value}:"
            f"{_canonicalize_phrase(c.scope or c.condition_text)}"
            for c in claim.conditions
        )
    )
    qty_sig = ""
    if claim.quantity is not None:
        qty_sig = (
            f"{claim.quantity.operator.value}:{claim.quantity.value}:"
            f"{claim.quantity.max_value}:{claim.quantity.unit or ''}:"
            f"{claim.quantity.currency or ''}"
        )

    merge_key = "::".join(
        [
            _canonicalize_phrase(claim.actor),
            claim.owner.value,
            norm_action,
            subject_key,
            claim.phase.value,
            claim.polarity.value,
            conditions_sig,
            qty_sig,
        ]
    )

    return NormalizedClaim(
        claim=claim,
        normalized_action=norm_action,
        normalized_object=norm_object,
        subject_key=subject_key,
        matching_text=matching_text,
        deterministic_merge_key=merge_key,
        order_index=order_index,
    )


def normalize_claims(claims: tuple[RequirementClaim, ...]) -> tuple[NormalizedClaim, ...]:
    """Normalize a sequence of claims preserving their original order index."""
    return tuple(normalize_claim(claim, order_index=idx) for idx, claim in enumerate(claims))
