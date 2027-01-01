import type {
  BriefSectionKey,
  EditableBriefItem,
  EditableDeliverable,
  EditableQuestion,
  WorkingCopy,
} from '../state/reviewReducer.ts';

const EDITED_LABEL = 'Edited by you – not client-confirmed';

export async function copyTextSafely(text: string): Promise<'copied' | 'fallback'> {
  if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
    try {
      await navigator.clipboard.writeText(text);
      return 'copied';
    } catch {
      return 'fallback';
    }
  }
  return 'fallback';
}

function formatEditableItem(item: EditableBriefItem): string {
  const tag =
    item.origin === 'freelancer_edit'
      ? `[${EDITED_LABEL}]`
      : `[${item.originalStatus.toUpperCase()}]`;
  const noteLine = item.builderNote ? `\n  Builder note: ${item.builderNote}` : '';
  const quoteLine =
    item.originalQuotes.length > 0 ? `\n  Quote: "${item.originalQuotes.join(' ')}"` : '';
  return `- ${tag} ${item.text}${noteLine}${quoteLine}`;
}

export function formatBriefSection(title: string, items: EditableBriefItem[]): string {
  if (items.length === 0) {
    return `## ${title}\n- None`;
  }
  return `## ${title}\n${items.map(formatEditableItem).join('\n')}`;
}

export function formatDeliverablesText(deliverables: EditableDeliverable[]): string {
  if (deliverables.length === 0) {
    return '## Deliverables Checklist\n- Nothing specific confirmed yet';
  }
  const lines = deliverables.map((item) => {
    const tag = item.origin === 'freelancer_edit' ? ` [${EDITED_LABEL}]` : '';
    const constraints = item.constraints.length > 0 ? ` (${item.constraints.join('; ')})` : '';
    return `- [ ] ${item.label}${constraints}${tag}`;
  });
  return `## Deliverables Checklist\n${lines.join('\n')}`;
}

export function formatQuestionsText(questions: EditableQuestion[]): string {
  if (questions.length === 0) {
    return '## Questions for Client\n- No open questions required.';
  }
  const lines = questions.map((q, index) => {
    const prefix = q.isBlockingConflict ? '[Blocking conflict] ' : '';
    const tag = q.origin === 'freelancer_edit' ? ` [${EDITED_LABEL}]` : '';
    return `${String(index + 1)}. ${prefix}${q.text}${tag}`;
  });
  return `## Questions for Client\n${lines.join('\n')}`;
}

export function formatFullBriefExport(workingCopy: WorkingCopy): string {
  const overviewTag = workingCopy.overviewOrigin === 'freelancer_edit' ? ` (${EDITED_LABEL})` : '';
  const sectionBlock = (key: BriefSectionKey, title: string): string | null => {
    const items = workingCopy.sections[key];
    return items.length > 0 ? formatBriefSection(title, items) : null;
  };

  const parts: Array<string | null> = [
    '# Project Brief Draft',
    `## Project Overview${overviewTag}\n${workingCopy.overview || 'No confirmed overview yet.'}`,
    sectionBlock('confirmed_scope', 'Confirmed Scope'),
    sectionBlock('constraints', 'Constraints'),
    formatDeliverablesText(workingCopy.deliverables),
    sectionBlock('client_responsibilities', 'Client Responsibilities'),
    sectionBlock('exclusions', 'Exclusions'),
    sectionBlock('unclear', 'Unclear'),
    sectionBlock('missing', 'Missing'),
    formatQuestionsText(workingCopy.questions),
    sectionBlock('before_work_starts', 'Before Work Starts'),
    sectionBlock('assumptions_for_review', 'Assumptions for Review'),
  ];

  return parts.filter((part): part is string => part !== null).join('\n\n');
}
