import { type ReactNode, useEffect, useRef } from 'react';
import { errorText, useTexts } from '@/i18n';

interface Props {
  title: string;
  children?: ReactNode;
  confirm: string;
  cancel?: string;
  busy?: boolean;
  error?: unknown;
  onConfirm: () => void;
  onCancel: () => void;
}

export default function Dialog(props: Props) {
  const t = useTexts();
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    ref.current?.showModal();
  }, []);
  return (
    <dialog
      ref={ref}
      className="dialog"
      aria-labelledby="dialog-title"
      onCancel={(e) => {
        e.preventDefault();
        props.onCancel();
      }}
    >
      <h2 id="dialog-title">{props.title}</h2>
      {props.children && <p>{props.children}</p>}
      {props.error != null && (
        <p className="error" role="alert">
          {errorText(t, props.error)}
        </p>
      )}
      <div className="actions">
        <button type="button" className="button danger" disabled={props.busy} onClick={props.onConfirm}>
          {props.confirm}
        </button>
        <button type="button" className="button quiet" autoFocus onClick={props.onCancel}>
          {props.cancel ?? t.cancel}
        </button>
      </div>
    </dialog>
  );
}
