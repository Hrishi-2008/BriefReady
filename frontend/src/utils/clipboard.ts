import type {
  BriefSectionKey,
  EditableBriefItem,
  EditableDeliverable,
  WorkingCopy,
} from '../state/reviewReducer.ts';
import type { ClarificationQuestion } from '../types/api.ts';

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
      ? '[Freelancer edit · Not client confirmed]'
      : `[${item.originalStatus.toUpperCase()}]`;
  const quoteLine =
    item.originalQuotes.length > 0 ? `\n  Quote: "${item.originalQuotes.join(' ')}"` : '';
  return `- ${tag} ${item.text}${quoteLine}`;
}

export function formatBriefSection(title: string, items: EditableBriefItem[]): string {
  if (items.length === 0) {
    return `## ${title}\n- None`;
  }
  return `## ${title}\n${items.map(formatEditableItem).join('\n')}`;
}

export function formatDeliverablesText(deliverables: EditableDeliverable[]): string {
  if (deliverables.length === 0) {
    return '## Builder Deliverables Checklist\n- None confirmed yet';
  }
  const lines = deliverables.map((item) => {
    const tag =
      item.origin === 'freelancer_edit' ? ' [Freelancer edit · Not client confirmed]' : '';
    const constraints = item.constraints.length > 0 ? ` (${item.constraints.join('; ')})` : '';
    return `- [ ] ${item.label}${constraints}${tag}`;
  });
  return `## Builder Deliverables Checklist\n${lines.join('\n')}`;
}

export function formatQuestionsText(questions: ClarificationQuestion[]): string {
  if (questions.length === 0) {
    return '## Questions for Client\n- No open questions required.';
  }
  const lines = questions.map((q, index) => {
    const prefix = q.is_blocking_conflict ? '[Blocking conflict] ' : '';
    return `${String(index + 1)}. ${prefix}${q.text}`;
  });
  return `## Questions for Client\n${lines.join('\n')}`;
}

export function formatFullBriefExport(
  workingCopy: WorkingCopy,
  questions: ClarificationQuestion[],
): string {
  const overviewTag =
    workingCopy.overviewOrigin === 'freelancer_edit'
      ? ' (Freelancer edit · Not client confirmed)'
      : '';
  const sectionTitles: Array<[BriefSectionKey, string]> = [
    ['confirmed_scope', 'Confirmed Scope'],
    ['assumptions_for_review', 'Assumptions for Review (Inferred)'],
    ['client_responsibilities', 'Client Responsibilities'],
    ['exclusions', 'Exclusions / Out of Scope'],
    ['open_decisions', 'Open Decisions (Missing / Unclear)'],
  ];

  const sections = sectionTitles.map(([key, title]) =>
    formatBriefSection(title, workingCopy.sections[key]),
  );

  return [
    `# Project Brief Draft`,
    `## Project Overview${overviewTag}\n${workingCopy.overview || 'No confirmed overview yet.'}`,
    ...sections,
    formatDeliverablesText(workingCopy.deliverables),
    formatQuestionsText(questions),
  ].join('\n\n');
}
