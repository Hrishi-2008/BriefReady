import { useEffect, useReducer, useRef } from 'react';
import { ReviewApiError, submitReview } from '../../api/reviews.ts';
import { CopyControl } from '../../components/CopyControl.tsx';
import { EditableTextItem } from '../../components/EditableTextItem.tsx';
import { SourceHighlighter } from '../../components/SourceHighlighter.tsx';
import {
  type BriefSectionKey,
  createInitialReviewState,
  reviewReducer,
} from '../../state/reviewReducer.ts';
import type { ReviewRequest, ReviewResponse } from '../../types/api.ts';
import {
  formatBriefSection,
  formatDeliverablesText,
  formatFullBriefExport,
  formatQuestionsText,
} from '../../utils/clipboard.ts';

const SAMPLE_REQUEST =
  'Build up to five pages. We have a shop. Leave it out. Launch ASAP. We will send the photos.';

const SECTION_META: Array<{ key: BriefSectionKey; title: string; emptyText: string }> = [
  {
    key: 'confirmed_scope',
    title: 'Confirmed scope',
    emptyText: 'No scope items were confirmed with explicit evidence.',
  },
  {
    key: 'assumptions_for_review',
    title: 'Assumptions for review (Inferred)',
    emptyText: 'No inferred or future/optional review items.',
  },
  {
    key: 'client_responsibilities',
    title: 'Client responsibilities',
    emptyText: 'No client-supplied assets or actions identified.',
  },
  {
    key: 'exclusions',
    title: 'Exclusions / out of scope',
    emptyText: 'No explicit exclusions stated.',
  },
  {
    key: 'open_decisions',
    title: 'Open decisions (Missing / Unclear)',
    emptyText: 'No open decisions remaining.',
  },
];

interface ReviewWorkspaceProps {
  submitFn?: (
    payload: ReviewRequest,
    options?: { signal?: AbortSignal },
  ) => Promise<ReviewResponse>;
}

