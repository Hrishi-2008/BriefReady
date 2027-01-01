import type {
  BriefSectionItem,
  ConfirmationStatus,
  EditorType,
  EvidenceSpan,
  ItemConfirmation,
  ReviewResponse,
} from '../types/api.ts';

export type BriefSectionKey =
  | 'confirmed_scope'
  | 'constraints'
  | 'assumptions_for_review'
  | 'client_responsibilities'
  | 'exclusions'
  | 'unclear'
  | 'missing'
  | 'before_work_starts'
  | 'open_decisions';

export interface EditableBriefItem {
  itemId: string;
  text: string;
  originalText: string;
  originalStatus: ConfirmationStatus;
  origin: EditorType;
  confirmationStatus: ItemConfirmation;
  evidenceSpanIds: string[];
  originalQuotes: string[];
  builderNote?: string | null;
}

export interface EditableDeliverable {
  deliverableId: string;
  claimId: string;
  label: string;
  originalLabel: string;
  constraints: string[];
  evidenceSpanIds: string[];
  originalQuotes: string[];
  origin: EditorType;
  confirmationStatus: ItemConfirmation;
}

export interface EditableQuestion {
  questionId: string;
  text: string;
  originalText: string;
  priorityScore: number;
  isBlockingConflict: boolean;
  surfaceImmediately: boolean;
  origin: EditorType;
  confirmationStatus: ItemConfirmation;
}

export interface WorkingCopy {
  overview: string;
  overviewOriginal: string;
  overviewOrigin: EditorType;
  overviewConfirmation: ItemConfirmation;
  sections: Record<BriefSectionKey, EditableBriefItem[]>;
  deliverables: EditableDeliverable[];
  questions: EditableQuestion[];
}

export interface ReviewState {
  sourceId: string;
  revisionCounter: number;
  activeRevisionId: string;
  draftText: string;
  approvedText: string;
  referenceDate: string;
  phase: 'idle' | 'loading' | 'success' | 'error';
  errorMessage: string | null;
  errorCode: string | null;
  correlationId: string | null;
  response: ReviewResponse | null;
  workingCopy: WorkingCopy | null;
  past: WorkingCopy[];
  future: WorkingCopy[];
  activeHighlightSpanIds: string[];
  showAllQuestions: boolean;
  staleResponseCount: number;
}

export type ReviewAction =
  | { type: 'SET_DRAFT_TEXT'; text: string }
  | { type: 'SET_REFERENCE_DATE'; value: string }
  | { type: 'SUBMIT_START'; revisionId: string; approvedText: string }
  | { type: 'SUBMIT_SUCCESS'; response: ReviewResponse }
  | {
      type: 'SUBMIT_ERROR';
      revisionId: string;
      message: string;
      errorCode: string;
      correlationId: string | null;
    }
  | { type: 'EDIT_OVERVIEW'; value: string }
  | { type: 'EDIT_BRIEF_ITEM'; section: BriefSectionKey; itemId: string; value: string }
  | { type: 'EDIT_DELIVERABLE'; deliverableId: string; value: string }
  | { type: 'EDIT_QUESTION'; questionId: string; value: string }
  | { type: 'UNDO' }
  | { type: 'REDO' }
  | { type: 'SET_HIGHLIGHT_SPANS'; spanIds: string[] }
  | { type: 'TOGGLE_ALL_QUESTIONS' }
  | { type: 'RESET' };

const MAX_HISTORY = 50;

export function createInitialReviewState(): ReviewState {
  return {
    sourceId: 'src-web-1',
    revisionCounter: 1,
    activeRevisionId: 'rev-1',
    draftText: '',
    approvedText: '',
    referenceDate: '',
    phase: 'idle',
    errorMessage: null,
    errorCode: null,
    correlationId: null,
    response: null,
    workingCopy: null,
    past: [],
    future: [],
    activeHighlightSpanIds: [],
    showAllQuestions: false,
    staleResponseCount: 0,
  };
}

function quotesForSpans(spanIds: string[], spanMap: Map<string, EvidenceSpan>): string[] {
  const quotes: string[] = [];
  for (const id of spanIds) {
    const span = spanMap.get(id);
    if (span) {
      quotes.push(span.exact_quote);
    }
  }
  return quotes;
}

