import type { ReviewResponse } from '../types/api.ts';
import { createInitialReviewState, reviewReducer } from './reviewReducer.ts';

function makeResponse(revisionId: string): ReviewResponse {
  return {
    run_id: 'run-test',
    source_id: 'src-web-1',
    source_revision_id: revisionId,
    status: 'ok',
    evidence_spans: [
      {
        span_id: 'sp-0',
        source_id: 'src-web-1',
        revision_id: revisionId,
        start_char: 0,
        end_char: 23,
        exact_quote: 'Build up to five pages.',
      },
    ],
    claims: [],
    assessments: [],
    conflicts: [],
    decisions: [],
    brief: {
      project_overview: 'Build up to five pages.',
      confirmed_scope: [
        {
          item_id: 'bi-0',
          text: 'Build up to five pages.',
          confirmation_status: 'confirmed',
          claim_ids: ['clm-0'],
          decision_ids: [],
          evidence_span_ids: ['sp-0'],
        },
      ],
      assumptions_for_review: [],
      client_responsibilities: [],
      exclusions: [],
      open_decisions: [],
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
    questions: [],
    warnings: [],
    processing_metrics: {
      total_ms: 4.2,
      extracted_claims: 1,
      verified_claims: 1,
      downgraded_claims: 0,
      rejected_claims: 0,
      questions_generated: 0,
      nli_invocations: 0,
      llm_invocations: 0,
    },
  };
}

describe('reviewReducer', () => {
  it('bumps revision ID on source change and rejects stale responses', () => {
    let state = createInitialReviewState();
    state = reviewReducer(state, { type: 'SET_DRAFT_TEXT', text: 'First request' });
    const firstRev = state.activeRevisionId;

    state = reviewReducer(state, { type: 'SET_DRAFT_TEXT', text: 'Updated request' });
    expect(state.activeRevisionId).not.toBe(firstRev);

    const stale = reviewReducer(state, {
      type: 'SUBMIT_SUCCESS',
      response: makeResponse(firstRev),
    });
    expect(stale.response).toBeNull();
    expect(stale.staleResponseCount).toBe(1);
    expect(stale.workingCopy).toBeNull();
  });

  it('tags manual edits as freelancer_edit / not_client_confirmed without mutating quote', () => {
    let state = createInitialReviewState();
    state = reviewReducer(state, { type: 'SET_DRAFT_TEXT', text: 'Build up to five pages.' });
    const rev = state.activeRevisionId;
    state = reviewReducer(state, { type: 'SUBMIT_SUCCESS', response: makeResponse(rev) });

    state = reviewReducer(state, {
      type: 'EDIT_BRIEF_ITEM',
      section: 'confirmed_scope',
      itemId: 'bi-0',
      value: 'Build exactly four pages.',
    });

    const editedItem = state.workingCopy!.sections.confirmed_scope[0];
    expect(editedItem.text).toBe('Build exactly four pages.');
    expect(editedItem.origin).toBe('freelancer_edit');
    expect(editedItem.confirmationStatus).toBe('not_client_confirmed');
    expect(editedItem.originalQuotes).toEqual(['Build up to five pages.']);
    expect(editedItem.originalStatus).toBe('confirmed');

    state = reviewReducer(state, { type: 'UNDO' });
    expect(state.workingCopy!.sections.confirmed_scope[0].text).toBe('Build up to five pages.');
    expect(state.workingCopy!.sections.confirmed_scope[0].origin).toBe('system');

    state = reviewReducer(state, { type: 'REDO' });
    expect(state.workingCopy!.sections.confirmed_scope[0].text).toBe('Build exactly four pages.');
    expect(state.workingCopy!.sections.confirmed_scope[0].origin).toBe('freelancer_edit');
  });

  it('resets working state and bumps revision ID cleanly', () => {
    let state = createInitialReviewState();
    state = reviewReducer(state, { type: 'SET_DRAFT_TEXT', text: 'Build a site.' });
    const oldRev = state.activeRevisionId;
    state = reviewReducer(state, { type: 'SUBMIT_SUCCESS', response: makeResponse(oldRev) });
    state = reviewReducer(state, { type: 'RESET' });

    expect(state.draftText).toBe('');
    expect(state.response).toBeNull();
    expect(state.workingCopy).toBeNull();
    expect(state.activeRevisionId).not.toBe(oldRev);
  });
});
