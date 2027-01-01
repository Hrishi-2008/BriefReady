"""Versioned YAML checklist loader, validator, and exclusion-aware gap detector."""

import re
from pathlib import Path

import yaml
from pydantic import ValidationError

from app.nlp.patterns.domain_patterns import (
    BUDGET_RE,
    DURATION_RE,
    VAGUE_OBJECT_RE,
    VAGUE_TIMING_RE,
)
from app.requirements.models import ChecklistDefinition
from app.schemas import (
    DecisionRecord,
    DecisionState,
    OwnerType,
    Phase,
    Polarity,
    RequirementClaim,
)

DEFAULT_CHECKLISTS_DIR = Path(__file__).resolve().parents[1] / "data" / "checklists"


class ChecklistValidationError(ValueError):
    """Raised when a YAML checklist has invalid schema, duplicate keys, bad refs, or cycles."""


def _validate_checklist_graph(checklist: ChecklistDefinition) -> None:
    keys = [item.field_key for item in checklist.items]
    seen: set[str] = set()
    duplicates: set[str] = set()
    for key in keys:
        if key in seen:
            duplicates.add(key)
        seen.add(key)
    if duplicates:
        raise ChecklistValidationError(
            f"Checklist '{checklist.checklist_id}' has duplicate field_keys: {sorted(duplicates)}."
        )

    deps_by_key: dict[str, tuple[str, ...]] = {
        item.field_key: item.depends_on for item in checklist.items
    }
    for key, deps in deps_by_key.items():
        missing_refs = set(deps) - seen
        if missing_refs:
            raise ChecklistValidationError(
                f"Checklist '{checklist.checklist_id}' item '{key}' references unknown "
                f"depends_on keys: {sorted(missing_refs)}."
            )

    # Three-color DFS cycle detection (0=unvisited, 1=visiting, 2=visited).
    state: dict[str, int] = dict.fromkeys(keys, 0)

    def visit(node: str) -> None:
        if state[node] == 1:
            raise ChecklistValidationError(
                f"Checklist '{checklist.checklist_id}' contains a dependency cycle at '{node}'."
            )
        if state[node] == 2:
            return
        state[node] = 1
        for dep in deps_by_key[node]:
            visit(dep)
        state[node] = 2

    for key in keys:
        if state[key] == 0:
            visit(key)


def load_checklist(path: Path) -> ChecklistDefinition:
    """Load and strictly validate a single YAML checklist file."""
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ChecklistValidationError(
            f"Failed to read YAML checklist '{path.name}': {exc}"
        ) from exc

    if not isinstance(raw, dict):
        raise ChecklistValidationError(
            f"Checklist '{path.name}' must be a YAML mapping at the top level."
        )

    # Pydantic strict mode expects tuples; convert YAML lists cleanly after type checking.
    coerced = dict(raw)
    if isinstance(coerced.get("detection_keywords"), list):
        coerced["detection_keywords"] = tuple(coerced["detection_keywords"])
    if isinstance(coerced.get("items"), list):
        items_list = []
        for entry in coerced["items"]:
            if not isinstance(entry, dict):
                raise ChecklistValidationError(
                    f"Checklist '{path.name}' contains a non-mapping item entry."
                )
            item_copy = dict(entry)
            for list_field in ("match_keywords", "suppression_keywords", "depends_on"):
                if isinstance(item_copy.get(list_field), list):
                    item_copy[list_field] = tuple(item_copy[list_field])
            items_list.append(item_copy)
        coerced["items"] = tuple(items_list)

    try:
        checklist = ChecklistDefinition.model_validate(coerced)
    except ValidationError as exc:
        raise ChecklistValidationError(
            f"Checklist '{path.name}' failed schema validation: {exc}"
        ) from exc

    _validate_checklist_graph(checklist)
    return checklist


def load_all_checklists(directory: Path = DEFAULT_CHECKLISTS_DIR) -> dict[str, ChecklistDefinition]:
    """Load and validate all YAML checklists from the configured directory."""
    if not directory.is_dir():
        raise ChecklistValidationError(f"Checklists directory not found: {directory}")

    loaded: dict[str, ChecklistDefinition] = {}
    for path in sorted(directory.glob("*.yaml")):
        checklist = load_checklist(path)
        if checklist.checklist_id in loaded:
            raise ChecklistValidationError(f"Duplicate checklist_id: '{checklist.checklist_id}'.")
        loaded[checklist.checklist_id] = checklist

    if "generic" not in loaded:
        raise ChecklistValidationError("A 'generic' fallback checklist is required.")
    return loaded


def _contains_keyword(text_lower: str, keyword: str) -> bool:
    kw = keyword.strip().lower()
    if not kw:
        return False
    return bool(re.search(rf"\b{re.escape(kw)}\b", text_lower))


