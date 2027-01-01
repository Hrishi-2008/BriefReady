import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { ReviewApiError } from '../../api/reviews.ts';
import type { ReviewRequest, ReviewResponse } from '../../types/api.ts';
import { ReviewWorkspace } from './ReviewWorkspace.tsx';

function mockResponse(payload: ReviewRequest): ReviewResponse {
  const quote = 'Build up to five pages.';
  const start = Array.from(payload.approved_text).indexOf('B');
  const startOffset = Math.max(0, start);
  const actualQuote =
    Array.from(payload.approved_text)
      .slice(startOffset, startOffset + Array.from(quote).length)
      .join('') === quote
      ? quote
      : payload.approved_text;
  const endOffset =
    actualQuote === quote
      ? startOffset + Array.from(quote).length
      : Array.from(payload.approved_text).length;

  return {
    run_id: 'run-ui-1',
    source_id: payload.source_id,
    source_revision_id: payload.revision_id,
    status: 'partial',
    evidence_spans: [
      {
        span_id: 'sp-0',
        source_id: payload.source_id,
        revision_id: payload.revision_id,
        start_char: startOffset,
        end_char: endOffset,
        exact_quote: actualQuote,
      },
    ],
    claims: [],
    assessments: [],
    conflicts: [],
    decisions: [],
    brief: {
      project_overview: 'Website build within five pages.',
      confirmed_scope: [
        {
          item_id: 'bi-0',
          text: actualQuote,
          confirmation_status: 'confirmed',
          claim_ids: ['clm-0'],
          decision_ids: [],
          evidence_span_ids: ['sp-0'],
        },
      ],
      assumptions_for_review: [
        {
          item_id: 'bi-inf',
          text: '[Assumption / review] Add analytics later.',
          confirmation_status: 'inferred',
          claim_ids: ['clm-inf'],
          decision_ids: [],
          evidence_span_ids: ['sp-0'],
        },
      ],
      client_responsibilities: [],
      exclusions: [],
      open_decisions: [
        {
          item_id: 'bi-miss',
          text: '[Missing] page list: To be confirmed.',
          confirmation_status: 'missing',
          claim_ids: [],
          decision_ids: ['dec-0'],
          evidence_span_ids: [],
        },
        {
          item_id: 'bi-unc',
          text: '[Unclear] Launch ASAP.',
          confirmation_status: 'unclear',
          claim_ids: ['clm-u'],
          decision_ids: [],
          evidence_span_ids: ['sp-0'],
        },
      ],
    },
    deliverables: [
      {
        deliverable_id: 'del-0',
        claim_id: 'clm-0',
        label: 'Build pages',
        constraints: ['up to five pages'],
        evidence_span_ids: ['sp-0'],
        editor_type: 'system',
        confirmation_status: 'client_confirmed',
      },
    ],
    questions: [
      {
        question_id: 'q-0',
        text: 'Which pages should be included?',
        decision_ids: ['dec-0'],
        conflict_ids: [],
        claim_ids: [],
        priority_score: 0.87,
        scope_impact: 0.95,
        cost_impact: 0.85,
        timing_impact: 0.8,
        uncertainty_impact: 0.85,
        is_blocking_conflict: false,
        surface_immediately: true,
      },
    ],
    warnings: [
      {
        code: 'privacy_scan_unavailable',
        message: 'Full PII scanner not installed.',
        affected_claim_ids: [],
      },
    ],
    processing_metrics: {
      total_ms: 8.1,
      extracted_claims: 1,
      verified_claims: 1,
      downgraded_claims: 2,
      rejected_claims: 0,
      questions_generated: 1,
      nli_invocations: 0,
      llm_invocations: 0,
    },
  };
}

