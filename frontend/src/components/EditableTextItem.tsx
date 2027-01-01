import type { ConfirmationStatus, EditorType } from '../types/api.ts';
import { QuoteIcon } from './Icons.tsx';
import { StatusBadge } from './StatusBadge.tsx';

interface EditableTextItemProps {
  id: string;
  value: string;
  ariaLabel: string;
  status: ConfirmationStatus;
  origin: EditorType;
  quotes: string[];
  evidenceSpanIds: string[];
  constraints?: string[];
  builderNote?: string | null;
  multiline?: boolean;
  onChange: (nextValue: string) => void;
  onHighlight: (spanIds: string[]) => void;
}

export function EditableTextItem({
  id,
  value,
  ariaLabel,
  status,
  origin,
  quotes,
  evidenceSpanIds,
  constraints = [],
  builderNote = null,
  multiline = false,
  onChange,
  onHighlight,
}: EditableTextItemProps) {
  return (
    <div className={`record-card ${origin === 'freelancer_edit' ? 'record-card--edited' : ''}`}>
      <div className="record-card__header">
        <StatusBadge status={status} origin={origin} />
        {evidenceSpanIds.length > 0 && (
          <button
            type="button"
            className="link-inline"
            onClick={() => onHighlight(evidenceSpanIds)}
          >
            <QuoteIcon />
            <span>Highlight quote</span>
          </button>
        )}
      </div>

      {multiline ? (
        <textarea
          id={id}
          aria-label={ariaLabel}
          className="record-input record-input--area"
          value={value}
          rows={2}
          onChange={(e) => onChange(e.target.value)}
        />
      ) : (
        <input
          id={id}
          type="text"
          aria-label={ariaLabel}
          className="record-input"
          value={value}
          onChange={(e) => onChange(e.target.value)}
        />
      )}

      {constraints.length > 0 && (
        <div className="constraint-row" aria-label="Preserved constraints">
          <span className="mono-label">Constraints</span>
          {constraints.map((constraint, index) => (
            <span key={`${constraint}-${String(index)}`} className="constraint-chip">
              {constraint}
            </span>
          ))}
        </div>
      )}

      {builderNote && (
        <div className="constraint-row" aria-label="Builder note">
          <span className="mono-label">Builder note</span>
          <span className="constraint-chip">{builderNote}</span>
        </div>
      )}

      {quotes.length > 0 && (
        <blockquote className="record-quote" aria-label="Original client quote">
          <span className="record-quote__label">Source</span>
          <span className="record-quote__text">“{quotes.join(' ')}”</span>
        </blockquote>
      )}
    </div>
  );
}
