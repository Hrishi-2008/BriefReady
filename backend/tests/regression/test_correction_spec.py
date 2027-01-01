"""Correction Specification tests (Section 5 Golden Test + Section 6 T1-T7).

Written strictly before changing application logic to trace defects D1-D8.
No hardcoding to the golden sample's brand, sentences, amounts, or page names is permitted.
"""

from datetime import UTC, datetime

from app.pipeline import run_review_pipeline
from app.schemas import ConfirmationStatus, OwnerType, Phase, Polarity, SourceRecord

# Exact Section 5.1 input with wrapped lines inside paragraphs joined by spaces.
GOLDEN_REQUEST = (
    "Hi,\n"
    "We are looking for someone to build a modern website for our clothing brand. "
    "We want the website to look professional, clean and premium. "
    "It should have around 5\u20137 pages, including a Home page, About Us, Contact Us "
    "and a page to showcase our products.\n"
    "We would also like customers to be able to browse our products and get in touch with us. "
    "We are not sure whether we need a complete online shopping system yet, "
    "so please don't include payment integration for now.\n"
    "The website should work properly on mobile phones, tablets and desktops.\n"
    "We already have a logo and some product photographs. "
    "We will provide the remaining content and product descriptions.\n"
    "We would prefer to have the website completed as soon as possible, ideally within 3 weeks.\n"
    "Our budget is around \u20b940,000, but we can discuss it if necessary.\n"
    "We want basic SEO and good loading speed. "
    "Also, please make sure the website is easy for us to update later.\n"
    "We don't need a blog or any complicated animations.\n"
    "Please let us know what you would need from us before starting "
    "and provide a breakdown of what will be delivered.\n"
    "Thanks!"
)


def _src(text: str, rev: str = "rev-1", source_id: str = "src-spec") -> SourceRecord:
    return SourceRecord(
        source_id=source_id,
        revision_id=rev,
        original_text=text,
        approved_text=text,
        created_at=datetime(2027, 1, 1, 12, 0, tzinfo=UTC),
    )


def _all_output_text(resp) -> str:
    parts = [resp.brief.project_overview]
    for section_name in (
        "confirmed_scope",
        "assumptions_for_review",
        "client_responsibilities",
        "exclusions",
        "open_decisions",
    ):
        for item in getattr(resp.brief, section_name, ()):
            parts.append(item.text)
    for extra in ("constraints", "unclear", "missing", "before_work_starts"):
        for item in getattr(resp.brief, extra, ()):
            parts.append(item.text)
    for d in resp.deliverables:
        parts.append(d.label)
        parts.extend(d.constraints)
    for q in resp.questions:
        parts.append(q.text)
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Defect D1: Deliverables checklist must list every confirmed builder-owned item
# ---------------------------------------------------------------------------
def test_d1_golden_deliverables_checklist_populated_and_accurate() -> None:
    resp = run_review_pipeline(run_id="r-d1", source=_src(GOLDEN_REQUEST))
    assert len(resp.deliverables) >= 8, (
        f"Expected >=8 deliverables, got {len(resp.deliverables)}: "
        f"{[d.label for d in resp.deliverables]}"
    )

    span_map = {s.span_id: s for s in resp.evidence_spans}
    for d in resp.deliverables:
        assert d.claim_id
        assert d.evidence_span_ids
        assert all(sid in span_map for sid in d.evidence_span_ids)

    labels = " | ".join(f"{d.label} {' '.join(d.constraints)}" for d in resp.deliverables).lower()
    for required in (
        "website",
        "5\u20137",
        "home",
        "about",
        "contact",
        "product",
        "mobile",
        "seo",
        "speed",
        "update",
    ):
        assert required in labels, f"Missing '{required}' in deliverables: {labels}"

    # Must NEVER include client supplies, exclusions, pre-work requests, or undecided shop.
    for forbidden in (
        "logo",
        "photograph",
        "blog",
        "payment",
        "complicated animation",
        "online shopping",
        "breakdown",
    ):
        assert forbidden not in labels, (
            f"Forbidden '{forbidden}' leaked into deliverables: {labels}"
        )