function mapBriefItems(
  items: BriefSectionItem[],
  spanMap: Map<string, EvidenceSpan>,
): EditableBriefItem[] {
  return items.map((item) => ({
    itemId: item.item_id,
    text: item.text,
    originalText: item.text,
    originalStatus: item.confirmation_status,
    origin: 'system',
    confirmationStatus:
      item.confirmation_status === 'confirmed' ? 'client_confirmed' : 'not_client_confirmed',
    evidenceSpanIds: [...item.evidence_span_ids],
    originalQuotes: quotesForSpans(item.evidence_span_ids, spanMap),
    builderNote: item.builder_note ?? null,
  }));
}

export function buildWorkingCopyFromResponse(response: ReviewResponse): WorkingCopy {
  const spanMap = new Map(response.evidence_spans.map((span) => [span.span_id, span]));
  const unclearRaw =
    response.brief.unclear && response.brief.unclear.length > 0
      ? response.brief.unclear
      : response.brief.open_decisions.filter((item) => item.confirmation_status === 'unclear');
  const missingRaw =
    response.brief.missing && response.brief.missing.length > 0
      ? response.brief.missing
      : response.brief.open_decisions.filter((item) => item.confirmation_status === 'missing');
  return {
    overview: response.brief.project_overview,
    overviewOriginal: response.brief.project_overview,
    overviewOrigin: 'system',
    overviewConfirmation:
      response.brief.confirmed_scope.length > 0 ? 'client_confirmed' : 'not_client_confirmed',
    sections: {
      confirmed_scope: mapBriefItems(response.brief.confirmed_scope, spanMap),
      constraints: mapBriefItems(response.brief.constraints ?? [], spanMap),
      assumptions_for_review: mapBriefItems(response.brief.assumptions_for_review, spanMap),
      client_responsibilities: mapBriefItems(response.brief.client_responsibilities, spanMap),
      exclusions: mapBriefItems(response.brief.exclusions, spanMap),
      unclear: mapBriefItems(unclearRaw, spanMap),
      missing: mapBriefItems(missingRaw, spanMap),
      before_work_starts: mapBriefItems(response.brief.before_work_starts ?? [], spanMap),
      open_decisions: mapBriefItems(response.brief.open_decisions, spanMap),
    },
    deliverables: response.deliverables.map((item) => ({
      deliverableId: item.deliverable_id,
      claimId: item.claim_id,
      label: item.label,
      originalLabel: item.label,
      constraints: [...item.constraints],
      evidenceSpanIds: [...item.evidence_span_ids],
      originalQuotes: quotesForSpans(item.evidence_span_ids, spanMap),
      origin: 'system',
      confirmationStatus: item.confirmation_status,
    })),
    questions: response.questions.map((q) => ({
      questionId: q.question_id,
      text: q.text,
      originalText: q.text,
      priorityScore: q.priority_score,
      isBlockingConflict: q.is_blocking_conflict,
      surfaceImmediately: q.surface_immediately,
      origin: 'system',
      confirmationStatus: 'not_client_confirmed',
    })),
  };
}

function pushHistory(state: ReviewState, nextCopy: WorkingCopy): ReviewState {
  if (!state.workingCopy) {
    return state;
  }
  const past = [...state.past, state.workingCopy].slice(-MAX_HISTORY);
  return {
    ...state,
    workingCopy: nextCopy,
    past,
    future: [],
  };
}

