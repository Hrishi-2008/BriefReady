import type { EvidenceSpan } from '../types/api.ts';

interface SourceHighlighterProps {
  approvedText: string;
  activeRevisionId: string;
  evidenceSpans: EvidenceSpan[];
  highlightSpanIds: string[];
}

interface ValidRange {
  spanId: string;
  start: number;
  end: number;
}

/**
 * Safely renders immutable approved text with Unicode code-point-accurate highlights.
 * Never uses dangerouslySetInnerHTML.
 */
export function SourceHighlighter({
  approvedText,
  activeRevisionId,
  evidenceSpans,
  highlightSpanIds,
}: SourceHighlighterProps) {
  if (!approvedText) {
    return (
      <p className="muted-text">
        Paste a request and select <strong>Analyze request</strong> to preview exact source
        evidence.
      </p>
    );
  }

  const codePoints = Array.from(approvedText);
  const selectedIds = new Set(highlightSpanIds);
  const validRanges: ValidRange[] = [];

  for (const span of evidenceSpans) {
    if (!selectedIds.has(span.span_id)) {
      continue;
    }
    if (span.revision_id !== activeRevisionId) {
      continue;
    }
    if (span.start_char < 0 || span.end_char <= span.start_char) {
      continue;
    }
    if (span.end_char > codePoints.length) {
      continue;
    }
    const slice = codePoints.slice(span.start_char, span.end_char).join('');
    if (slice !== span.exact_quote) {
      continue;
    }
    validRanges.push({ spanId: span.span_id, start: span.start_char, end: span.end_char });
  }

  validRanges.sort((a, b) => a.start - b.start || a.end - b.end);

  const nodes: React.ReactNode[] = [];
  let cursor = 0;

  for (const range of validRanges) {
    if (range.start < cursor) {
      continue;
    }
    if (range.start > cursor) {
      nodes.push(
        <span key={`txt-${String(cursor)}`}>{codePoints.slice(cursor, range.start).join('')}</span>,
      );
    }
    nodes.push(
      <mark key={`hl-${range.spanId}`} className="source-highlight">
        {codePoints.slice(range.start, range.end).join('')}
      </mark>,
    );
    cursor = range.end;
  }

  if (cursor < codePoints.length) {
    nodes.push(<span key={`txt-${String(cursor)}`}>{codePoints.slice(cursor).join('')}</span>);
  }

  return (
    <pre className="approved-preview" aria-label="Immutable approved request text">
      {nodes}
    </pre>
  );
}