def _collect_excluded_terms(
    claims: tuple[RequirementClaim, ...], evidence_text_by_span: dict[str, str]
) -> set[str]:
    """Gather normalized words from explicitly excluded/negated claims.

    When an exclusion uses a pronoun ("Leave it out.") immediately after a
    single-subject context statement ("We have a shop."), also include the
    immediately preceding claim's object so checklist suppression works safely.
    """
    terms: set[str] = set()
    pronoun_objects = {"it", "them", "this", "that", "these", "those"}
    for idx, claim in enumerate(claims):
        if claim.phase == Phase.EXCLUDED or claim.polarity == Polarity.NEGATIVE:
            if claim.object:
                obj_lower = claim.object.lower()
                terms.add(obj_lower)
                terms.update(re.findall(r"[a-z0-9_-]+", obj_lower))
                if obj_lower in pronoun_objects and idx > 0:
                    prev_obj = (claims[idx - 1].object or "").lower()
                    if prev_obj:
                        terms.add(prev_obj)
                        terms.update(re.findall(r"[a-z0-9_-]+", prev_obj))
            for sp_id in claim.evidence_span_ids:
                quote = evidence_text_by_span.get(sp_id, "").lower()
                terms.update(re.findall(r"[a-z0-9_-]+", quote))
    return terms


def select_checklist(
    text: str,
    claims: tuple[RequirementClaim, ...],
    checklists: dict[str, ChecklistDefinition],
    *,
    evidence_text_by_span: dict[str, str] | None = None,
) -> ChecklistDefinition:
    """Select the best matching project checklist, falling back conservatively to 'generic'."""
    evidence_map = evidence_text_by_span or {}
    lower_text = text.lower()
    excluded_terms = _collect_excluded_terms(claims, evidence_map)

    # Track terms mentioned only inside excluded claims (e.g. "We have a shop. Leave it out.").
    active_text_parts = [
        evidence_map.get(sp_id, "").lower()
        for claim in claims
        if claim.phase != Phase.EXCLUDED and claim.polarity == Polarity.POSITIVE
        for sp_id in claim.evidence_span_ids
    ]
    active_text = " ".join(active_text_parts) if active_text_parts else lower_text

    scores: list[tuple[int, str]] = []
    for cid, checklist in checklists.items():
        if cid == "generic":
            continue
        score = 0
        for kw in checklist.detection_keywords:
            if _contains_keyword(active_text, kw) and kw.lower() not in excluded_terms:
                score += 1
        if score > 0:
            scores.append((score, cid))

    if not scores:
        return checklists["generic"]

    scores.sort(key=lambda item: (-item[0], item[1]))
    # If two project types tie for top score, avoid forcing a classification.
    if len(scores) >= 2 and scores[0][0] == scores[1][0]:
        return checklists["generic"]
    return checklists[scores[0][1]]


def _extract_named_pages(claims: tuple[RequirementClaim, ...]) -> list[str]:
    """Collect explicit named page claims (e.g. 'Home page', 'About Us', 'product page')."""
    named: list[str] = []
    seen: set[str] = set()
    generic_units = {"page", "pages", "screen", "screens", "section", "sections", "items"}
    for claim in claims:
        if claim.phase == Phase.EXCLUDED or claim.polarity == Polarity.NEGATIVE:
            continue
        if claim.owner != OwnerType.BUILDER:
            continue
        if claim.action != "include" or not claim.object:
            continue
        obj = claim.object.strip()
        low = obj.lower()
        if low in generic_units:
            continue
        if (
            "page" in low
            or low
            in {
                "home",
                "about",
                "about us",
                "contact",
                "contact us",
                "services",
                "pricing",
                "faq",
                "work",
                "projects",
                "gallery",
            }
        ) and low not in seen:
            seen.add(low)
            named.append(obj)
    return named


def _page_count_max(claims: tuple[RequirementClaim, ...]) -> int | None:
    """Return the upper bound of any confirmed builder page-count claim, if present."""
    for claim in claims:
        if claim.quantity is None or claim.phase == Phase.EXCLUDED:
            continue
        unit = (claim.quantity.unit or "").lower().rstrip("s")
        if unit != "page":
            continue
        target = (
            claim.quantity.max_value
            if claim.quantity.max_value is not None
            else claim.quantity.value
        )
        if target is not None:
            return int(target)
    return None


