"""Actor, action, object, and grammatical ownership extraction using a shared spaCy Doc."""

import re
from dataclasses import dataclass
from typing import Any

from app.nlp.patterns.domain_patterns import (
    BUILDER_SUBJECT_TOKENS,
    BUILDER_VERBS,
    CLIENT_INPUT_VERBS,
    CLIENT_SUBJECT_TOKENS,
    NON_CONTENT_NOUNS,
    POLITE_BUILDER_REQUEST_RE,
    PREWORK_REQUEST_RE,
    VAGUE_OBJECT_RE,
)
from app.schemas import OwnerType

_IMPERATIVE_NEG_RE = re.compile(r"^\s*no\s+([a-z][a-z0-9_-]*)", re.IGNORECASE)
_LEAVE_OUT_RE = re.compile(r"\bleave\s+(it|them|this|that|the\s+[a-z][a-z0-9_-]*)\s+out\b", re.I)


@dataclass(frozen=True)
class ActorActionObject:
    """Extracted grammatical core and owner classification for a clause."""

    actor: str | None
    action: str
    object: str | None
    owner: OwnerType
    ownership_reason: str
    content_nouns: tuple[str, ...]


def _tokens_for_span(doc: Any, start_char: int, end_char: int) -> list[Any]:
    """Slice already-parsed tokens overlapping [start_char, end_char) without re-parsing."""
    return [tok for tok in doc if tok.idx >= start_char and (tok.idx + len(tok.text)) <= end_char]


def _extract_content_nouns(tokens: list[Any]) -> tuple[str, ...]:
    nouns: list[str] = []
    seen: set[str] = set()
    for tok in tokens:
        if tok.pos_ in {"NOUN", "PROPN"}:
            lemma = tok.lemma_.lower()
            if lemma not in NON_CONTENT_NOUNS and lemma not in seen:
                seen.add(lemma)
                nouns.append(lemma)
    return tuple(nouns)


def _extract_noun_phrase(head_token: Any) -> str:
    """Build a compact noun phrase preserving compound/adjective modifiers."""
    parts = [
        child
        for child in head_token.lefts
        if child.dep_ in {"compound", "amod", "nummod"} and not child.is_punct
    ]
    parts.append(head_token)
    parts.sort(key=lambda t: t.i)
    return " ".join(part.text for part in parts).strip()


_CLIENT_HAVE_ASSET_RE = re.compile(
    r"^\s*(?:we|i|our\s+team|the\s+client)\s+(?:already\s+)?(?:have|own)\b",
    re.IGNORECASE,
)
_CLIENT_SUPPLY_RE = re.compile(
    r"^\s*(?:we|i|our\s+team|the\s+client|client)\s+(?:will|shall|'ll|\u2019ll)?\s*"
    r"(?:send|provide|supply|share|upload|give|prepare|write)\b",
    re.IGNORECASE,
)
_STAFF_ONLY_FEATURE_RE = re.compile(
    r"\bonly\s+[a-z]+\s+need(?:s)?\s+(?:a|an|the)?\s*([a-z][a-z0-9_-]*)",
    re.IGNORECASE,
)


def _infer_owner(
    subject_lemma: str | None,
    verb_lemma: str,
    clause_text: str,
    tokens: list[Any],
) -> tuple[OwnerType, str]:
    lower_subject = (subject_lemma or "").lower()
    first_alpha = next((tok.lemma_.lower() for tok in tokens if tok.is_alpha), "")

    # Pre-work builder requests: "Let us know what you need", "provide a breakdown".
    if PREWORK_REQUEST_RE.search(clause_text):
        return OwnerType.BUILDER_PREWORK, "builder_prework_request"

    # Client-owned inputs: "We will send photos", "Client provides copy".
    if _CLIENT_SUPPLY_RE.search(clause_text) or (
        lower_subject in CLIENT_SUBJECT_TOKENS and verb_lemma in CLIENT_INPUT_VERBS
    ):
        return OwnerType.CLIENT, "client_subject_input_verb"

    if _CLIENT_HAVE_ASSET_RE.search(clause_text) or (
        lower_subject in CLIENT_SUBJECT_TOKENS and verb_lemma in {"have", "own"}
    ):
        return OwnerType.CLIENT, "client_statement_of_existing_asset"

    # Explicit exclusions and constraints on what is built belong to the builder.
    if _LEAVE_OUT_RE.search(clause_text) or _IMPERATIVE_NEG_RE.search(clause_text):
        return OwnerType.BUILDER, "scope_constraint_on_build"

    # Polite requests where the builder does the work regardless of We/It/The website subject.
    if POLITE_BUILDER_REQUEST_RE.search(clause_text):
        return OwnerType.BUILDER, "polite_builder_request"

    # Explicit builder subject or imperative delivery verb.
    if lower_subject in BUILDER_SUBJECT_TOKENS and verb_lemma in BUILDER_VERBS:
        return OwnerType.BUILDER, "builder_subject_verb"

    if first_alpha in BUILDER_VERBS and lower_subject not in CLIENT_SUBJECT_TOKENS:
        return OwnerType.BUILDER, "imperative_builder_verb"

    if lower_subject == "" and verb_lemma in BUILDER_VERBS:
        return OwnerType.BUILDER, "builder_action_verb"

    return OwnerType.UNKNOWN, "owner_not_explicit"


