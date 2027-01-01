"""Coordinator running all Stage 06 extractors over one PreprocessedDocument."""

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.nlp.dates_amounts import ExtractedAmount, ExtractedDate, extract_amounts, extract_dates
from app.nlp.entities_actions import ActorActionObject, extract_actor_action_object
from app.nlp.intent_scope import IntentScopeAnalysis, analyze_clause_intent
from app.nlp.patterns.domain_patterns import (
    BUDGET_RE,
    DOUBT_RE,
    DURATION_RE,
    NEGOTIABLE_RE,
    PREWORK_REQUEST_RE,
    SUBJECTIVE_DESIGN_RE,
    WORD_NUMBER_PATTERN,
    WORD_NUMBERS,
)
from app.nlp.preprocessing import PreprocessedDocument
from app.schemas import (
    ConfirmationStatus,
    EvidenceSpan,
    Modality,
    OwnerType,
    Phase,
    Polarity,
    QuantityOperator,
    QuantityValue,
    RequirementClaim,
)

_CORRECTION_CUE_RE = re.compile(
    r"\b(?:actually|instead|correction|sorry|make\s+that|changed?\s+to|revised?\s+to|"
    r"updated?\s+to|scratch\s+that|no,\s+make\s+it)\b",
    re.IGNORECASE,
)
_BARE_NUMBER_RE = re.compile(rf"\b(?P<num>\d+|{WORD_NUMBER_PATTERN})\b", re.IGNORECASE)
_LOOK_FEEL_RE = re.compile(
    r"\b(?:look|feel|appear|aesthetic|style|design|vibe)\b",
    re.IGNORECASE,
)
_INCLUDING_LIST_RE = re.compile(r"\bincluding\s+(.+?)\.?$", re.IGNORECASE)
_SHOWCASE_PAGE_RE = re.compile(
    r"^(?:a\s+|an\s+)?page\s+to\s+([a-z]+)\s+(?:our\s+|the\s+|your\s+)?(.+)$",
    re.IGNORECASE,
)
_ABLE_TO_PAIR_RE = re.compile(
    r"\b(?:customers?|users?|visitors?|clients?|members?)\s+to\s+be\s+able\s+to\s+(.+?)"
    r"\s+and\s+(.+?)\.?$",
    re.IGNORECASE,
)
_WANT_PAIR_RE = re.compile(
    r"^\s*(?:we|i)\s+(?:want|need|would\s+like)\s+(?!the\s+\w+\s+to\s+look)(.+?)"
    r"\s+and\s+(.+?)\.?$",
    re.IGNORECASE,
)
_DONT_NEED_OR_RE = re.compile(
    r"\b(?:don['\u2019]?t|do\s+not)\s+(?:need|want|include|add)\s+(.+?)\s+or\s+(?:any\s+)?(.+?)\.?$",
    re.IGNORECASE,
)
_PREWORK_PAIR_RE = re.compile(
    r"\b(?:please\s+)?(?:let\s+us\s+know|tell\s+us)\s+(what\s+you\s+(?:would\s+)?need.+?)"
    r"\s+and\s+((?:provide|give|send|share)\s+a\s+(?:breakdown|quote|proposal|estimate|timeline|plan).*?)\.?$",
    re.IGNORECASE,
)
_DOUBT_TARGET_RE = re.compile(
    r"\b(?:not\s+sure|unsure|haven['\u2019]?t\s+decided|undecided)\s+"
    r"(?:whether\s+we\s+need|if\s+we\s+need|whether|if|about)\s+(?:a\s+|an\s+|the\s+)?"
    r"(.+?)(?:\s+yet)?\.?$",
    re.IGNORECASE,
)
_EASY_UPDATE_RE = re.compile(
    r"\beasy\s+(?:for\s+us\s+|for\s+the\s+client\s+|for\s+\w+\s+)?to\s+(update|edit|manage|maintain)\b",
    re.IGNORECASE,
)
_DEVICE_LIST_RE = re.compile(
    r"\bwork\s+(?:properly\s+|well\s+)?on\s+(.+?)\.?$",
    re.IGNORECASE,
)
_BUILD_WEBSITE_RE = re.compile(
    r"\b(?:build|create|design|develop|make)\s+(?:a\s+|an\s+)?([a-z\s-]+?(?:website|site|app|application|platform|portal|store))"
    r"(?:\s+for\s+(?:our\s+|my\s+|a\s+|an\s+)?(.+?))?\.?$",
    re.IGNORECASE,
)
_CLIENT_HAVE_RE = re.compile(
    r"^\s*(?:we|i)\s+(?:already\s+)?have\s+(.+?)\.?$",
    re.IGNORECASE,
)
_CLIENT_PROVIDE_RE = re.compile(
    r"^\s*(?:we|i)\s+(?:will|'ll|\u2019ll)?\s*(?:provide|send|supply|share|upload|prepare)\s+(.+?)\.?$",
    re.IGNORECASE,
)
_SIMPLE_EXCLUSION_RE = re.compile(
    r"\b(?:please\s+)?(?:don['\u2019]?t|do\s+not)\s+(?:include|add|need|want)\s+"
    r"(.+?)(?:\s+for\s+now)?\.?$",
    re.IGNORECASE,
)
_LIST_SPLIT_RE = re.compile(r"\s*,\s*|\s+and\s+", re.IGNORECASE)
_LEADING_ARTICLE_RE = re.compile(r"^(?:a|an|the|any|some)\s+", re.IGNORECASE)
_LEADING_SO_PLEASE_RE = re.compile(r"^\s*(?:so\s+)?(?:please\s+)?", re.IGNORECASE)