# ---------------------------------------------------------------------------
# Defect D2: Explicit requirements must not be marked Unclear
# ---------------------------------------------------------------------------
def test_d2_explicit_requirements_not_marked_unclear() -> None:
    resp = run_review_pipeline(run_id="r-d2", source=_src(GOLDEN_REQUEST))
    assessment_by_claim = {a.claim_id: a for a in resp.assessments}
    span_map = {s.span_id: s for s in resp.evidence_spans}

    def quote_for(claim) -> str:
        return " ".join(span_map[sid].exact_quote for sid in claim.evidence_span_ids).lower()

    for claim in resp.claims:
        q = quote_for(claim)
        a = assessment_by_claim[claim.claim_id]
        if "5\u20137 pages" in q or "home page" in q:
            assert a.confirmation_status == ConfirmationStatus.CONFIRMED, (
                f"Page claim wrongly {a.confirmation_status} ({a.reason_codes}): {q}"
            )
        if "40,000" in q:
            assert a.confirmation_status == ConfirmationStatus.CONFIRMED, (
                f"Budget claim wrongly {a.confirmation_status} ({a.reason_codes}): {q}"
            )
        if "update later" in q:
            assert "vague_timing" not in a.reason_codes, (
                f"Maintenance 'update later' wrongly raised vague_timing: {q}"
            )


# ---------------------------------------------------------------------------
# Defect D3: Stated duration "within 3 weeks" overrides "ASAP" and is not Missing
# ---------------------------------------------------------------------------
def test_d3_stated_duration_not_reported_as_missing() -> None:
    resp = run_review_pipeline(run_id="r-d3", source=_src(GOLDEN_REQUEST))
    all_text = _all_output_text(resp).lower()
    assert "3 weeks" in all_text
    assert not any(
        d.field_key == "target_launch_date" and d.state.value == "missing" for d in resp.decisions
    ), "target_launch_date wrongly reported Missing despite 'within 3 weeks'"
    # Do not invent a calendar date when no reference_date is given.
    for claim in resp.claims:
        if claim.raw_date_text and "3 weeks" in claim.raw_date_text.lower():
            assert claim.normalized_date is None


# ---------------------------------------------------------------------------
# Defect D4: Greetings, thanks, and sign-offs excluded from all output
# ---------------------------------------------------------------------------
def test_d4_greetings_and_signoffs_excluded() -> None:
    resp = run_review_pipeline(run_id="r-d4", source=_src(GOLDEN_REQUEST))
    span_quotes = [s.exact_quote.strip().lower() for s in resp.evidence_spans]
    assert not any(q in {"hi,", "hi", "thanks!", "thanks"} for q in span_quotes), (
        f"Greeting/thanks leaked into spans: {span_quotes}"
    )
    claim_texts = [
        " ".join(
            s.exact_quote for s in resp.evidence_spans if s.span_id in c.evidence_span_ids
        ).lower()
        for c in resp.claims
    ]
    assert not any(t.strip() in {"hi,", "hi", "thanks!", "thanks"} for t in claim_texts)


# ---------------------------------------------------------------------------
# Defect D5: Natural questions, no internal tokens/'specify', Section 5 top 3
# ---------------------------------------------------------------------------
def test_d5_questions_clean_and_golden_top_three() -> None:
    resp = run_review_pipeline(run_id="r-d5", source=_src(GOLDEN_REQUEST))
    assert len(resp.questions) >= 3
    for q in resp.questions:
        ql = q.text.lower()
        assert "'specify'" not in ql
        assert "which specific feature or item" not in ql
        assert "insufficient claim meaning" not in ql
        assert len(q.text) <= 220

    top3 = [q.text.lower() for q in resp.questions[:3]]
    # Top 3 in Section 5 order:
    # 1. Online shopping (enquiries only vs cart/ordering without online payment)
    # 2. Other pages beyond Home, About Us, Contact Us, product page
    # 3. How customers should contact (form, email, phone, WhatsApp)
    assert any(k in top3[0] for k in ("online shopping", "cart", "enquir")), (
        f"Q1 unexpected: {top3[0]}"
    )
    assert any(k in top3[1] for k in ("other pages", "additional pages", "which pages")), (
        f"Q2 unexpected: {top3[1]}"
    )
    assert any(k in top3[2] for k in ("contact", "form", "whatsapp", "email")), (
        f"Q3 unexpected: {top3[2]}"
    )


