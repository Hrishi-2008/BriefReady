import { useEffect, useReducer, useRef } from 'react';
import { ReviewApiError, submitReview } from '../../api/reviews.ts';
import { CopyControl } from '../../components/CopyControl.tsx';
import { EditableTextItem } from '../../components/EditableTextItem.tsx';
import { ArrowRightIcon, RedoIcon, UndoIcon } from '../../components/Icons.tsx';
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

export const SAMPLE_REQUEST =
  'Build up to five pages. We have a shop. Leave it out. Launch ASAP. We will send the photos.';

const PRESET_SAMPLES: Array<{ label: string; text: string }> = [
  { label: 'Demo request', text: SAMPLE_REQUEST },
  {
    label: 'Conflicting scope',
    text: 'Build up to five pages. Need at least 8 pages. Launch next Friday.',
  },
  {
    label: 'Budget & exception',
    text: 'Build a business website. Budget is under INR 50,000. No login except for staff. Add analytics in phase 2.',
  },
  {
    label: 'Complete brief',
    text: 'Build Home, About, and Contact pages with a contact form. We will provide the photos and copy. Target launch 2027-03-01. Budget under INR 50,000. Definition of done is client sign-off approval.',
  },
];

const PRE_DELIVERABLES_SECTIONS: Array<{
  key: BriefSectionKey;
  title: string;
}> = [
  { key: 'confirmed_scope', title: 'Confirmed scope' },
  { key: 'constraints', title: 'Constraints' },
];

const POST_DELIVERABLES_SECTIONS: Array<{
  key: BriefSectionKey;
  title: string;
}> = [
  { key: 'client_responsibilities', title: 'Client responsibilities' },
  { key: 'exclusions', title: 'Exclusions' },
  { key: 'unclear', title: 'Unclear' },
  { key: 'missing', title: 'Missing' },
];

const POST_QUESTIONS_SECTIONS: Array<{
  key: BriefSectionKey;
  title: string;
}> = [
  { key: 'before_work_starts', title: 'Before work starts' },
  { key: 'assumptions_for_review', title: 'Assumptions for review' },
];

interface ReviewWorkspaceProps {
  initialDraftText?: string;
  onBackToCover?: () => void;
  submitFn?: (
    payload: ReviewRequest,
    options?: { signal?: AbortSignal },
  ) => Promise<ReviewResponse>;
}