export function reviewReducer(state: ReviewState, action: ReviewAction): ReviewState {
  switch (action.type) {
    case 'SET_DRAFT_TEXT': {
      if (action.text === state.draftText) {
        return state;
      }
      // Any source text edit bumps revisionId and invalidates stale analysis output.
      const nextCounter = state.revisionCounter + 1;
      return {
        ...state,
        revisionCounter: nextCounter,
        activeRevisionId: `rev-${String(nextCounter)}`,
        draftText: action.text,
        approvedText: '',
        phase: 'idle',
        errorMessage: null,
        errorCode: null,
        correlationId: null,
        response: null,
        workingCopy: null,
        past: [],
        future: [],
        activeHighlightSpanIds: [],
        showAllQuestions: false,
      };
    }

    case 'SET_REFERENCE_DATE':
      return { ...state, referenceDate: action.value };

    case 'SUBMIT_START':
      if (action.revisionId !== state.activeRevisionId) {
        return state;
      }
      return {
        ...state,
        approvedText: action.approvedText,
        phase: 'loading',
        errorMessage: null,
        errorCode: null,
        correlationId: null,
        activeHighlightSpanIds: [],
      };

    case 'SUBMIT_SUCCESS': {
      // Reject late/stale responses whose revision does not match the active request text.
      if (action.response.source_revision_id !== state.activeRevisionId) {
        return {
          ...state,
          staleResponseCount: state.staleResponseCount + 1,
        };
      }
      return {
        ...state,
        phase: 'success',
        errorMessage: null,
        errorCode: null,
        correlationId: null,
        response: action.response,
        workingCopy: buildWorkingCopyFromResponse(action.response),
        past: [],
        future: [],
        activeHighlightSpanIds: [],
        showAllQuestions: false,
      };
    }

    case 'SUBMIT_ERROR':
      if (action.revisionId !== state.activeRevisionId) {
        return {
          ...state,
          staleResponseCount: state.staleResponseCount + 1,
        };
      }
      return {
        ...state,
        phase: 'error',
        response: null,
        workingCopy: null,
        past: [],
        future: [],
        activeHighlightSpanIds: [],
        errorMessage: action.message,
        errorCode: action.errorCode,
        correlationId: action.correlationId,
      };

    case 'EDIT_OVERVIEW': {
      if (!state.workingCopy || action.value === state.workingCopy.overview) {
        return state;
      }
      const nextCopy: WorkingCopy = {
        ...state.workingCopy,
        overview: action.value,
        overviewOrigin: 'freelancer_edit',
        overviewConfirmation: 'not_client_confirmed',
      };
      return pushHistory(state, nextCopy);
    }

    case 'EDIT_BRIEF_ITEM': {
      if (!state.workingCopy) {
        return state;
      }
      const currentItems = state.workingCopy.sections[action.section];
      let changed = false;
      const nextItems = currentItems.map((item) => {
        if (item.itemId !== action.itemId || item.text === action.value) {
          return item;
        }
        changed = true;
        // Original client quote and originalStatus stay immutable; edit is NOT client confirmed.
        return {
          ...item,
          text: action.value,
          origin: 'freelancer_edit' as const,
          confirmationStatus: 'not_client_confirmed' as const,
        };
      });
      if (!changed) {
        return state;
      }
      return pushHistory(state, {
        ...state.workingCopy,
        sections: {
          ...state.workingCopy.sections,
          [action.section]: nextItems,
        },
      });
    }

    case 'EDIT_DELIVERABLE': {
      if (!state.workingCopy) {
        return state;
      }
      let changed = false;
      const nextDeliverables = state.workingCopy.deliverables.map((item) => {
        if (item.deliverableId !== action.deliverableId || item.label === action.value) {
          return item;
        }
        changed = true;
        return {
          ...item,
          label: action.value,
          origin: 'freelancer_edit' as const,
          confirmationStatus: 'not_client_confirmed' as const,
        };
      });
      if (!changed) {
        return state;
      }
      return pushHistory(state, {
        ...state.workingCopy,
        deliverables: nextDeliverables,
      });
    }

    case 'EDIT_QUESTION': {
      if (!state.workingCopy) {
        return state;
      }
      let changed = false;
      const nextQuestions = state.workingCopy.questions.map((q) => {
        if (q.questionId !== action.questionId || q.text === action.value) {
          return q;
        }
        changed = true;
        return {
          ...q,
          text: action.value,
          origin: 'freelancer_edit' as const,
          confirmationStatus: 'not_client_confirmed' as const,
        };
      });
      if (!changed) {
        return state;
      }
      return pushHistory(state, {
        ...state.workingCopy,
        questions: nextQuestions,
      });
    }

    case 'UNDO': {
      if (!state.workingCopy || state.past.length === 0) {
        return state;
      }
      const previous = state.past[state.past.length - 1];
      return {
        ...state,
        workingCopy: previous,
        past: state.past.slice(0, -1),
        future: [state.workingCopy, ...state.future].slice(0, MAX_HISTORY),
      };
    }

    case 'REDO': {
      if (!state.workingCopy || state.future.length === 0) {
        return state;
      }
      const next = state.future[0];
      return {
        ...state,
        workingCopy: next,
        past: [...state.past, state.workingCopy].slice(-MAX_HISTORY),
        future: state.future.slice(1),
      };
    }

    case 'SET_HIGHLIGHT_SPANS':
      return { ...state, activeHighlightSpanIds: action.spanIds };

    case 'TOGGLE_ALL_QUESTIONS':
      return { ...state, showAllQuestions: !state.showAllQuestions };

    case 'RESET':
      return {
        ...createInitialReviewState(),
        sourceId: state.sourceId,
        revisionCounter: state.revisionCounter + 1,
        activeRevisionId: `rev-${String(state.revisionCounter + 1)}`,
      };
  }
}