def extract_actor_action_object(
    doc: Any, *, start_char: int, end_char: int, clause_text: str
) -> ActorActionObject:
    """Extract actor, action, object, owner, and content nouns from a clause's spaCy tokens."""
    tokens = _tokens_for_span(doc, start_char, end_char)
    content_nouns = _extract_content_nouns(tokens)

    if not tokens:
        return ActorActionObject(
            actor=None,
            action="unspecified",
            object=None,
            owner=OwnerType.UNKNOWN,
            ownership_reason="no_tokens",
            content_nouns=(),
        )

    # Handle terse noun-negation clauses like "No login except for staff."
    neg_match = _IMPERATIVE_NEG_RE.match(clause_text)
    if neg_match:
        # Preserve qualifying modifiers (e.g. "customer accounts", "complicated animations").
        noun_tokens = [tok for tok in tokens if tok.pos_ in {"NOUN", "PROPN"}]
        if noun_tokens:
            target = _extract_noun_phrase(noun_tokens[-1]).lower()
        else:
            target = neg_match.group(1).lower()
        return ActorActionObject(
            actor=None,
            action="provide",
            object=target,
            owner=OwnerType.BUILDER,
            ownership_reason="negated_feature_constraint",
            content_nouns=content_nouns,
        )

    # Handle "Only staff need a login." -> builder deliverable for staff login.
    staff_match = _STAFF_ONLY_FEATURE_RE.search(clause_text)
    if staff_match:
        feature = staff_match.group(1).lower()
        role_match = re.search(r"\bonly\s+([a-z]+)\s+need", clause_text, re.IGNORECASE)
        role = role_match.group(1).lower() if role_match else ""
        label_obj = f"{role} {feature}".strip()
        return ActorActionObject(
            actor="builder",
            action="provide",
            object=label_obj,
            owner=OwnerType.BUILDER,
            ownership_reason="role_scoped_feature_request",
            content_nouns=content_nouns,
        )

    # Handle vague requests like "Can you make us something nice?" without inventing a task.
    vague_obj_match = VAGUE_OBJECT_RE.search(clause_text)
    if vague_obj_match and not any(
        tok.pos_ in {"NOUN", "PROPN"} and tok.lemma_.lower() not in NON_CONTENT_NOUNS
        for tok in tokens
    ):
        return ActorActionObject(
            actor="builder",
            action="unspecified",
            object=vague_obj_match.group(0).strip(),
            owner=OwnerType.UNKNOWN,
            ownership_reason="vague_request_object",
            content_nouns=content_nouns,
        )

    # Handle "Leave it out." explicitly.
    leave_match = _LEAVE_OUT_RE.search(clause_text)
    if leave_match:
        return ActorActionObject(
            actor=None,
            action="exclude",
            object=leave_match.group(1).lower(),
            owner=OwnerType.BUILDER,
            ownership_reason="explicit_exclusion_command",
            content_nouns=content_nouns,
        )

    root = next((tok for tok in tokens if tok.dep_ == "ROOT"), None)
    if root is None:
        root = next((tok for tok in tokens if tok.pos_ == "VERB"), None)
    if root is None:
        fallback_obj = next((tok.text for tok in tokens if tok.pos_ in {"NOUN", "PROPN"}), None)
        return ActorActionObject(
            actor=None,
            action="specify",
            object=fallback_obj,
            owner=OwnerType.UNKNOWN,
            ownership_reason="no_verb_root",
            content_nouns=content_nouns,
        )

    # Locate subject and direct object within this clause span.
    subj = next(
        (
            child
            for child in root.children
            if child.dep_ in {"nsubj", "nsubjpass"} and child in tokens
        ),
        None,
    )
    dobj = next(
        (
            child
            for child in root.children
            if child.dep_ in {"dobj", "obj", "attr"} and child in tokens
        ),
        None,
    )
    if dobj is None:
        # Fallback to first object of preposition inside clause if no direct object.
        dobj = next(
            (tok for tok in tokens if tok.dep_ == "pobj" and tok.pos_ in {"NOUN", "PROPN"}), None
        )

    actor = subj.text.lower() if subj is not None else None
    action = root.lemma_.lower()
    obj = _extract_noun_phrase(dobj) if dobj is not None else None

    # Special case: "Under INR 50,000" / noun-fragment root without verb.
    if root.pos_ not in {"VERB", "AUX"}:
        action = "constrain"
        if obj is None and root.pos_ in {"NOUN", "PROPN"}:
            obj = _extract_noun_phrase(root)

    owner, reason = _infer_owner(actor, action, clause_text, tokens)
    if actor is None and owner == OwnerType.BUILDER:
        actor = "builder"

    return ActorActionObject(
        actor=actor,
        action=action,
        object=obj,
        owner=owner,
        ownership_reason=reason,
        content_nouns=content_nouns,
    )