export function ReviewWorkspace({
  initialDraftText = '',
  onBackToCover,
  submitFn = submitReview,
}: ReviewWorkspaceProps) {
  const [state, dispatch] = useReducer(reviewReducer, initialDraftText, (draft) => {
    const base = createInitialReviewState();
    return draft ? { ...base, draftText: draft } : base;
  });
  const abortRef = useRef<AbortController | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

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

  function loadAndFocusSample(text: string) {
    handleDraftChange(text);
    textareaRef.current?.focus();
  }

  const allQuestions = state.workingCopy?.questions ?? [];
  const immediateQuestions = allQuestions.filter((q) => q.surfaceImmediately);
  const visibleQuestions = state.showAllQuestions
    ? allQuestions
    : immediateQuestions.length > 0
      ? immediateQuestions
      : allQuestions.slice(0, 3);
  const hiddenCount = Math.max(0, allQuestions.length - visibleQuestions.length);

  const confirmedCount = state.workingCopy?.sections.confirmed_scope.length ?? 0;
  const openCount =
    (state.workingCopy?.sections.unclear.length ?? 0) +
    (state.workingCopy?.sections.missing.length ?? 0);
  const deliverableCount = state.workingCopy?.deliverables.length ?? 0;
  const constraintCount = state.workingCopy?.sections.constraints.length ?? 0;

  return (
    <div className="page-shell">
      <header className="site-header">
        <div className="wrap site-header__inner">
          {onBackToCover ? (
            <button
              type="button"
              className="brand brand--btn"
              onClick={onBackToCover}
              aria-label="BriefReady — back to cover page"
            >
              <img src="/mark.svg" alt="" width="30" height="30" className="brand__mark" />
              <span className="brand__word">BriefReady</span>
            </button>
          ) : (
            <a href="#workspace" className="brand" aria-label="BriefReady home">
              <img src="/mark.svg" alt="" width="30" height="30" className="brand__mark" />
              <span className="brand__word">BriefReady</span>
            </a>
          )}

          <nav className="site-nav" aria-label="Workspace sections">
            {onBackToCover && (
              <button type="button" className="nav-link-btn" onClick={onBackToCover}>
                Cover
              </button>
            )}
            <a href="#workspace">Workspace</a>
            <a href="#deliverables-heading">Deliverables</a>
            <a href="#questions-heading">Questions</a>
          </nav>

          <div className="site-header__actions">
            <span className="rev-pill" aria-live="polite">
              {state.activeRevisionId}
            </span>
            {onBackToCover && (
              <button type="button" className="btn btn--subtle btn--sm" onClick={onBackToCover}>
                Back to cover
              </button>
            )}
          </div>
        </div>
      </header>

      <div id="top" className="wrap workspace-wrap">
        <div className="workspace-intro">
          <div>
            <span className="mono-label">Interactive desk</span>
            <h1 className="workspace-title">BriefReady</h1>
          </div>
          <p className="workspace-subtitle">
            Paste one request, inspect verbatim quotes, edit safely, and copy the brief.
          </p>
        </div>

        <div className="preset-strip" role="region" aria-label="Sample project requests">
          <span className="mono-label">Quick examples</span>
          <div className="preset-strip__items">
            {PRESET_SAMPLES.map((preset) => (
              <button
                key={preset.label}
                type="button"
                className="preset-chip"
                onClick={() => loadAndFocusSample(preset.text)}
              >
                {preset.label}
              </button>
            ))}
          </div>
          {state.staleResponseCount > 0 && (
            <span className="stale-pill" aria-live="polite">
              Ignored {String(state.staleResponseCount)} stale response
              {state.staleResponseCount === 1 ? '' : 's'}
            </span>
          )}
        </div>

        <main id="workspace" className="desk">
          <section className="sheet sheet--input" aria-labelledby="input-heading">
            <div className="sheet__header">
              <div>
                <span className="mono-label">Input desk</span>
                <h2 id="input-heading">Client request</h2>
              </div>
              <span className="mono-meta">{String(state.draftText.length)} / 20,000 chars</span>
            </div>

            <form onSubmit={(e) => void handleSubmit(e)} noValidate>
              <label htmlFor="request-textarea" className="field-label">
                Paste chat or email request (kept immutable after submission)
              </label>
              <textarea
                ref={textareaRef}
                id="request-textarea"
                className="request-textarea"
                value={state.draftText}
                onChange={(e) => handleDraftChange(e.target.value)}
                rows={7}
                placeholder="Example: Build up to five pages. We have a shop. Leave it out. Launch ASAP. We will send the photos."
              />

              <div className="form-row">
                <label htmlFor="reference-date" className="field-label">
                  Message date (optional, resolves relative dates like &ldquo;next Friday&rdquo;)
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
                  className="pill pill--primary"
                  disabled={state.phase === 'loading'}
                >
                  <span>{state.phase === 'loading' ? 'Analyzing...' : 'Analyze request'}</span>
                  {state.phase !== 'loading' && <ArrowRightIcon />}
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
                  {state.errorCode === 'privacy_blocked'
                    ? 'Redaction required'
                    : state.errorCode === 'llm_unavailable' ||
                        state.errorCode === 'llm_invalid_output'
                      ? 'Model extraction failed'
                      : 'Error'}
                  :
                </strong>{' '}
                {state.errorMessage}
                {state.correlationId && (
                  <div className="callout__meta">Correlation ID: {state.correlationId}</div>
                )}
              </div>
            )}

            <div className="sheet__divider" />

            <div className="sheet__header">
              <div>
                <span className="mono-label">Verbatim anchor</span>
                <h3>Approved-text preview</h3>
              </div>
              {state.activeHighlightSpanIds.length > 0 && (
                <button
                  type="button"
                  className="link-inline"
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

          <section className="sheet sheet--results" aria-labelledby="results-heading">
            <div className="sheet__header sheet__header--wrap">
              <div>
                <span className="mono-label">Output sheet</span>
                <h2 id="results-heading">Draft review</h2>
              </div>
              {state.workingCopy && state.response && (
                <div className="toolbar" role="toolbar" aria-label="Brief actions">
                  <button
                    type="button"
                    className="btn btn--subtle btn--sm"
                    disabled={state.past.length === 0}
                    onClick={() => dispatch({ type: 'UNDO' })}
                  >
                    <UndoIcon />
                    <span>Undo</span>
                  </button>
                  <button
                    type="button"
                    className="btn btn--subtle btn--sm"
                    disabled={state.future.length === 0}
                    onClick={() => dispatch({ type: 'REDO' })}
                  >
                    <RedoIcon />
                    <span>Redo</span>
                  </button>
                  <CopyControl
                    label="Copy full draft"
                    variant="primary"
                    getText={() =>
                      state.workingCopy ? formatFullBriefExport(state.workingCopy) : ''
                    }
                  />
                </div>
              )}
            </div>

            {state.response && (
              <div className="metrics-rail" aria-label="Review metrics">
                <div className="metric-cell">
                  <span className="mono-label">Confirmed</span>
                  <strong>{String(confirmedCount)}</strong>
                </div>
                <div className="metric-cell">
                  <span className="mono-label">Constraints</span>
                  <strong>{String(constraintCount)}</strong>
                </div>
                <div className="metric-cell">
                  <span className="mono-label">Open</span>
                  <strong>{String(openCount)}</strong>
                </div>
                <div className="metric-cell">
                  <span className="mono-label">Deliverables</span>
                  <strong>{String(deliverableCount)}</strong>
                </div>
                <div className="metric-cell">
                  <span className="mono-label">Latency</span>
                  <strong>{state.response.processing_metrics.total_ms.toFixed(1)} ms</strong>
                </div>
                <div className="metric-cell">
                  <span className="mono-label">LLM calls</span>
                  <strong>{String(state.response.processing_metrics.llm_invocations)}</strong>
                </div>
              </div>
            )}

            {state.phase === 'idle' && !state.workingCopy && (
              <div className="empty-state">
                <span className="mono-label">Awaiting input</span>
                <p>
                  No brief generated yet. Paste a request on the left—or pick a quick example
                  above—and select <strong>Analyze request</strong> to inspect confirmed facts, open
                  decisions, and client questions.
                </p>
              </div>
            )}

            {state.phase === 'loading' && (
              <div className="empty-state" role="status" aria-live="polite">
                <span className="mono-label">Verifying</span>
                <p>Checking source evidence and assembling your draft brief...</p>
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
                        Edited by you – not client-confirmed
                      </span>
                    )}
                  </div>
                  <textarea
                    aria-label="Project overview"
                    className="record-input record-input--area"
                    rows={2}
                    value={state.workingCopy.overview}
                    onChange={(e) => dispatch({ type: 'EDIT_OVERVIEW', value: e.target.value })}
                  />
                </section>

                {PRE_DELIVERABLES_SECTIONS.map(({ key, title }) => {
                  const items = state.workingCopy!.sections[key];
                  if (items.length === 0) return null;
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
                            builderNote={item.builderNote}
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
                    </section>
                  );
                })}

                <section className="subsection" aria-labelledby="deliverables-heading">
                  <div className="subsection__header">
                    <h3 id="deliverables-heading">
                      Deliverables checklist{' '}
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
                      {state.response.brief.no_request_found
                        ? 'No project request was found in the submitted message.'
                        : 'Nothing specific is confirmed for the deliverables checklist yet.'}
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

                {POST_DELIVERABLES_SECTIONS.map(({ key, title }) => {
                  const items = state.workingCopy!.sections[key];
                  if (items.length === 0) return null;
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
                            builderNote={item.builderNote}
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
                    </section>
                  );
                })}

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
                        {visibleQuestions.map((question) => {
                          const meterPct = Math.min(100, Math.round(question.priorityScore * 100));
                          return (
                            <li
                              key={question.questionId}
                              className={`question-card ${
                                question.isBlockingConflict ? 'question-card--blocking' : ''
                              }`}
                            >
                              <div className="question-card__meta">
                                {question.isBlockingConflict && (
                                  <span className="badge badge--missing">Blocking conflict</span>
                                )}
                                {question.origin === 'freelancer_edit' && (
                                  <span className="badge badge--edited">
                                    Edited by you – not client-confirmed
                                  </span>
                                )}
                                <span className="score-tag">
                                  Priority {question.priorityScore.toFixed(2)}
                                </span>
                              </div>
                              <textarea
                                aria-label={`Question ${question.questionId}`}
                                className="record-input record-input--area"
                                rows={2}
                                value={question.text}
                                onChange={(e) =>
                                  dispatch({
                                    type: 'EDIT_QUESTION',
                                    questionId: question.questionId,
                                    value: e.target.value,
                                  })
                                }
                              />
                              <div className="priority-track" aria-hidden="true">
                                <span
                                  className="priority-track__fill"
                                  style={{ width: `${String(meterPct)}%` }}
                                />
                              </div>
                            </li>
                          );
                        })}
                      </ol>
                      {(hiddenCount > 0 || state.showAllQuestions) && allQuestions.length > 3 && (
                        <button
                          type="button"
                          className="link-inline link-inline--spaced"
                          onClick={() => dispatch({ type: 'TOGGLE_ALL_QUESTIONS' })}
                        >
                          {state.showAllQuestions
                            ? 'Show top questions only'
                            : `More questions (${String(hiddenCount)})`}
                        </button>
                      )}
                    </>
                  )}
                </section>

                {POST_QUESTIONS_SECTIONS.map(({ key, title }) => {
                  const items = state.workingCopy!.sections[key];
                  if (items.length === 0) return null;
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
                            builderNote={item.builderNote}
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
                    </section>
                  );
                })}
              </div>
            )}
          </section>
        </main>

        <footer className="site-footer">
          <div className="site-footer__brand">
            <img src="/mark.svg" alt="" width="20" height="20" />
            <span>BriefReady</span>
          </div>
          <p className="site-footer__note">
            Ephemeral in-memory analysis · Zero external integrations · React + TypeScript &amp;
            FastAPI
          </p>
        </footer>
      </div>
    </div>
  );
}