# ---------------------------------------------------------------------------
# Defect D6: Concise structured overview & no internal codes visible
# ---------------------------------------------------------------------------
def test_d6_concise_overview_and_no_internal_codes() -> None:
    resp = run_review_pipeline(run_id="r-d6", source=_src(GOLDEN_REQUEST))
    overview = resp.brief.project_overview
    assert overview.strip()
    assert len(overview) <= 120, f"Overview too long / raw copy: {overview}"
    assert "hi," not in overview.lower()
    assert "website" in overview.lower()
    assert "clothing brand" in overview.lower()

    all_text = _all_output_text(resp).lower()
    for internal in (
        "insufficient claim meaning",
        "ambiguous reference",
        "vague timing",
        "low semantic content",
        "non committed scope",
        "conditional scope review",
        "date reference missing",
        "'specify'",
    ):
        assert internal not in all_text, f"Internal code leaked: '{internal}'"


# ---------------------------------------------------------------------------
# Defect D7: Stated wishes not labelled Inferred; SEO/speed Confirmed; design Unclear
# ---------------------------------------------------------------------------
def test_d7_stated_wishes_not_inferred() -> None:
    resp = run_review_pipeline(run_id="r-d7", source=_src(GOLDEN_REQUEST))
    assessment_by_claim = {a.claim_id: a for a in resp.assessments}
    span_map = {s.span_id: s for s in resp.evidence_spans}

    inferred_quotes = [
        " ".join(span_map[sid].exact_quote for sid in c.evidence_span_ids)
        for c in resp.claims
        if assessment_by_claim[c.claim_id].confirmation_status == ConfirmationStatus.INFERRED
    ]
    assert inferred_quotes == [], f"Directly stated sentences labelled Inferred: {inferred_quotes}"

    # SEO & speed should be Confirmed.
    seo_claims = [
        c
        for c in resp.claims
        if any("seo" in span_map[sid].exact_quote.lower() for sid in c.evidence_span_ids)
    ]
    assert seo_claims
    assert all(
        assessment_by_claim[c.claim_id].confirmation_status == ConfirmationStatus.CONFIRMED
        for c in seo_claims
    )

    # Subjective design words ("professional", "clean", "premium", "modern") should be Unclear.
    unclear_text = " ".join(
        item.text.lower() for item in getattr(resp.brief, "unclear", resp.brief.open_decisions)
    )
    assert any(w in unclear_text for w in ("professional", "clean", "premium", "modern"))


# ---------------------------------------------------------------------------
# Defect D8: Constraints & Before work starts sections; split mixed sentences
# ---------------------------------------------------------------------------
def test_d8_constraints_before_start_and_mixed_sentence_split() -> None:
    resp = run_review_pipeline(run_id="r-d8", source=_src(GOLDEN_REQUEST))
    assert hasattr(resp.brief, "constraints"), "BriefSections missing 'constraints'"
    assert hasattr(resp.brief, "before_work_starts"), "BriefSections missing 'before_work_starts'"

    constraints_text = " ".join(i.text.lower() for i in resp.brief.constraints)
    assert "40,000" in constraints_text
    assert "3 weeks" in constraints_text

    before_start_text = " ".join(i.text.lower() for i in resp.brief.before_work_starts)
    assert "breakdown" in before_start_text or "need from" in before_start_text

    exclusions_text = " ".join(i.text.lower() for i in resp.brief.exclusions)
    assert "payment" in exclusions_text
    assert "blog" in exclusions_text
    assert "complicated animations" in exclusions_text

    unclear_text = " ".join(i.text.lower() for i in resp.brief.unclear)
    assert "online shopping" in unclear_text

    # "no complicated animations" must NOT exclude all animations.
    assert "all animations" not in exclusions_text


# ---------------------------------------------------------------------------
# Section 6: Unseen tests T1-T7 (anti-overfitting)
# ---------------------------------------------------------------------------
def test_t1_portfolio_greeting_name_excluded_and_relative_date_kept() -> None:
    text = (
        "Hello! We need a portfolio site with 3 pages. I will send the text. "
        "No login. Need it by next Friday. Regards, Meera"
    )
    resp = run_review_pipeline(run_id="r-t1", source=_src(text))
    all_text = _all_output_text(resp).lower()
    assert "hello" not in all_text
    assert "regards" not in all_text
    assert "meera" not in all_text

    deliv_text = " ".join(f"{d.label} {' '.join(d.constraints)}" for d in resp.deliverables).lower()
    assert "3" in deliv_text or "portfolio" in deliv_text
    assert "login" not in deliv_text

    client_text = " ".join(i.text.lower() for i in resp.brief.client_responsibilities)
    assert "text" in client_text

    excl_text = " ".join(i.text.lower() for i in resp.brief.exclusions)
    assert "login" in excl_text

    # "next Friday" kept as written with no invented calendar date.
    assert "next friday" in all_text
    assert all(c.normalized_date is None for c in resp.claims)


