import { useState } from 'react';
import { copyTextSafely } from '../utils/clipboard.ts';
import { CheckIcon, CopyIcon } from './Icons.tsx';

interface CopyControlProps {
  label: string;
  getText: () => string;
  variant?: 'primary' | 'subtle';
}

export function CopyControl({ label, getText, variant = 'subtle' }: CopyControlProps) {
  const [feedback, setFeedback] = useState<'idle' | 'copied' | 'fallback'>('idle');
  const [fallbackText, setFallbackText] = useState('');

  async function handleCopy() {
    const text = getText();
    const outcome = await copyTextSafely(text);
    setFeedback(outcome);
    if (outcome === 'fallback') {
      setFallbackText(text);
    } else {
      setFallbackText('');
      window.setTimeout(() => setFeedback('idle'), 2500);
    }
  }

  const buttonLabel = feedback === 'copied' ? 'Copied' : label;

  return (
    <span className="copy-control">
      <button
        type="button"
        className={variant === 'primary' ? 'pill pill--sm' : 'btn btn--subtle btn--sm'}
        onClick={() => {
          void handleCopy();
        }}
      >
        {feedback === 'copied' ? <CheckIcon /> : <CopyIcon />}
        <span>{buttonLabel}</span>
      </button>
      {feedback === 'copied' && (
        <span className="copy-feedback" role="status" aria-live="polite">
          Copied to clipboard
        </span>
      )}
      {feedback === 'fallback' && (
        <div className="copy-fallback" role="region" aria-label="Manual copy fallback">
          <p className="copy-fallback__hint">
            Clipboard access was unavailable. Select and copy the text below:
          </p>
          <textarea
            className="copy-fallback__textarea"
            readOnly
            value={fallbackText}
            rows={4}
            onFocus={(e) => e.currentTarget.select()}
          />
          <button
            type="button"
            className="btn btn--subtle btn--sm"
            onClick={() => {
              setFeedback('idle');
              setFallbackText('');
            }}
          >
            Close
          </button>
        </div>
      )}
    </span>
  );
}