@dataclass(frozen=True)
class CandidateExtraction:
    """Extracted requirement candidate paired with exact evidence and separate confidence."""

    claim: RequirementClaim
    evidence_span: EvidenceSpan
    extraction_confidence: float
    suggested_status: ConfirmationStatus
    has_ambiguous_reference: bool
    is_vague_timing: bool
    ownership_reason: str
    reason_codes: tuple[str, ...]


@dataclass(frozen=True)
class ExtractionResult:
    """All candidate claims and spans extracted from a single parsed document."""

    source_id: str
    revision_id: str
    candidates: tuple[CandidateExtraction, ...]
    evidence_spans: tuple[EvidenceSpan, ...]
    amounts: tuple[ExtractedAmount, ...]
    dates: tuple[ExtractedDate, ...]
    parse_count: int


def _open_details_for_text(text: str) -> tuple[str, ...]:
    """Attach plain-language open details to confirmed-but-underspecified requirements."""
    lower = text.lower()
    details: list[str] = []
    if re.search(r"\bseo\b", lower):
        details.append("What counts as basic SEO")
    if re.search(r"\b(?:loading\s+speed|page\s+speed|load\s+time|performance)\b", lower):
        details.append("Target loading speed measure")
    if re.search(r"\b(?:get\s+in\s+touch|contact\s+us|reach\s+us)\b", lower):
        details.append("Contact method (form, email, phone, or WhatsApp)")
    if _EASY_UPDATE_RE.search(text):
        details.append("Who updates what and whether a CMS is needed")
    if DURATION_RE.search(text):
        details.append("Start point of the timeline and whether it is firm")
    return tuple(details)


def _clean_item_phrase(raw: str) -> str:
    cleaned = _LEADING_ARTICLE_RE.sub("", raw.strip().rstrip(".!,;"))
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _format_listed_page(raw: str) -> str:
    cleaned = _clean_item_phrase(raw)
    showcase = _SHOWCASE_PAGE_RE.match(raw.strip().rstrip(".!"))
    if showcase:
        verb = showcase.group(1).strip().lower()
        target = showcase.group(2).strip().rstrip(".!")
        return f"{target} {verb} page".strip()
    return cleaned


def _parse_bare_number(text: str) -> tuple[str, Decimal] | None:
    match = _BARE_NUMBER_RE.search(text)
    if not match:
        return None
    raw = match.group("num")
    low = raw.lower()
    if low in WORD_NUMBERS:
        return raw, Decimal(WORD_NUMBERS[low])
    try:
        return raw, Decimal(low)
    except Exception:
        return None