describe('ReviewWorkspace', () => {
  it('submits, highlights Unicode-safe quote, edits with provenance, undoes, and resets', async () => {
    const fakeSubmit = vi.fn(async (payload: ReviewRequest) => mockResponse(payload));
    render(<ReviewWorkspace submitFn={fakeSubmit} />);

    const textarea = screen.getByLabelText(/Paste chat or email request/i);
    fireEvent.change(textarea, {
      target: { value: '🚀 Build up to five pages.' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Analyze request' }));

    await waitFor(() => {
      expect(screen.getAllByText('Confirmed').length).toBeGreaterThanOrEqual(1);
    });

    // Distinct status badges rendered.
    expect(screen.getByText('Inferred · Review')).toBeInTheDocument();
    expect(screen.getAllByText('Missing').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('Unclear').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('privacy_scan_unavailable')).toBeInTheDocument();

    // Unicode code-point highlighting aligns accurately after emoji.
    fireEvent.click(screen.getAllByRole('button', { name: 'Highlight quote' })[0]);
    const mark = document.querySelector('mark.source-highlight');
    expect(mark?.textContent).toBe('Build up to five pages.');

    // Editing marks freelancer_edit / not_client_confirmed without overwriting quote.
    const deliverableInput = screen.getByLabelText('Deliverable del-0');
    fireEvent.change(deliverableInput, { target: { value: 'Build custom marketing pages' } });
    expect(screen.getByText('Edited by you – not client-confirmed')).toBeInTheDocument();

    // Undo reverts edit cleanly.
    fireEvent.click(screen.getByRole('button', { name: 'Undo' }));
    expect(screen.getByLabelText('Deliverable del-0')).toHaveValue('Build pages');

    // Questions are also editable with Undo and carry the exact edited label.
    const questionInput = screen.getByLabelText('Question q-0');
    fireEvent.change(questionInput, { target: { value: 'Which exact pages do you want first?' } });
    expect(screen.getByText('Edited by you – not client-confirmed')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Undo' }));
    expect(screen.getByLabelText('Question q-0')).toHaveValue('Which pages should be included?');

    // Empty optional sections (Constraints, Client responsibilities, Exclusions, Before work starts) are hidden.
    expect(screen.queryByRole('heading', { name: /Constraints/i })).not.toBeInTheDocument();
    expect(
      screen.queryByRole('heading', { name: /Client responsibilities/i }),
    ).not.toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: /Exclusions/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: /Before work starts/i })).not.toBeInTheDocument();

    // Reset clears workspace.
    fireEvent.click(screen.getByRole('button', { name: 'Reset' }));
    expect(screen.getByLabelText(/Paste chat or email request/i)).toHaveValue('');
    expect(screen.getByText(/No brief generated yet/i)).toBeInTheDocument();
  });

  it('shows manual copy fallback when Clipboard API is unavailable', async () => {
    const fakeSubmit = vi.fn(async (payload: ReviewRequest) => mockResponse(payload));
    render(<ReviewWorkspace submitFn={fakeSubmit} />);

    fireEvent.change(screen.getByLabelText(/Paste chat or email request/i), {
      target: { value: 'Build up to five pages.' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Analyze request' }));

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Copy full draft' })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: 'Copy full draft' }));
    await waitFor(() => {
      expect(screen.getByRole('region', { name: 'Manual copy fallback' })).toBeInTheDocument();
    });
  });

  it('renders API error alert safely with correlation ID and escapes HTML input', async () => {
    const fakeSubmit = vi.fn(async () => {
      throw new ReviewApiError({
        message: 'Suspected secret detected.',
        status: 400,
        errorCode: 'privacy_blocked',
        correlationId: 'req-err-42',
      });
    });

    render(<ReviewWorkspace submitFn={fakeSubmit} />);
    fireEvent.change(screen.getByLabelText(/Paste chat or email request/i), {
      target: { value: '<img src=x onerror=alert(1)>' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Analyze request' }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Redaction required');
    });
    expect(screen.getByRole('alert')).toHaveTextContent('req-err-42');
    expect(document.querySelector('img[src="x"]')).toBeNull();
  });

  it('ignores late response after source revision changes', async () => {
    const resolvers: Array<() => void> = [];
    const fakeSubmit = vi.fn(
      (payload: ReviewRequest) =>
        new Promise<ReviewResponse>((resolve) => {
          resolvers.push(() => resolve(mockResponse(payload)));
        }),
    );

    render(<ReviewWorkspace submitFn={fakeSubmit} />);
    const textarea = screen.getByLabelText(/Paste chat or email request/i);
    fireEvent.change(textarea, { target: { value: 'Old text' } });
    fireEvent.click(screen.getByRole('button', { name: 'Analyze request' }));

    // Edit source while request is in flight -> bumps revision ID.
    fireEvent.change(textarea, { target: { value: 'Newer text' } });
    resolvers[0]?.();

    await waitFor(() => {
      expect(screen.getByText(/Ignored 1 stale response/i)).toBeInTheDocument();
    });
    expect(screen.queryByText('Build up to five pages.')).not.toBeInTheDocument();
  });
});
