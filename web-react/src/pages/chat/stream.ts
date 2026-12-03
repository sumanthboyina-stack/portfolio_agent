/**
 * POST + Server-Sent-Events for the chat turn. The shared client (src/api/client.ts) does not stream, so this is the one documented
 * place outside it that calls fetch directly: it uses the same-origin session cookie, sends the X-CSRF-Token header, parses problem+json
 * into the shared ApiError, never retries a POST (a retry could spend the daily budget twice) and stops when the caller aborts.
 */
import { API_BASE, api, readCsrfCookie } from '@/api/client';
import { parseProblem } from '@/api/errors';

export interface SseEvent {
  event: string;
  data: string;
}

/** Incremental SSE parser: tolerates chunk boundaries anywhere, CRLF / LF / CR line ends, comment (keep-alive) lines and multi-line data. */
export class SseParser {
  private buf = '';
  private event = '';
  private data: string[] = [];

  push(chunk: string): SseEvent[] {
    this.buf += chunk;
    const out: SseEvent[] = [];
    // A trailing \r may be the first half of a \r\n split across two chunks: hold it back until the next chunk decides.
    const hold = this.buf.endsWith('\r') ? '\r' : '';
    const lines = (hold ? this.buf.slice(0, -1) : this.buf).split(/\r\n|\n|\r/);
    this.buf = (lines.pop() ?? '') + hold;
    for (const line of lines) {
      if (line === '') {
        if (this.data.length > 0) out.push({ event: this.event || 'message', data: this.data.join('\n') });
        this.event = '';
        this.data = [];
      } else if (line.startsWith(':')) {
        continue;
      } else {
        const i = line.indexOf(':');
        const field = i === -1 ? line : line.slice(0, i);
        let value = i === -1 ? '' : line.slice(i + 1);
        if (value.startsWith(' ')) value = value.slice(1);
        if (field === 'event') this.event = value;
        else if (field === 'data') this.data.push(value);
      }
    }
    return out;
  }
}

export interface PlanSource {
  icon: string;
  label: string;
  detail: string;
  live: boolean;
}
export interface PlanView {
  ticker: string;
  gaps: string[];
  sources: PlanSource[];
  weights: Record<string, number> | null;
  regime: string | null;
}
/** The model's JSON answer. Untrusted: every field may be missing or the wrong type, so the card re-validates each one. */
export type PredictionData = Record<string, unknown>;

export type ChatEvent =
  | { type: 'plan'; plan: PlanView }
  | { type: 'step'; kind: 'info' | 'tool' | 'result' | 'warn'; text: string }
  | { type: 'token'; text: string; reset: boolean }
  | {
      type: 'prediction';
      ticker: string;
      elapsed: number | null;
      model: string | null;
      prediction: PredictionData;
      saved: number;
      changedFrom: string | null;
    }
  | { type: 'done'; messageId: number | null; content: string | null; model: string | null; mode: string }
  | { type: 'error'; message: string };

function rec(v: unknown): Record<string, unknown> | null {
  return typeof v === 'object' && v !== null && !Array.isArray(v) ? (v as Record<string, unknown>) : null;
}
const str = (v: unknown): string | null => (typeof v === 'string' ? v : null);
const numOrNull = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null);

/** Map one SSE frame to a typed event; frames with an unknown name or a malformed payload are dropped (never thrown). */
export function toChatEvent(e: SseEvent): ChatEvent | null {
  let d: Record<string, unknown> | null;
  try {
    d = rec(JSON.parse(e.data));
  } catch {
    return null;
  }
  if (!d) return null;
  switch (e.event) {
    case 'plan': {
      const sources = Array.isArray(d['sources'])
        ? d['sources'].map(rec).filter((s): s is Record<string, unknown> => s !== null)
        : [];
      const w = rec(d['weights']);
      return {
        type: 'plan',
        plan: {
          ticker: str(d['ticker']) ?? '',
          gaps: Array.isArray(d['gaps']) ? d['gaps'].map(String) : [],
          sources: sources.map((s) => ({
            icon: str(s['icon']) ?? 'info',
            label: str(s['label']) ?? '',
            detail: str(s['detail']) ?? '',
            live: s['live'] === true,
          })),
          weights: w
            ? Object.fromEntries(Object.entries(w).filter((kv): kv is [string, number] => typeof kv[1] === 'number'))
            : null,
          regime: str(d['regime']),
        },
      };
    }
    case 'step': {
      const k = str(d['kind']);
      return {
        type: 'step',
        kind: k === 'tool' || k === 'result' || k === 'warn' ? k : 'info',
        text: str(d['text']) ?? '',
      };
    }
    case 'token':
      return { type: 'token', text: str(d['text']) ?? '', reset: d['reset'] === true };
    case 'prediction':
      return {
        type: 'prediction',
        ticker: str(d['ticker']) ?? '',
        elapsed: numOrNull(d['elapsed']),
        model: str(d['model']),
        prediction: rec(d['prediction']) ?? {},
        saved: numOrNull(d['saved']) ?? 0,
        changedFrom: str(d['changed_from']),
      };
    case 'done':
      return {
        type: 'done',
        messageId: numOrNull(d['message_id']),
        content: str(d['content']),
        model: str(d['model']),
        mode: str(d['mode']) ?? 'chat',
      };
    case 'error':
      return {
        type: 'error',
        message: str(d['message']) ?? 'The assistant could not complete this request. Please try again.',
      };
    default:
      return null;
  }
}

/**
 * Send one message and stream the reply. Resolves when the stream ends; rejects with ApiError for a non-2xx answer (409 conversation full /
 * reply in progress, 429 rate limit or daily budget with `retryAfter`, 404, 422) and with AbortError when `signal` aborts. No retry.
 */
export async function postMessageStream(
  sessionId: string,
  content: string,
  opts: { signal: AbortSignal; onEvent: (e: ChatEvent) => void },
): Promise<void> {
  let token = readCsrfCookie();
  if (!token) {
    await api.get('/auth/me'); // sets the CSRF cookie
    token = readCsrfCookie();
  }
  const headers: Record<string, string> = { 'Content-Type': 'application/json', Accept: 'text/event-stream' };
  if (token) headers['X-CSRF-Token'] = token;
  // eslint-disable-next-line no-restricted-syntax -- documented streaming helper: client.ts cannot read a streamed POST response; same-origin cookie + CSRF header, no retry
  const res = await fetch(`${API_BASE}/chat/sessions/${encodeURIComponent(sessionId)}/messages`, {
    method: 'POST',
    headers,
    body: JSON.stringify({ content }),
    signal: opts.signal,
    credentials: 'same-origin',
  });
  if (!res.ok) {
    if (res.status === 401) window.location.assign(`/login?next=${encodeURIComponent(window.location.pathname)}`);
    throw await parseProblem(res);
  }
  if (!res.body) throw new Error('No response body');
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  const parser = new SseParser();
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      for (const frame of parser.push(dec.decode(value, { stream: true }))) {
        const ev = toChatEvent(frame);
        if (ev) opts.onEvent(ev);
      }
    }
    for (const frame of parser.push(dec.decode() + '\n\n')) {
      const ev = toChatEvent(frame);
      if (ev) opts.onEvent(ev);
    }
  } finally {
    reader.releaseLock();
  }
}