def _build_subclaim_candidates(
    *,
    clause_text: str,
    span: EvidenceSpan,
    source_id: str,
    revision_id: str,
    clause_amounts: tuple[ExtractedAmount, ...],
    clause_dates: tuple[ExtractedDate, ...],
    intent: IntentScopeAnalysis,
    next_claim_id: callable,
) -> list[CandidateExtraction] | None:
    """Decompose known multi-requirement grammatical patterns into atomic grounded claims.

    Every emitted sub-claim shares the exact immutable EvidenceSpan of the source clause.
    Returns None when standard single-claim extraction should run.
    """
    stripped = _LEADING_SO_PLEASE_RE.sub("", clause_text.strip())
    is_duration_clause = any(
        not d.is_vague and d.normalized_date is None and DURATION_RE.search(d.raw_text)
        for d in clause_dates
    )
    primary_date = clause_dates[0] if clause_dates else None

    # 1. Pre-work builder request pair ("let us know what you need ... and provide a breakdown").
    prework_pair = _PREWORK_PAIR_RE.search(clause_text)
    if prework_pair:
        part1 = _clean_item_phrase(prework_pair.group(1))
        part2 = _clean_item_phrase(prework_pair.group(2))
        results: list[CandidateExtraction] = []
        for action_verb, obj_text in (
            ("confirm", f"tell client {part1}"),
            ("provide", re.sub(r"^(?:provide|give|send|share)\s+", "", part2, flags=re.I)),
        ):
            cid = next_claim_id()
            claim = RequirementClaim(
                claim_id=cid,
                source_id=source_id,
                revision_id=revision_id,
                actor="builder",
                action=action_verb,
                object=obj_text,
                phase=Phase.CURRENT,
                modality=Modality.MUST,
                polarity=Polarity.POSITIVE,
                owner=OwnerType.BUILDER_PREWORK,
                normalized_key=f"builder_prework:{action_verb}:{obj_text.lower()}",
                evidence_span_ids=(span.span_id,),
            )
            results.append(
                CandidateExtraction(
                    claim=claim,
                    evidence_span=span,
                    extraction_confidence=0.88,
                    suggested_status=ConfirmationStatus.CONFIRMED,
                    has_ambiguous_reference=False,
                    is_vague_timing=False,
                    ownership_reason="builder_prework_request",
                    reason_codes=("builder_prework",),
                )
            )
        return results

    # 2. Subjective design direction ("We want the website to look professional, clean...").
    if _LOOK_FEEL_RE.search(clause_text) and SUBJECTIVE_DESIGN_RE.search(clause_text):
        words = list(
            dict.fromkeys(m.group(0).lower() for m in SUBJECTIVE_DESIGN_RE.finditer(clause_text))
        )
        if words:
            obj = f"design direction ({', '.join(words)})"
            cid = next_claim_id()
            claim = RequirementClaim(
                claim_id=cid,
                source_id=source_id,
                revision_id=revision_id,
                actor="builder",
                action="style",
                object=obj,
                phase=Phase.CURRENT,
                modality=Modality.UNKNOWN,
                polarity=Polarity.POSITIVE,
                owner=OwnerType.BUILDER,
                open_details=("Share example sites that match the desired look and feel",),
                normalized_key=f"builder:style:{obj.lower()}",
                evidence_span_ids=(span.span_id,),
            )
            return [
                CandidateExtraction(
                    claim=claim,
                    evidence_span=span,
                    extraction_confidence=0.85,
                    suggested_status=ConfirmationStatus.UNCLEAR,
                    has_ambiguous_reference=False,
                    is_vague_timing=False,
                    ownership_reason="polite_builder_request",
                    reason_codes=("subjective_design_direction",),
                )
            ]

    # 3. Quantified list with "including X, Y, Z and W" (pages/screens/sections).
    incl_match = _INCLUDING_LIST_RE.search(clause_text)
    if incl_match and clause_amounts:
        primary_amount = clause_amounts[0].quantity
        results = []
        # Base quantity claim (e.g. "around 5-7 pages").
        unit = primary_amount.unit or "items"
        cid = next_claim_id()
        base_claim = RequirementClaim(
            claim_id=cid,
            source_id=source_id,
            revision_id=revision_id,
            actor="builder",
            action="build",
            object=unit,
            quantity=primary_amount,
            phase=Phase.CURRENT,
            modality=intent.modality,
            polarity=Polarity.POSITIVE,
            owner=OwnerType.BUILDER,
            normalized_key=f"builder:build:{unit.lower()}",
            evidence_span_ids=(span.span_id,),
        )
        results.append(
            CandidateExtraction(
                claim=base_claim,
                evidence_span=span,
                extraction_confidence=0.92,
                suggested_status=ConfirmationStatus.CONFIRMED,
                has_ambiguous_reference=False,
                is_vague_timing=False,
                ownership_reason="polite_builder_request",
                reason_codes=(),
            )
        )
        raw_items = [p.strip() for p in _LIST_SPLIT_RE.split(incl_match.group(1)) if p.strip()]
        for item in raw_items:
            formatted = _format_listed_page(item)
            if not formatted:
                continue
            cid = next_claim_id()
            item_claim = RequirementClaim(
                claim_id=cid,
                source_id=source_id,
                revision_id=revision_id,
                actor="builder",
                action="include",
                object=formatted,
                phase=Phase.CURRENT,
                modality=intent.modality,
                polarity=Polarity.POSITIVE,
                owner=OwnerType.BUILDER,
                normalized_key=f"builder:include:{formatted.lower()}",
                evidence_span_ids=(span.span_id,),
            )
            results.append(
                CandidateExtraction(
                    claim=item_claim,
                    evidence_span=span,
                    extraction_confidence=0.88,
                    suggested_status=ConfirmationStatus.CONFIRMED,
                    has_ambiguous_reference=False,
                    is_vague_timing=False,
                    ownership_reason="polite_builder_request",
                    reason_codes=(),
                )
            )
        return results

    # 4. Paired user capability request ("customers to be able to X and Y").
    able_match = _ABLE_TO_PAIR_RE.search(clause_text)
    if able_match:
        results = []
        for raw_part in (able_match.group(1), able_match.group(2)):
            phrase = _clean_item_phrase(re.sub(r"\bour\b", "", raw_part, flags=re.I))
            phrase = re.sub(r"\s+with\s+us$", "", phrase, flags=re.I).strip()
            if not phrase:
                continue
            open_details = _open_details_for_text(phrase)
            cid = next_claim_id()
            claim = RequirementClaim(
                claim_id=cid,
                source_id=source_id,
                revision_id=revision_id,
                actor="builder",
                action="enable",
                object=phrase,
                phase=Phase.CURRENT,
                modality=Modality.UNKNOWN,
                polarity=Polarity.POSITIVE,
                owner=OwnerType.BUILDER,
                open_details=open_details,
                normalized_key=f"builder:enable:{phrase.lower()}",
                evidence_span_ids=(span.span_id,),
            )
            results.append(
                CandidateExtraction(
                    claim=claim,
                    evidence_span=span,
                    extraction_confidence=0.88,
                    suggested_status=ConfirmationStatus.CONFIRMED,
                    has_ambiguous_reference=False,
                    is_vague_timing=False,
                    ownership_reason="polite_builder_request",
                    reason_codes=(),
                )
            )
        if results:
            return results

    # 5. Negated "or" list ("We don't need a blog or any complicated animations.").
    or_excl_match = _DONT_NEED_OR_RE.search(clause_text)
    if or_excl_match:
        results = []
        for raw_part in (or_excl_match.group(1), or_excl_match.group(2)):
            obj = _clean_item_phrase(raw_part)
            if not obj:
                continue
            cid = next_claim_id()
            claim = RequirementClaim(
                claim_id=cid,
                source_id=source_id,
                revision_id=revision_id,
                actor="builder",
                action="exclude",
                object=obj,
                phase=Phase.EXCLUDED,
                modality=Modality.UNKNOWN,
                polarity=Polarity.NEGATIVE,
                owner=OwnerType.BUILDER,
                normalized_key=f"builder:exclude:{obj.lower()}",
                evidence_span_ids=(span.span_id,),
            )
            results.append(
                CandidateExtraction(
                    claim=claim,
                    evidence_span=span,
                    extraction_confidence=0.9,
                    suggested_status=ConfirmationStatus.CONFIRMED,
                    has_ambiguous_reference=False,
                    is_vague_timing=False,
                    ownership_reason="scope_constraint_on_build",
                    reason_codes=("explicit_exclusion",),
                )
            )
        if results:
            return results

    # 6. Paired "We want/need X and Y" (e.g. "We want basic SEO and good loading speed.").
    want_pair = _WANT_PAIR_RE.search(clause_text)
    if want_pair and not clause_amounts and not clause_dates and not DOUBT_RE.search(clause_text):
        p1 = _clean_item_phrase(want_pair.group(1))
        p2 = _clean_item_phrase(want_pair.group(2))
        if p1 and p2 and "someone to" not in p1.lower() and "to be" not in p1.lower():
            results = []
            for obj in (p1, p2):
                open_details = _open_details_for_text(obj)
                cid = next_claim_id()
                claim = RequirementClaim(
                    claim_id=cid,
                    source_id=source_id,
                    revision_id=revision_id,
                    actor="builder",
                    action="include",
                    object=obj,
                    phase=Phase.CURRENT,
                    modality=Modality.UNKNOWN,
                    polarity=Polarity.POSITIVE,
                    owner=OwnerType.BUILDER,
                    open_details=open_details,
                    normalized_key=f"builder:include:{obj.lower()}",
                    evidence_span_ids=(span.span_id,),
                )
                results.append(
                    CandidateExtraction(
                        claim=claim,
                        evidence_span=span,
                        extraction_confidence=0.88,
                        suggested_status=ConfirmationStatus.CONFIRMED,
                        has_ambiguous_reference=False,
                        is_vague_timing=False,
                        ownership_reason="polite_builder_request",
                        reason_codes=(),
                    )
                )
            return results

    # 7. Doubt / undecided feature clause ("not sure whether we need ... yet").
    doubt_match = _DOUBT_TARGET_RE.search(clause_text)
    if doubt_match:
        target = _clean_item_phrase(doubt_match.group(1))
        if target:
            cid = next_claim_id()
            claim = RequirementClaim(
                claim_id=cid,
                source_id=source_id,
                revision_id=revision_id,
                actor="builder",
                action="decide",
                object=target,
                phase=Phase.OPTIONAL,
                modality=Modality.UNKNOWN,
                polarity=Polarity.POSITIVE,
                owner=OwnerType.BUILDER,
                normalized_key=f"builder:decide:{target.lower()}",
                evidence_span_ids=(span.span_id,),
            )
            return [
                CandidateExtraction(
                    claim=claim,
                    evidence_span=span,
                    extraction_confidence=0.86,
                    suggested_status=ConfirmationStatus.UNCLEAR,
                    has_ambiguous_reference=False,
                    is_vague_timing=False,
                    ownership_reason="client_uncertainty",
                    reason_codes=("client_uncertainty",),
                )
            ]

    # 8. Maintenance / easy-to-update requirement ("easy for us to update later").
    upd_match = _EASY_UPDATE_RE.search(clause_text)
    if upd_match:
        cid = next_claim_id()
        verb = upd_match.group(1).lower()
        obj = f"client can {verb} the site"
        claim = RequirementClaim(
            claim_id=cid,
            source_id=source_id,
            revision_id=revision_id,
            actor="builder",
            action="enable",
            object=obj,
            phase=Phase.CURRENT,
            modality=Modality.MUST,
            polarity=Polarity.POSITIVE,
            owner=OwnerType.BUILDER,
            open_details=("Who updates what and whether a CMS is needed",),
            normalized_key=f"builder:enable:{obj.lower()}",
            evidence_span_ids=(span.span_id,),
        )
        return [
            CandidateExtraction(
                claim=claim,
                evidence_span=span,
                extraction_confidence=0.88,
                suggested_status=ConfirmationStatus.CONFIRMED,
                has_ambiguous_reference=False,
                is_vague_timing=False,
                ownership_reason="polite_builder_request",
                reason_codes=(),
            )
        ]

    # 9. Device / responsive compatibility ("work properly on mobile, tablets, desktops").
    dev_match = _DEVICE_LIST_RE.search(clause_text)
    if dev_match:
        devices = _clean_item_phrase(dev_match.group(1))
        if devices:
            cid = next_claim_id()
            obj = f"{devices} support"
            claim = RequirementClaim(
                claim_id=cid,
                source_id=source_id,
                revision_id=revision_id,
                actor="builder",
                action="support",
                object=obj,
                phase=Phase.CURRENT,
                modality=intent.modality,
                polarity=Polarity.POSITIVE,
                owner=OwnerType.BUILDER,
                normalized_key=f"builder:support:{obj.lower()}",
                evidence_span_ids=(span.span_id,),
            )
            return [
                CandidateExtraction(
                    claim=claim,
                    evidence_span=span,
                    extraction_confidence=0.9,
                    suggested_status=ConfirmationStatus.CONFIRMED,
                    has_ambiguous_reference=False,
                    is_vague_timing=False,
                    ownership_reason="polite_builder_request",
                    reason_codes=(),
                )
            ]

    # 10. Duration preference ("ideally within 3 weeks", overriding "ASAP").
    if is_duration_clause and primary_date is not None:
        cid = next_claim_id()
        # Keep raw_date_text as the duration; do NOT attach "3 weeks" as a count quantity.
        claim = RequirementClaim(
            claim_id=cid,
            source_id=source_id,
            revision_id=revision_id,
            actor="builder",
            action="deliver",
            object="preferred completion target",
            raw_date_text=primary_date.raw_text,
            normalized_date=None,
            phase=Phase.CURRENT,
            modality=Modality.PREFER,
            polarity=Polarity.POSITIVE,
            owner=OwnerType.BUILDER,
            open_details=("Start point of the timeline and whether it is firm",),
            normalized_key="builder:deliver:preferred_completion_target",
            evidence_span_ids=(span.span_id,),
        )
        return [
            CandidateExtraction(
                claim=claim,
                evidence_span=span,
                extraction_confidence=0.9,
                suggested_status=ConfirmationStatus.CONFIRMED,
                has_ambiguous_reference=False,
                is_vague_timing=False,
                ownership_reason="stated_target_duration",
                reason_codes=("target_duration",),
            )
        ]

    # 11. Clean exclusion phrase ("so please don't include payment integration for now.").
    simple_excl = _SIMPLE_EXCLUSION_RE.search(stripped)
    if simple_excl and not intent.has_ambiguous_reference and not intent.conditions:
        target = _clean_item_phrase(simple_excl.group(1))
        for_now = " (for now)" if re.search(r"\bfor\s+now\b", clause_text, re.I) else ""
        if target and target.lower() not in {"it", "them", "this", "that"}:
            cid = next_claim_id()
            obj = f"{target}{for_now}"
            claim = RequirementClaim(
                claim_id=cid,
                source_id=source_id,
                revision_id=revision_id,
                actor="builder",
                action="exclude",
                object=obj,
                phase=Phase.EXCLUDED,
                modality=Modality.UNKNOWN,
                polarity=Polarity.NEGATIVE,
                owner=OwnerType.BUILDER,
                normalized_key=f"builder:exclude:{obj.lower()}",
                evidence_span_ids=(span.span_id,),
            )
            return [
                CandidateExtraction(
                    claim=claim,
                    evidence_span=span,
                    extraction_confidence=0.9,
                    suggested_status=ConfirmationStatus.CONFIRMED,
                    has_ambiguous_reference=False,
                    is_vague_timing=False,
                    ownership_reason="scope_constraint_on_build",
                    reason_codes=("explicit_exclusion",),
                )
            ]

    # 12. "We are looking for someone to build a modern website for our clothing brand."
    build_site = _BUILD_WEBSITE_RE.search(clause_text)
    if (
        build_site
        and not clause_amounts
        and not clause_dates
        and "looking for" in clause_text.lower()
    ):
        site_desc = _clean_item_phrase(build_site.group(1))
        # Strip leading subjective adjective from project type; keep it in open_details.
        sub_words = [m.group(0).lower() for m in SUBJECTIVE_DESIGN_RE.finditer(site_desc)]
        core_site = _clean_item_phrase(SUBJECTIVE_DESIGN_RE.sub("", site_desc))
        audience = _clean_item_phrase(build_site.group(2) or "")
        obj = f"{core_site} for {audience}".strip() if audience else core_site
        open_details = (
            (f"Design direction ({', '.join(sub_words)}): share example sites",)
            if sub_words
            else ()
        )
        cid = next_claim_id()
        claim = RequirementClaim(
            claim_id=cid,
            source_id=source_id,
            revision_id=revision_id,
            actor="builder",
            action="build",
            object=obj,
            phase=Phase.CURRENT,
            modality=Modality.MUST,
            polarity=Polarity.POSITIVE,
            owner=OwnerType.BUILDER,
            open_details=open_details,
            normalized_key=f"builder:build:{obj.lower()}",
            evidence_span_ids=(span.span_id,),
        )
        return [
            CandidateExtraction(
                claim=claim,
                evidence_span=span,
                extraction_confidence=0.92,
                suggested_status=ConfirmationStatus.CONFIRMED,
                has_ambiguous_reference=False,
                is_vague_timing=False,
                ownership_reason="polite_builder_request",
                reason_codes=("has_subjective_modifier",) if sub_words else (),
            )
        ]

    # 13. Full client asset lists ("We already have a logo and some product photographs.").
    have_match = _CLIENT_HAVE_RE.match(clause_text)
    if have_match and " and " in have_match.group(1).lower():
        obj = _clean_item_phrase(have_match.group(1))
        if obj:
            cid = next_claim_id()
            claim = RequirementClaim(
                claim_id=cid,
                source_id=source_id,
                revision_id=revision_id,
                actor="we",
                action="have",
                object=obj,
                phase=Phase.CURRENT,
                modality=Modality.UNKNOWN,
                polarity=Polarity.POSITIVE,
                owner=OwnerType.CLIENT,
                normalized_key=f"client:have:{obj.lower()}",
                evidence_span_ids=(span.span_id,),
            )
            return [
                CandidateExtraction(
                    claim=claim,
                    evidence_span=span,
                    extraction_confidence=0.9,
                    suggested_status=ConfirmationStatus.CONFIRMED,
                    has_ambiguous_reference=False,
                    is_vague_timing=False,
                    ownership_reason="client_statement_of_existing_asset",
                    reason_codes=(),
                )
            ]

    provide_match = _CLIENT_PROVIDE_RE.match(clause_text)
    if provide_match and " and " in provide_match.group(1).lower():
        obj = _clean_item_phrase(provide_match.group(1))
        if obj:
            cid = next_claim_id()
            claim = RequirementClaim(
                claim_id=cid,
                source_id=source_id,
                revision_id=revision_id,
                actor="we",
                action="provide",
                object=obj,
                phase=Phase.CURRENT,
                modality=Modality.UNKNOWN,
                polarity=Polarity.POSITIVE,
                owner=OwnerType.CLIENT,
                normalized_key=f"client:provide:{obj.lower()}",
                evidence_span_ids=(span.span_id,),
            )
            return [
                CandidateExtraction(
                    claim=claim,
                    evidence_span=span,
                    extraction_confidence=0.9,
                    suggested_status=ConfirmationStatus.CONFIRMED,
                    has_ambiguous_reference=False,
                    is_vague_timing=False,
                    ownership_reason="client_subject_input_verb",
                    reason_codes=(),
                )
            ]

    return None


