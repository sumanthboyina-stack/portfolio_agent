import { useEffect, useRef, useState } from 'react';
import { API_BASE } from '@/api/client';

export const MAX_LINES = 1000;
export type LogStatus = 'connecting' | 'live' | 'ended' | 'error';
export interface LogEnd {
  status: string;
  exit_code: number | null;
}

/**
 * Live job log over EventSource (GET only: the browser sends the same-origin session cookie; no CSRF header is needed for a safe method).
 * Events: `log` (one line of plain text; rendered as a text node, never as HTML) and `end` ({status, exit_code}), after which the stream is
 * closed and NOT reopened. A transport error closes it too (EventSource would otherwise reconnect forever and replay lines).
 */
export function useJobLog(jobId: string, fromStart: boolean) {
  // The caller keys the component by job id, so every job starts from this clean state (nothing is reset inside the effect).
  const [lines, setLines] = useState<string[]>([]);
  const [omitted, setOmitted] = useState(0);
  const [status, setStatus] = useState<LogStatus>('connecting');
  const [end, setEnd] = useState<LogEnd | null>(null);
  const pending = useRef<string[]>([]);

  useEffect(() => {
    const es = new EventSource(
      `${API_BASE}/admin/jobs/${encodeURIComponent(jobId)}/log${fromStart ? '?from_start=true' : ''}`,
      { withCredentials: true },
    );
    let timer: ReturnType<typeof setTimeout> | null = null;
    const flush = () => {
      timer = null;
      const batch = pending.current;
      if (batch.length === 0) return;
      pending.current = [];
      setLines((prev) => {
        const all = prev.concat(batch);
        if (all.length <= MAX_LINES) return all;
        setOmitted((o) => o + all.length - MAX_LINES);
        return all.slice(all.length - MAX_LINES);
      });
    };
    es.addEventListener('open', () => setStatus('live'));
    es.addEventListener('log', (e) => {
      setStatus('live');
      pending.current.push((e as MessageEvent<string>).data);
      timer ??= setTimeout(flush, 50);
    });
    es.addEventListener('end', (e) => {
      flush();
      try {
        const d = JSON.parse((e as MessageEvent<string>).data) as LogEnd;
        setEnd({ status: String(d.status), exit_code: typeof d.exit_code === 'number' ? d.exit_code : null });
      } catch {
        setEnd({ status: 'finished', exit_code: null });
      }
      setStatus('ended');
      es.close(); // stop on `end`
    });
    es.addEventListener('error', () => {
      flush();
      setStatus((s) => (s === 'ended' ? s : 'error'));
      es.close();
    });
    return () => {
      if (timer) clearTimeout(timer);
      es.close();
    };
  }, [jobId, fromStart]);

  return { lines, omitted, status, end };
}