def test_t2_up_to_five_pages_shop_excluded_asap_unclear_photos_client() -> None:
    text = (
        "Build up to five pages. We have a shop. Leave it out. "
        "Launch ASAP. We will send the photos."
    )
    resp = run_review_pipeline(run_id="r-t2", source=_src(text))
    deliv_text = " ".join(f"{d.label} {' '.join(d.constraints)}" for d in resp.deliverables).lower()
    assert "up to five" in deliv_text
    assert "photo" not in deliv_text
    assert "shop" not in deliv_text

    client_text = " ".join(i.text.lower() for i in resp.brief.client_responsibilities)
    assert "photos" in client_text

    unclear_text = " ".join(
        i.text.lower() for i in getattr(resp.brief, "unclear", resp.brief.open_decisions)
    )
    assert "asap" in unclear_text


def test_t3_genuinely_ambiguous_pronoun_with_two_antecedents() -> None:
    text = "We may add a chat and a booking tool later. Don\u2019t include it now."
    resp = run_review_pipeline(run_id="r-t3", source=_src(text))
    assert resp.deliverables == ()
    q_text = " ".join(q.text.lower() for q in resp.questions)
    assert any(w in q_text for w in ("chat", "booking", "which one"))


def test_t4_staff_login_deliverable_customer_accounts_excluded_budget_under() -> None:
    text = "Only staff need a login. No customer accounts. Budget under \u20b950,000."
    resp = run_review_pipeline(run_id="r-t4", source=_src(text))
    deliv_text = " ".join(d.label.lower() for d in resp.deliverables)
    assert "login" in deliv_text
    assert "customer" not in deliv_text

    excl_text = " ".join(i.text.lower() for i in resp.brief.exclusions)
    assert "customer" in excl_text or "account" in excl_text

    constraints_or_all = _all_output_text(resp).lower()
    assert "under" in constraints_or_all
    assert "50,000" in constraints_or_all


def test_t5_explicit_correction_keeps_both_quotes() -> None:
    text = "Five pages. Actually, make that seven."
    resp = run_review_pipeline(run_id="r-t5", source=_src(text))
    assert any(
        cf.status.value == "resolved_by_correction" and cf.winning_claim_id is not None
        for cf in resp.conflicts
    ), f"Expected resolved_by_correction conflict, got: {resp.conflicts}"
    span_text = " ".join(s.exact_quote.lower() for s in resp.evidence_spans)
    assert "five" in span_text
    assert "seven" in span_text
    deliv_text = " ".join(f"{d.label} {' '.join(d.constraints)}" for d in resp.deliverables).lower()
    assert "five" not in deliv_text


def test_t6_vague_something_nice_no_invented_features_asks_project_type() -> None:
    text = "Can you make us something nice?"
    resp = run_review_pipeline(run_id="r-t6", source=_src(text))
    assert resp.deliverables == ()
    deliv_labels = " ".join(d.label.lower() for d in resp.deliverables)
    for invented in ("home", "about", "contact", "page", "login", "shop"):
        assert invented not in deliv_labels
    q_text = " ".join(q.text.lower() for q in resp.questions)
    assert any(w in q_text for w in ("type", "kind", "what are you looking", "project"))


def test_t7_thanks_only_no_requirements_no_project_request_message() -> None:
    text = "Thanks!"
    resp = run_review_pipeline(run_id="r-t7", source=_src(text))
    assert resp.deliverables == ()
    assert resp.claims == ()
    assert resp.brief.confirmed_scope == ()
    overview_lower = resp.brief.project_overview.lower()
    assert "no project request" in overview_lower
    assert "thanks" not in _all_output_text(resp).lower()


# Suppress unused import lint if any enum used for future assertions.
_ = (OwnerType, Phase, Polarity)
