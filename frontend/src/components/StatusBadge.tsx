import type { ConfirmationStatus, EditorType } from '../types/api.ts';

interface StatusBadgeProps {
  status: ConfirmationStatus;
  origin?: EditorType;
}

const STATUS_LABELS: Record<ConfirmationStatus, string> = {
  confirmed: 'Confirmed',
  inferred: 'Inferred · Review',
  unclear: 'Unclear',
  missing: 'Missing',
  rejected: 'Rejected',
};

export function StatusBadge({ status, origin = 'system' }: StatusBadgeProps) {
  if (origin === 'freelancer_edit') {
    return (
      <span className="badge badge--edited" title="Manually edited; not confirmed by the client">
        Freelancer edit · Not client confirmed
      </span>
    );
  }
  return <span className={`badge badge--${status}`}>{STATUS_LABELS[status]}</span>;
}