def detect_missing_decisions(
    text: str,
    claims: tuple[RequirementClaim, ...],
    checklists: dict[str, ChecklistDefinition],
    *,
    evidence_text_by_span: dict[str, str] | None = None,
) -> tuple[ChecklistDefinition, tuple[DecisionRecord, ...]]:
    """Identify unanswered checklist decisions without ever creating confirmed requirements."""
    evidence_map = evidence_text_by_span or {}
    selected = select_checklist(text, claims, checklists, evidence_text_by_span=evidence_map)

    # T7: Pure greeting / thanks message with zero extracted claims has no project decisions.
    if not claims:
        return selected, ()

    excluded_terms = _collect_excluded_terms(claims, evidence_map)
    has_only_vague_request = all(c.action in {"unspecified", "specify"} for c in claims) and bool(
        VAGUE_OBJECT_RE.search(text)
    )

    # T6: Vague request ("something nice") asks project type without inventing scope.
    if has_only_vague_request:
        return selected, (
            DecisionRecord(
                decision_id="dec-project-type",
                field_key="project_type",
                state=DecisionState.MISSING,
                reason="The request does not say what type of project is needed.",
                source_checklist=selected.checklist_id,
                suggested_question=(
                    "What type of project do you need (for example, website, app, or online store)?"
                ),
            ),
        )

    combined_claim_text = " ".join(
        [
            " ".join(
                part
                for part in (
                    claim.action,
                    claim.object or "",
                    claim.raw_date_text or "",
                    claim.quantity.raw_text if claim.quantity else "",
                )
                if part
            ).lower()
            for claim in claims
        ]
    )
    searchable = f"{text.lower()} {combined_claim_text}"

    # Detect whether any concrete date OR relative duration OR calendar-relative date is present.
    has_stated_date_or_duration = any(
        claim.normalized_date is not None
        or (
            claim.raw_date_text is not None
            and not VAGUE_TIMING_RE.fullmatch(claim.raw_date_text.strip())
            and (
                bool(DURATION_RE.search(claim.raw_date_text))
                or "next " in claim.raw_date_text.lower()
                or "this " in claim.raw_date_text.lower()
                or "tomorrow" in claim.raw_date_text.lower()
            )
        )
        for claim in claims
    )
    has_client_supplies = any(claim.owner == OwnerType.CLIENT for claim in claims)
    has_budget = any(
        claim.quantity is not None and claim.quantity.currency is not None for claim in claims
    ) or bool(BUDGET_RE.search(text))
    named_pages = _extract_named_pages(claims)
    page_max = _page_count_max(claims)

    decisions: list[DecisionRecord] = []
    for idx, item in enumerate(selected.items):
        # 1. Suppress questions for explicitly excluded features/topics.
        suppressed = any(kw.lower() in excluded_terms for kw in item.suppression_keywords)
        if suppressed:
            continue

        # 2. Check whether any claim/source wording addresses this decision field.
        if item.field_key == "target_launch_date":
            addressed = has_stated_date_or_duration
        elif item.field_key == "budget_range":
            addressed = has_budget
        elif item.field_key == "content_ownership":
            addressed = has_client_supplies or any(
                _contains_keyword(searchable, kw) for kw in item.match_keywords
            )
        elif item.field_key == "page_or_screen_list":
            page_names = (
                "home",
                "about",
                "contact",
                "services",
                "pricing",
                "faq",
                "work",
                "projects",
                "gallery",
                "landing",
            )
            addressed = bool(named_pages) or any(
                _contains_keyword(searchable, name) for name in page_names
            )
        elif item.field_key == "core_features":
            has_builder_feature = any(
                c.owner == OwnerType.BUILDER
                and c.phase == Phase.CURRENT
                and c.action in {"enable", "include", "support", "build", "provide"}
                for c in claims
            )
            addressed = has_builder_feature or any(
                _contains_keyword(searchable, kw) for kw in item.match_keywords
            )
        else:
            addressed = any(_contains_keyword(searchable, kw) for kw in item.match_keywords)

        if addressed:
            continue

        decisions.append(
            DecisionRecord(
                decision_id=f"dec-{idx}",
                field_key=item.field_key,
                state=DecisionState.MISSING,
                reason=item.reason,
                source_checklist=selected.checklist_id,
                suggested_question=item.question,
            )
        )

    # 3. If a page count upper bound exceeds the explicitly named pages, flag remaining pages.
    if page_max is not None and named_pages and len(named_pages) < page_max:
        if len(named_pages) == 1:
            listed = named_pages[0]
        else:
            listed = f"{', '.join(named_pages[:-1])} and {named_pages[-1]}"
        decisions.append(
            DecisionRecord(
                decision_id="dec-remaining-pages",
                field_key="remaining_pages",
                state=DecisionState.MISSING,
                reason="Names of any other pages were not specified.",
                source_checklist=selected.checklist_id,
                suggested_question=f"Apart from {listed}, which other pages do you need?",
            )
        )

    # 4. If client promised to provide assets/content without stating when, flag delivery dates.
    #    Skip when a complete launch calendar date AND definition of done are already specified.
    has_concrete_launch_date = any(claim.normalized_date is not None for claim in claims)
    has_dod = any(
        _contains_keyword(searchable, kw)
        for kw in ("acceptance", "definition of done", "handoff", "sign-off", "approval")
    )
    # Only add client_content_dates when there are active builder tasks too.
    if (
        has_client_supplies
        and not (has_concrete_launch_date and has_dod)
        and not re.search(
            r"\b(?:send|provide|share|deliver).{0,25}\b(?:by|on|before|within|in)\b", text, re.I
        )
        and any(c.owner == OwnerType.BUILDER for c in claims)
        and not any(d.field_key == "client_content_dates" for d in decisions)
    ):
        decisions.append(
            DecisionRecord(
                decision_id="dec-content-dates",
                field_key="client_content_dates",
                state=DecisionState.MISSING,
                reason="Delivery dates for client-supplied content and photos were not stated.",
                source_checklist=selected.checklist_id,
                suggested_question=(
                    "When will you provide the remaining content, photos, and assets?"
                ),
            )
        )

    return selected, tuple(decisions)