def _score_extraction_confidence(
    aao: ActorActionObject,
    intent: IntentScopeAnalysis,
    clause_amounts: tuple[ExtractedAmount, ...],
    clause_dates: tuple[ExtractedDate, ...],
) -> float:
    """Estimate deterministic parser confidence (NOT requirement confirmation)."""
    score = 0.7
    if aao.action not in {"unspecified", "specify"}:
        score += 0.1
    if aao.object is not None:
        score += 0.05
    if clause_amounts or clause_dates:
        score += 0.05
    if aao.owner != OwnerType.UNKNOWN:
        score += 0.05
    if intent.has_ambiguous_reference:
        score -= 0.15
    if any(d.is_vague for d in clause_dates):
        score -= 0.05
    return round(max(0.1, min(0.98, score)), 2)


def _suggest_status(
    aao: ActorActionObject,
    intent: IntentScopeAnalysis,
    clause_dates: tuple[ExtractedDate, ...],
) -> tuple[ConfirmationStatus, tuple[str, ...]]:
    """Propose conservative initial status; Stage 10 evidence gate remains authoritative."""
    reasons = list(intent.reason_codes)
    has_vague_date = any(d.is_vague for d in clause_dates)
    if has_vague_date:
        reasons.append("vague_timing")
        return ConfirmationStatus.UNCLEAR, tuple(dict.fromkeys(reasons))
    if intent.has_ambiguous_reference:
        return ConfirmationStatus.UNCLEAR, tuple(dict.fromkeys(reasons))
    if "client_uncertainty" in reasons:
        return ConfirmationStatus.UNCLEAR, tuple(dict.fromkeys(reasons))
    if intent.phase in (Phase.FUTURE, Phase.OPTIONAL) or intent.modality == Modality.PREFER:
        return ConfirmationStatus.INFERRED, tuple(dict.fromkeys(reasons))
    if intent.phase == Phase.CONDITIONAL:
        return ConfirmationStatus.UNCLEAR, tuple(dict.fromkeys(reasons))
    if aao.action == "unspecified":
        reasons.append("vague_request" if aao.object else "unspecified_action")
        return ConfirmationStatus.UNCLEAR, tuple(dict.fromkeys(reasons))
    if aao.action == "specify" and aao.object is None:
        reasons.append("low_semantic_content")
        return ConfirmationStatus.UNCLEAR, tuple(dict.fromkeys(reasons))
    return ConfirmationStatus.CONFIRMED, tuple(dict.fromkeys(reasons))


