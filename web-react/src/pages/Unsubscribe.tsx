import { useMutation, useQuery } from '@tanstack/react-query';
import { useSearchParams } from 'react-router-dom';
import { api } from '@/api/client';
import { BrandMark } from '@/components/BrandMark';

/**
 * The landing page of the link at the bottom of every APEX email. No login. It asks for ONE click to confirm instead of acting on load
 * (mail scanners fetch links), and says the same thing for every bad link: it shows nothing about the person.
 */
export function Unsubscribe() {
  const [params] = useSearchParams();
  const token = params.get('token') ?? '';
  const check = useQuery({
    queryKey: ['unsubscribe', 'check', token],
    enabled: token.length > 0,
    retry: false,
    queryFn: () => api.get<{ valid: boolean }>('/public/unsubscribe', { query: { token } }),
  });
  const confirm = useMutation({ mutationFn: () => api.post<{ ok: boolean }>('/public/unsubscribe', { token }) });
  const invalid =
    !token || (check.isSuccess && !check.data.valid) || check.isError || (confirm.isSuccess && !confirm.data.ok);

  return (
    <div className="landing">
      <div className="landing-inner" style={{ maxWidth: 560 }}>
        <header className="landing-bar">
          <BrandMark />
          <span className="name">APEX</span>
        </header>
        <h1 style={{ fontSize: '1.5rem', margin: '0 0 4px' }}>Stop these emails</h1>
        <p className="muted" style={{ marginTop: 0 }}>
          You can turn them back on any time in your APEX profile.
        </p>
        {confirm.isSuccess && confirm.data.ok ? (
          <p className="alert success" role="status">
            Done — you won&apos;t get APEX emails at that address any more. You can opt back in any time from your APEX
            profile (Profile → Notifications).
          </p>
        ) : invalid ? (
          <p className="alert error" role="alert">
            This link isn&apos;t valid, or it has expired.
          </p>
        ) : (
          <div className="card">
            <p style={{ marginTop: 0 }}>
              Stop APEX from sending emails to the address this link was sent to? Your other contacts, and your APEX
              account, are not affected.
            </p>
            <button
              className="btn primary"
              disabled={!check.isSuccess || confirm.isPending}
              onClick={() => confirm.mutate()}
            >
              Yes, stop these emails
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
