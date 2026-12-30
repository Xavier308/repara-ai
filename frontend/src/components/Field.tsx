import { type ReactNode, useId } from 'react';
import { useTexts } from '@/i18n';

interface Props {
  label: string;
  hint?: string;
  optional?: boolean;
  children: (ids: { id: string; 'aria-describedby'?: string }) => ReactNode;
}

export default function Field({ label, hint, optional, children }: Props) {
  const t = useTexts();
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>
        {label}
        {optional && <span className="muted"> ({t.optional})</span>}
      </label>
      {children({ id, 'aria-describedby': hint ? `${id}-hint` : undefined })}
      {hint && (
        <p id={`${id}-hint`} className="hint">
          {hint}
        </p>
      )}
    </div>
  );
}
