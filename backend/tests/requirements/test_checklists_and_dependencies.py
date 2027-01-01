"""Tests for YAML checklist validation, exclusion-aware gaps, and explicit dependencies."""

from pathlib import Path

import pytest

from app.requirements.dependency_analysis import build_dependency_map
from app.requirements.missing_decisions import (
    ChecklistValidationError,
    detect_missing_decisions,
    load_all_checklists,
    load_checklist,
)
from app.schemas import DecisionState, OwnerType, Phase, Polarity, RequirementClaim


def test_all_builtin_checklists_load_and_validate() -> None:
    checklists = load_all_checklists()
    assert {"generic", "business_website", "portfolio", "ecommerce"}.issubset(checklists.keys())


def test_invalid_yaml_duplicate_keys_bad_refs_and_cycles_fail_safely(tmp_path: Path) -> None:
    dup_file = tmp_path / "dup.yaml"
    dup_file.write_text(
        """
checklist_id: dup
version: "1.0"
project_type: dup
description: duplicate keys test
items:
  - field_key: a
    question: Q1?
    reason: R1
    match_keywords: [a]
  - field_key: a
    question: Q2?
    reason: R2
    match_keywords: [b]
""",
        encoding="utf-8",
    )
    with pytest.raises(ChecklistValidationError, match="duplicate field_keys"):
        load_checklist(dup_file)

    bad_ref = tmp_path / "badref.yaml"
    bad_ref.write_text(
        """
checklist_id: badref
version: "1.0"
project_type: badref
description: missing ref test
items:
  - field_key: a
    question: Q1?
    reason: R1
    match_keywords: [a]
    depends_on: [nonexistent]
""",
        encoding="utf-8",
    )
    with pytest.raises(ChecklistValidationError, match="unknown depends_on"):
        load_checklist(bad_ref)

    cycle_file = tmp_path / "cycle.yaml"
    cycle_file.write_text(
        """
checklist_id: cycle
version: "1.0"
project_type: cycle
description: cycle test
items:
  - field_key: a
    question: Q1?
    reason: R1
    match_keywords: [a]
    depends_on: [b]
  - field_key: b
    question: Q2?
    reason: R2
    match_keywords: [b]
    depends_on: [a]
""",
        encoding="utf-8",
    )
    with pytest.raises(ChecklistValidationError, match="dependency cycle"):
        load_checklist(cycle_file)


def test_excluded_payments_suppresses_ecommerce_payment_question() -> None:
    checklists = load_all_checklists()
    c1 = RequirementClaim(
        claim_id="clm-1",
        source_id="src-1",
        revision_id="rev-1",
        action="build",
        object="online store",
        phase=Phase.CURRENT,
        owner=OwnerType.BUILDER,
        evidence_span_ids=("sp-1",),
    )
    c2 = RequirementClaim(
        claim_id="clm-2",
        source_id="src-1",
        revision_id="rev-1",
        action="exclude",
        object="payments",
        phase=Phase.EXCLUDED,
        polarity=Polarity.NEGATIVE,
        owner=OwnerType.BUILDER,
        evidence_span_ids=("sp-2",),
    )
    selected, decisions = detect_missing_decisions(
        "Build an online store. No payments.",
        (c1, c2),
        checklists,
        evidence_text_by_span={"sp-1": "Build an online store.", "sp-2": "No payments."},
    )
    assert selected.checklist_id == "ecommerce"
    field_keys = {d.field_key for d in decisions}
    assert "payment_gateway" not in field_keys
    assert all(d.state == DecisionState.MISSING for d in decisions)


def test_excluded_shop_falls_back_to_generic_checklist_and_never_creates_claims() -> None:
    checklists = load_all_checklists()
    pages_claim = RequirementClaim(
        claim_id="clm-1",
        source_id="src-1",
        revision_id="rev-1",
        action="build",
        object="pages",
        phase=Phase.CURRENT,
        owner=OwnerType.BUILDER,
        evidence_span_ids=("sp-1",),
    )
    shop_excl = RequirementClaim(
        claim_id="clm-2",
        source_id="src-1",
        revision_id="rev-1",
        action="exclude",
        object="shop",
        phase=Phase.EXCLUDED,
        polarity=Polarity.NEGATIVE,
        owner=OwnerType.BUILDER,
        evidence_span_ids=("sp-2",),
    )
    selected, decisions = detect_missing_decisions(
        "Build up to five pages. We have a shop. Leave it out. Launch ASAP.",
        (pages_claim, shop_excl),
        checklists,
        evidence_text_by_span={"sp-1": "Build up to five pages.", "sp-2": "shop. Leave it out."},
    )
    assert selected.checklist_id == "generic"
    field_keys = {d.field_key for d in decisions}
    # "up to five pages" does not name pages, and "ASAP" does not provide a launch date.
    assert "page_or_screen_list" in field_keys
    assert "target_launch_date" in field_keys
    assert "payment_gateway" not in field_keys


def test_dependency_map_separates_ownership_and_links_explicit_blocker() -> None:
    client_photos = RequirementClaim(
        claim_id="clm-client",
        source_id="src-1",
        revision_id="rev-1",
        actor="we",
        action="send",
        object="photos",
        owner=OwnerType.CLIENT,
        evidence_span_ids=("sp-1",),
    )
    builder_gallery = RequirementClaim(
        claim_id="clm-builder",
        source_id="src-1",
        revision_id="rev-1",
        actor="builder",
        action="build",
        object="gallery",
        owner=OwnerType.BUILDER,
        evidence_span_ids=("sp-2",),
    )
    dep_map = build_dependency_map(
        (client_photos, builder_gallery),
        evidence_text_by_span={
            "sp-1": "We will send photos.",
            "sp-2": "Build the gallery after we send photos.",
        },
    )
    assert dep_map.client_claim_ids == ("clm-client",)
    assert dep_map.builder_claim_ids == ("clm-builder",)
    assert len(dep_map.edges) == 1
    assert dep_map.edges[0].from_claim_id == "clm-client"
    assert dep_map.edges[0].to_claim_id == "clm-builder"
    assert dep_map.edges[0].relation == "client_input_blocker"