export function ReviewWorkspace({ submitFn = submitReview }: ReviewWorkspaceProps) {
  const [state, dispatch] = useReducer(reviewReducer, undefined, createInitialReviewState);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  function cancelInFlight() {
    if (abortRef.current) {
      abortRef.current.abort();
      abortRef.current = null;
    }
  }

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = state.draftText.trim();
    if (!trimmed) {
      dispatch({
        type: 'SUBMIT_ERROR',
        revisionId: state.activeRevisionId,
        message: 'Paste a client project request before analyzing.',
        errorCode: 'empty_request',
        correlationId: null,
      });
      return;
    }

    cancelInFlight();
    const controller = new AbortController();
    abortRef.current = controller;

    const submittedRevisionId = state.activeRevisionId;
    const submittedText = state.draftText;

    dispatch({
      type: 'SUBMIT_START',
      revisionId: submittedRevisionId,
      approvedText: submittedText,
    });

    try {
      const response = await submitFn(
        {
          source_id: state.sourceId,
          revision_id: submittedRevisionId,
          approved_text: submittedText,
          language: 'en',
          reference_date: state.referenceDate || null,
        },
        { signal: controller.signal },
      );
      dispatch({ type: 'SUBMIT_SUCCESS', response });
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') {
        return;
      }
      if (err instanceof ReviewApiError) {
        dispatch({
          type: 'SUBMIT_ERROR',
          revisionId: submittedRevisionId,
          message: err.message,
          errorCode: err.errorCode,
          correlationId: err.correlationId,
        });
      } else {
        dispatch({
          type: 'SUBMIT_ERROR',
          revisionId: submittedRevisionId,
          message: 'An unexpected error occurred while analyzing the request.',
          errorCode: 'unexpected_error',
          correlationId: null,
        });
      }
    } finally {
      if (abortRef.current === controller) {
        abortRef.current = null;
      }
    }
  }

  function handleDraftChange(nextText: string) {
    cancelInFlight();
    dispatch({ type: 'SET_DRAFT_TEXT', text: nextText });
  }

  function handleReset() {
    cancelInFlight();
    dispatch({ type: 'RESET' });
  }

  const allQuestions = state.response?.questions ?? [];
  const immediateQuestions = allQuestions.filter((q) => q.surface_immediately);
  const visibleQuestions = state.showAllQuestions
    ? allQuestions
    : immediateQuestions.length > 0
      ? immediateQuestions
      : allQuestions.slice(0, 3);
  const hiddenCount = Math.max(0, allQuestions.length - visibleQuestions.length);

  return (
    <div className="workspace">
      <header className="topbar">
        <div>
          <h1 className="topbar__title">BriefReady</h1>
          <p className="topbar__subtitle">
            Turn one pasted request into an editable, evidence-linked brief without guessing.
          </p>
        </div>
        <div className="topbar__meta" aria-live="polite">
          <span className="pill">Revision {state.activeRevisionId}</span>
          {state.staleResponseCount > 0 && (
            <span className="pill pill--warn">
              Ignored {String(state.staleResponseCount)} stale response
              {state.staleResponseCount === 1 ? '' : 's'}
            </span>
          )}
        </div>
      </header>

      <main className="layout">
        <section className="panel panel--input" aria-labelledby="input-heading">
          <div className="panel__header">
            <h2 id="input-heading">Client request</h2>
            <button
              type="button"
              className="link-btn"
              onClick={() => handleDraftChange(SAMPLE_REQUEST)}
            >
              Load sample
            </button>
          </div>

          <form onSubmit={(e) => void handleSubmit(e)} noValidate>
            <label htmlFor="request-textarea" className="field-label">
              Paste chat or email request (kept immutable after submission)
            </label>
            <textarea
              id="request-textarea"
              className="request-textarea"
              value={state.draftText}
              onChange={(e) => handleDraftChange(e.target.value)}
              rows={7}
              placeholder="Example: Build up to five pages. We have a shop. Leave it out. Launch ASAP. We will send the photos."
            />

            <div className="form-row">
              <label htmlFor="reference-date" className="field-label">
                Message date (optional, for relative dates)
              </label>
              <input
                id="reference-date"
                type="date"
                className="date-input"
                value={state.referenceDate}
                onChange={(e) => dispatch({ type: 'SET_REFERENCE_DATE', value: e.target.value })}
              />
            </div>

            <div className="action-bar">
              <button
                type="submit"
                className="btn btn--primary"
                disabled={state.phase === 'loading'}
              >
                {state.phase === 'loading' ? 'Analyzing...' : 'Analyze request'}
              </button>
              {state.phase === 'loading' && (
                <button
                  type="button"
                  className="btn btn--subtle"
                  onClick={() => {
                    cancelInFlight();
                    dispatch({
                      type: 'SUBMIT_ERROR',
                      revisionId: state.activeRevisionId,
                      message: 'Analysis canceled.',
                      errorCode: 'canceled',
                      correlationId: null,
                    });
                  }}
                >
                  Cancel
                </button>
              )}
              <button type="button" className="btn btn--subtle" onClick={handleReset}>
                Reset
              </button>
            </div>
          </form>

          {state.phase === 'error' && state.errorMessage && (
            <div className="callout callout--error" role="alert">
              <strong>
                {state.errorCode === 'privacy_blocked' ? 'Redaction required' : 'Error'}:
              </strong>{' '}
              {state.errorMessage}
              {state.correlationId && (
                <div className="callout__meta">Correlation ID: {state.correlationId}</div>
              )}
            </div>
          )}

          <div className="divider" />

          <div className="panel__header">
            <h3>Approved-text preview</h3>
            {state.activeHighlightSpanIds.length > 0 && (
              <button
                type="button"
                className="link-btn"
                onClick={() => dispatch({ type: 'SET_HIGHLIGHT_SPANS', spanIds: [] })}
              >
                Clear highlight
              </button>
            )}
          </div>
          <SourceHighlighter
            approvedText={state.approvedText || state.draftText}
            activeRevisionId={state.activeRevisionId}
            evidenceSpans={state.response?.evidence_spans ?? []}
            highlightSpanIds={state.activeHighlightSpanIds}
          />
        </section>

        <section className="panel panel--results" aria-labelledby="results-heading">
          <div className="panel__header panel__header--wrap">
            <h2 id="results-heading">Draft review</h2>
            {state.workingCopy && state.response && (
              <div className="toolbar" role="toolbar" aria-label="Brief actions">
                <button
                  type="button"
                  className="btn btn--subtle"
                  disabled={state.past.length === 0}
                  onClick={() => dispatch({ type: 'UNDO' })}
                >
                  Undo
                </button>
                <button
                  type="button"
                  className="btn btn--subtle"
                  disabled={state.future.length === 0}
                  onClick={() => dispatch({ type: 'REDO' })}
                >
                  Redo
                </button>
                <CopyControl
                  label="Copy full draft"
                  variant="primary"
                  getText={() =>
                    state.workingCopy ? formatFullBriefExport(state.workingCopy, allQuestions) : ''
                  }
                />
              </div>
            )}
          </div>

          {state.phase === 'idle' && !state.workingCopy && (
            <div className="empty-state">
              <p>
                No brief generated yet. Paste a request on the left and select{' '}
                <strong>Analyze request</strong> to inspect confirmed facts, open decisions, and
                clarification questions.
              </p>
            </div>
          )}

          {state.phase === 'loading' && (
            <div className="empty-state" role="status" aria-live="polite">
              <p>Checking evidence and assembling your draft brief...</p>
            </div>
          )}

          {state.response && state.response.warnings.length > 0 && (
            <div className="callout callout--warn" role="status">
              <strong>Processing notices</strong>
              <ul className="notice-list">
                {state.response.warnings.map((warning, idx) => (
                  <li key={`${warning.code}-${String(idx)}`}>
                    <code>{warning.code}</code>: {warning.message}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {state.workingCopy && state.response && (
            <div className="results-stack">
              <section className="subsection" aria-labelledby="overview-heading">
                <div className="subsection__header">
                  <h3 id="overview-heading">Project overview</h3>
                  {state.workingCopy.overviewOrigin === 'freelancer_edit' && (
                    <span className="badge badge--edited">
                      Freelancer edit · Not client confirmed
                    </span>
                  )}
                </div>
                <textarea
                  aria-label="Project overview"
                  className="record-input record-input--area"
                  rows={3}
                  value={state.workingCopy.overview}
                  onChange={(e) => dispatch({ type: 'EDIT_OVERVIEW', value: e.target.value })}
                />
              </section>

              {SECTION_META.map(({ key, title, emptyText }) => {
                const items = state.workingCopy!.sections[key];
                return (
                  <section key={key} className="subsection" aria-labelledby={`sec-${key}`}>
                    <div className="subsection__header">
                      <h3 id={`sec-${key}`}>
                        {title} <span className="count-badge">{String(items.length)}</span>
                      </h3>
                      <CopyControl
                        label="Copy section"
                        getText={() => formatBriefSection(title, items)}
                      />
                    </div>
                    {items.length === 0 ? (
                      <p className="muted-text">{emptyText}</p>
                    ) : (
                      <div className="card-list">
                        {items.map((item) => (
                          <EditableTextItem
                            key={item.itemId}
                            id={`brief-${item.itemId}`}
                            value={item.text}
                            ariaLabel={`${title} item`}
                            status={item.originalStatus}
                            origin={item.origin}
                            quotes={item.originalQuotes}
                            evidenceSpanIds={item.evidenceSpanIds}
                            multiline
                            onChange={(nextValue) =>
                              dispatch({
                                type: 'EDIT_BRIEF_ITEM',
                                section: key,
                                itemId: item.itemId,
                                value: nextValue,
                              })
                            }
                            onHighlight={(spanIds) =>
                              dispatch({ type: 'SET_HIGHLIGHT_SPANS', spanIds })
                            }
                          />
                        ))}
                      </div>
                    )}
                  </section>
                );
              })}

              <section className="subsection" aria-labelledby="deliverables-heading">
                <div className="subsection__header">
                  <h3 id="deliverables-heading">
                    Builder deliverables checklist{' '}
                    <span className="count-badge">
                      {String(state.workingCopy.deliverables.length)}
                    </span>
                  </h3>
                  <CopyControl
                    label="Copy checklist"
                    getText={() => formatDeliverablesText(state.workingCopy!.deliverables)}
                  />
                </div>
                {state.workingCopy.deliverables.length === 0 ? (
                  <p className="muted-text">
                    No unconditional, builder-owned deliverables confirmed yet.
                  </p>
                ) : (
                  <div className="card-list">
                    {state.workingCopy.deliverables.map((item) => (
                      <EditableTextItem
                        key={item.deliverableId}
                        id={`deliv-${item.deliverableId}`}
                        value={item.label}
                        ariaLabel={`Deliverable ${item.deliverableId}`}
                        status="confirmed"
                        origin={item.origin}
                        quotes={item.originalQuotes}
                        evidenceSpanIds={item.evidenceSpanIds}
                        constraints={item.constraints}
                        onChange={(nextValue) =>
                          dispatch({
                            type: 'EDIT_DELIVERABLE',
                            deliverableId: item.deliverableId,
                            value: nextValue,
                          })
                        }
                        onHighlight={(spanIds) =>
                          dispatch({ type: 'SET_HIGHLIGHT_SPANS', spanIds })
                        }
                      />
                    ))}
                  </div>
                )}
              </section>

              <section className="subsection" aria-labelledby="questions-heading">
                <div className="subsection__header">
                  <h3 id="questions-heading">
                    Questions for client{' '}
                    <span className="count-badge">{String(allQuestions.length)}</span>
                  </h3>
                  <CopyControl
                    label="Copy questions"
                    getText={() => formatQuestionsText(allQuestions)}
                  />
                </div>
                {allQuestions.length === 0 ? (
                  <p className="muted-text">No open clarification questions required.</p>
                ) : (
                  <>
                    <ol className="question-list">
                      {visibleQuestions.map((question) => (
                        <li key={question.question_id} className="question-card">
                          <div className="question-card__meta">
                            {question.is_blocking_conflict && (
                              <span className="badge badge--missing">Blocking conflict</span>
                            )}
                            <span className="score-tag">
                              Priority {question.priority_score.toFixed(2)}
                            </span>
                          </div>
                          <p className="question-card__text">{question.text}</p>
                        </li>
                      ))}
                    </ol>
                    {(hiddenCount > 0 || state.showAllQuestions) && allQuestions.length > 3 && (
                      <button
                        type="button"
                        className="link-btn"
                        onClick={() => dispatch({ type: 'TOGGLE_ALL_QUESTIONS' })}
                      >
                        {state.showAllQuestions
                          ? 'Show top questions only'
                          : `Show ${String(hiddenCount)} more question${hiddenCount === 1 ? '' : 's'}`}
                      </button>
                    )}
                  </>
                )}
              </section>
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
