import { useEffect, useId, type ReactNode } from 'react';
import { ApiError } from '@/api/errors';
import { Alert, ErrorNotice } from '@/components/ui';

/** A modal dialog (Escape closes, focus stays inside the browser's dialog semantics via role/aria-modal). */
export function Modal({
  title,
  onClose,
  children,
  wide,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
  wide?: boolean;
}) {
  const id = useId();
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    document.addEventListener('keydown', k);
    return () => document.removeEventListener('keydown', k);
  }, [onClose]);
  return (
    <div className="overlay">
      <div
        className="dialog pf-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby={id}
        style={wide ? { maxWidth: 820 } : undefined}
      >
        <h2 id={id}>{title}</h2>
        {children}
      </div>
    </div>
  );
}

/** Explicit confirmation for destructive actions (delete account / position, void). */
export function ConfirmDialog({
  title,
  children,
  confirmLabel,
  busy,
  onConfirm,
  onCancel,
}: {
  title: string;
  children: ReactNode;
  confirmLabel: string;
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  return (
    <Modal title={title} onClose={onCancel}>
      <div className="stack">{children}</div>
      <div className="actions">
        <button type="button" className="btn" onClick={onCancel}>
          Cancel
        </button>
        <button type="button" className="btn primary" disabled={busy} onClick={onConfirm}>
          {confirmLabel}
        </button>
      </div>
    </Modal>
  );
}

export function Flash({ message, onDismiss }: { message: string | null; onDismiss?: () => void }) {
  if (!message) return null;
  return (
    <div className="pf-flash">
      <Alert kind="success">{message}</Alert>
      {onDismiss && (
        <button type="button" className="btn small" onClick={onDismiss}>
          Dismiss
        </button>
      )}
    </div>
  );
}

export function Field({
  label,
  children,
  hint,
}: {
  label: string;
  children: (id: string) => ReactNode;
  hint?: string;
}) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children(id)}
      {hint && <span className="muted pf-hint">{hint}</span>}
    </div>
  );
}

export function Chip({ tone, children }: { tone: 'good' | 'bad' | 'warn' | 'neutral'; children: ReactNode }) {
  return <span className={`pf-chip ${tone}`}>{children}</span>;
}

/** ErrorNotice, but a 409 on a CREATE means "already exists" (not "changed since you loaded it"). */
export function WriteError({ error, conflict }: { error: unknown; conflict?: string }) {
  if (error instanceof ApiError && error.status === 409 && conflict) return <Alert>{conflict}</Alert>;
  return <ErrorNotice error={error} />;
}

/** A collapsible section tile (the Streamlit section_tile): a native details element, so it is keyboard- and screen-reader-accessible. */
export function Tile({
  title,
  badge,
  open,
  children,
}: {
  title: string;
  badge?: string;
  open?: boolean;
  children: ReactNode;
}) {
  return (
    <details className="card" open={open}>
      <summary>
        <strong>{title}</strong>
        {badge && <span className="muted"> · {badge}</span>}
      </summary>
      <div className="stack" style={{ marginTop: 12 }}>
        {children}
      </div>
    </details>
  );
}
