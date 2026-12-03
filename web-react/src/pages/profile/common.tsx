import { useState, type ReactNode } from 'react';
import { api } from '@/api/client';
import type { components } from '@/api/schema';

export type ProfileT = components['schemas']['ProfileResponse'];
export type OptionsT = components['schemas']['InvestorOptionsResponse'];
export type NotifT = components['schemas']['NotificationsResponse'];
export type ContactT = components['schemas']['ContactOut'];
export type GoalT = components['schemas']['GoalDetail'];

export const profileKeys = {
  profile: ['profile'] as const,
  options: ['profile', 'investor-options'] as const,
  notifications: ['profile', 'notifications'] as const,
  goals: ['profile', 'goals'] as const,
  users: ['admin', 'users'] as const,
  requests: ['admin', 'access-requests'] as const,
};

export const getProfile = () => api.get<ProfileT>('/profile');
export const getOptions = () => api.get<OptionsT>('/investor/options');

export function Badge({
  tone,
  children,
}: {
  tone: 'success' | 'warning' | 'neutral' | 'primary';
  children: ReactNode;
}) {
  return <span className={`pf-badge ${tone}`}>{children}</span>;
}

/** A collapsible section (the Streamlit "tile"). */
export function Section({
  title,
  badge,
  open = false,
  children,
}: {
  title: string;
  badge?: ReactNode;
  open?: boolean;
  children: ReactNode;
}) {
  return (
    <details className="pf-sec" open={open}>
      <summary>
        {title}
        {badge}
      </summary>
      <div className="pf-sec-body">{children}</div>
    </details>
  );
}

/** Destructive actions ask first: the first click arms the button, the second confirms. */
export function ConfirmButton({
  label,
  confirmLabel = 'Yes',
  question,
  onConfirm,
  disabled,
}: {
  label: string;
  confirmLabel?: string;
  question: string;
  onConfirm: () => void;
  disabled?: boolean;
}) {
  const [armed, setArmed] = useState(false);
  if (!armed) {
    return (
      <button type="button" className="btn small" onClick={() => setArmed(true)}>
        {label}
      </button>
    );
  }
  return (
    <span className="pf-confirm" role="group" aria-label={question}>
      <span>{question}</span>
      <button
        type="button"
        className="btn small danger"
        disabled={disabled}
        onClick={() => {
          setArmed(false);
          onConfirm();
        }}
      >
        {confirmLabel}
      </button>
      <button type="button" className="btn small" onClick={() => setArmed(false)}>
        Cancel
      </button>
    </span>
  );
}

export function titleCase(s: string): string {
  return s.charAt(0).toUpperCase() + s.slice(1).toLowerCase();
}

/** Same as web/components/investor_profile.py::money. */
export function dollars(v: number): string {
  return Number.isInteger(v)
    ? `$${v.toLocaleString('en-US')}`
    : `$${v.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

/** "%b %d, %Y %H:%M %Z" in the profile's timezone; an unparseable value is shown as-is, a missing one as "—". */
export function fmtTs(raw: string | null | undefined, tz: string): string {
  if (!raw) return '—';
  const d = new Date(raw);
  if (Number.isNaN(d.getTime())) return raw;
  try {
    const parts = new Intl.DateTimeFormat('en-US', {
      timeZone: tz,
      month: 'short',
      day: '2-digit',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
      timeZoneName: 'short',
    }).formatToParts(d);
    const g = (t: string) => parts.find((p) => p.type === t)?.value ?? '';
    return `${g('month')} ${g('day')}, ${g('year')} ${g('hour')}:${g('minute')} ${g('timeZoneName')}`;
  } catch {
    return raw;
  }
}