def extract_candidates(
    preprocessed: PreprocessedDocument,
    *,
    reference_date: date | None = None,
) -> ExtractionResult:
    """Run entities/actions, dates/amounts, and intent/scope over the single parsed Doc."""
    source_index = preprocessed.source_index
    doc = preprocessed.doc

    candidates: list[CandidateExtraction] = []
    evidence_spans: list[EvidenceSpan] = []
    all_amounts: list[ExtractedAmount] = []
    all_dates: list[ExtractedDate] = []

    prior_content_nouns: list[str] = []
    last_quantity_unit: str | None = None
    last_quantity_currency: str | None = None
    claim_counter = 0

    def _next_claim_id() -> str:
        nonlocal claim_counter
        cid = f"clm-{claim_counter}"
        claim_counter += 1
        return cid

    for idx, clause in enumerate(source_index.clauses):
        # Skip punctuation-only or empty-alpha fragments safely.
        if not any(ch.isalnum() for ch in clause.exact_quote):
            continue

        clause_amounts = extract_amounts(clause.exact_quote, offset_base=clause.start_char)
        clause_dates = extract_dates(
            clause.exact_quote,
            reference_date=reference_date,
            offset_base=clause.start_char,
        )
        intent = analyze_clause_intent(
            clause.exact_quote,
            prior_antecedent_count=len(prior_content_nouns),
            has_prior_clause=idx > 0,
        )

        # Remember content nouns from this clause for subsequent pronoun resolution.
        aao = extract_actor_action_object(
            doc,
            start_char=clause.start_char,
            end_char=clause.end_char,
            clause_text=clause.exact_quote,
        )
        for noun in aao.content_nouns:
            if noun not in prior_content_nouns:
                prior_content_nouns.append(noun)

        all_amounts.extend(clause_amounts)
        all_dates.extend(clause_dates)

        span_id = f"sp-{idx}"
        span = source_index.make_evidence_span(
            span_id=span_id,
            start_char=clause.start_char,
            end_char=clause.end_char,
            clause_id=clause.clause_id,
        )
        evidence_spans.append(span)

        # Check multi-requirement / clean syntactic decompositions first.
        subclaims = _build_subclaim_candidates(
            clause_text=clause.exact_quote,
            span=span,
            source_id=preprocessed.source_id,
            revision_id=preprocessed.revision_id,
            clause_amounts=clause_amounts,
            clause_dates=clause_dates,
            intent=intent,
            next_claim_id=_next_claim_id,
        )
        if subclaims is not None:
            for sc in subclaims:
                if sc.claim.quantity is not None:
                    last_quantity_unit = sc.claim.quantity.unit or last_quantity_unit
                    last_quantity_currency = sc.claim.quantity.currency or last_quantity_currency
            candidates.extend(subclaims)
            continue

        primary_amount = clause_amounts[0].quantity if clause_amounts else None
        # T5: bare correction number ("Actually, make that seven.") inherits prior unit/currency.
        if (
            primary_amount is None
            and _CORRECTION_CUE_RE.search(clause.exact_quote)
            and (last_quantity_unit or last_quantity_currency)
        ):
            parsed_num = _parse_bare_number(clause.exact_quote)
            if parsed_num is not None:
                raw_num, dec_val = parsed_num
                primary_amount = QuantityValue(
                    raw_text=raw_num,
                    operator=QuantityOperator.EXACT,
                    value=dec_val,
                    unit=last_quantity_unit,
                    currency=last_quantity_currency,
                )

        if primary_amount is not None:
            last_quantity_unit = primary_amount.unit or last_quantity_unit
            last_quantity_currency = primary_amount.currency or last_quantity_currency

        primary_date = clause_dates[0] if clause_dates else None
        obj_value = aao.object
        # Preserve budget object cleanly when currency symbol parsed as obj (e.g. "₹").
        if obj_value in {"₹", "$", "€", "£"} and primary_amount is not None:
            neg_note = " (negotiable)" if NEGOTIABLE_RE.search(clause.exact_quote) else ""
            prefix = "budget " if BUDGET_RE.search(clause.exact_quote) else ""
            obj_value = f"{prefix}{primary_amount.raw_text}{neg_note}".strip()
        elif primary_amount is not None and BUDGET_RE.search(clause.exact_quote):
            neg_note = " (negotiable)" if NEGOTIABLE_RE.search(clause.exact_quote) else ""
            obj_value = f"budget {primary_amount.raw_text}{neg_note}".strip()

        claim_id = _next_claim_id()
        owner = aao.owner
        if PREWORK_REQUEST_RE.search(clause.exact_quote):
            owner = OwnerType.BUILDER_PREWORK

        claim = RequirementClaim(
            claim_id=claim_id,
            source_id=preprocessed.source_id,
            revision_id=preprocessed.revision_id,
            actor=aao.actor,
            action=aao.action,
            object=obj_value,
            quantity=primary_amount,
            raw_date_text=primary_date.raw_text if primary_date else None,
            normalized_date=primary_date.normalized_date if primary_date else None,
            phase=intent.phase,
            modality=intent.modality,
            polarity=intent.polarity,
            conditions=intent.conditions,
            owner=owner,
            open_details=_open_details_for_text(clause.exact_quote),
            normalized_key=f"{owner.value}:{aao.action}:{(obj_value or '').lower()}".strip(":"),
            evidence_span_ids=(span_id,),
        )

        confidence = _score_extraction_confidence(aao, intent, clause_amounts, clause_dates)
        suggested_status, reason_codes = _suggest_status(aao, intent, clause_dates)

        candidates.append(
            CandidateExtraction(
                claim=claim,
                evidence_span=span,
                extraction_confidence=confidence,
                suggested_status=suggested_status,
                has_ambiguous_reference=intent.has_ambiguous_reference,
                is_vague_timing=any(d.is_vague for d in clause_dates),
                ownership_reason=aao.ownership_reason,
                reason_codes=reason_codes,
            )
        )

    return ExtractionResult(
        source_id=preprocessed.source_id,
        revision_id=preprocessed.revision_id,
        candidates=tuple(candidates),
        evidence_spans=tuple(evidence_spans),
        amounts=tuple(all_amounts),
        dates=tuple(all_dates),
        parse_count=preprocessed.parse_count,
    )
