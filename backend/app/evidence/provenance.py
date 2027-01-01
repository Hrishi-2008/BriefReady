"""Independent source provenance and revision-integrity verification helpers."""

from dataclasses import dataclass

from app.schemas import EvidenceSpan, RequirementClaim, SourceRecord


@dataclass(frozen=True)
class ProvenanceCheckResult:
    """Outcome of verifying a claim's spans against the active immutable SourceRecord."""

    valid: bool
    valid_spans: tuple[EvidenceSpan, ...]
    combined_quote: str
    reason_codes: tuple[str, ...]


def verify_claim_provenance(
    claim: RequirementClaim,
    *,
    source: SourceRecord,
    span_map: dict[str, EvidenceSpan],
) -> ProvenanceCheckResult:
    """Check source ID, revision ID, exact offsets, and verbatim quote substring."""
    reasons: list[str] = []

    if claim.source_id != source.source_id or claim.revision_id != source.revision_id:
        return ProvenanceCheckResult(
            valid=False,
            valid_spans=(),
            combined_quote="",
            reason_codes=("claim_revision_mismatch",),
        )

    if not claim.evidence_span_ids:
        return ProvenanceCheckResult(
            valid=False,
            valid_spans=(),
            combined_quote="",
            reason_codes=("missing_evidence_span",),
        )

    valid_spans: list[EvidenceSpan] = []
    for span_id in claim.evidence_span_ids:
        span = span_map.get(span_id)
        if span is None:
            reasons.append("unknown_evidence_span")
            continue
        if span.source_id != source.source_id or span.revision_id != source.revision_id:
            reasons.append("span_revision_mismatch")
            continue
        if span.end_char > len(source.approved_text):
            reasons.append("span_out_of_bounds")
            continue
        if source.approved_text[span.start_char : span.end_char] != span.exact_quote:
            reasons.append("quote_mismatch")
            continue
        valid_spans.append(span)

    if reasons or not valid_spans:
        return ProvenanceCheckResult(
            valid=False,
            valid_spans=tuple(valid_spans),
            combined_quote=" ".join(span.exact_quote for span in valid_spans),
            reason_codes=tuple(dict.fromkeys(reasons or ["missing_evidence_span"])),
        )

    return ProvenanceCheckResult(
        valid=True,
        valid_spans=tuple(valid_spans),
        combined_quote=" ".join(span.exact_quote for span in valid_spans),
        reason_codes=(),
    )
