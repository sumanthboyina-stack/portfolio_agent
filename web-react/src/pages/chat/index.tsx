import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent, type KeyboardEvent } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { api } from '@/api/client';
import { ApiError } from '@/api/errors';
import type { PageOf } from '@/api/usePaged';
import type { components } from '@/api/schema';
import { Icon } from '@/components/Icon';
import { Alert, ErrorNotice, PageHeader, Spinner } from '@/components/ui';
import { Markdown } from '@/lib/markdown';
import { PlanCard, PredictionCard, TickerPanel } from './ChatCards';
import { postMessageStream } from './stream';
import { applyEvent, newTurn, type Step, type TurnState } from './turn';
import './chat.css';

type Session = components['schemas']['SessionOut'];
type Message = components['schemas']['MessageOut'];
type Attention = components['schemas']['AttentionResponse'];

export const MAX_CHARS = 4000;
const SESSION_ID = /^[A-Za-z0-9_-]{1,40}$/;
const PROMPTS: [string, string][] = [
  ['Analyze NVDA', 'bar_chart'],
  ["What's happening in markets?", 'newspaper'],
  ['Latest IPOs this week', 'rocket_launch'],
  ['Compare MSFT vs GOOGL', 'balance'],
  ['Fed rate outlook', 'public'],
  ['How is tech sector performing?', 'trending_up'],
];
const CHIPS: [string, string][] = [
  ['newspaper', 'Market News'],
  ['public', 'Economy & Macro'],
  ['rocket_launch', 'IPOs & Listings'],
  ['trending_up', 'Sectors & Indices'],
  ['search', 'Web Search'],
];

/** Today / Yesterday / Last 7 days / Older, by the session's updated_at date (same buckets as the Streamlit sidebar). */
export function groupSessions(sessions: Session[], now = new Date()): [string, Session[]][] {
  const day = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const today = day(now);
  const DAY = 86_400_000;
  const groups: Record<string, Session[]> = { Today: [], Yesterday: [], 'Last 7 days': [], Older: [] };
  for (const s of sessions) {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s.updated_at ?? '');
    const d = m ? new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])).getTime() : -Infinity;
    const bucket =
      d === today ? 'Today' : d === today - DAY ? 'Yesterday' : d >= today - 7 * DAY ? 'Last 7 days' : 'Older';
    groups[bucket]?.push(s);
  }
  return Object.entries(groups).filter(([, v]) => v.length > 0);
}

/** 409 (conversation full / a reply is in progress) and 429 (rate limit / daily budget) say what happened and when to try again. */
export function describeSendError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 409) return err.detail ?? 'This conversation cannot take another message right now.';
    if (err.status === 429) {
      const wait = err.retryAfter;
      const when = wait === undefined ? 'Try again shortly.' : `Try again in ${humanWait(wait)}.`;
      const what = err.type.endsWith('daily-budget')
        ? (err.detail ?? "Today's assistant budget is used up.")
        : 'Too many messages. Slow down.';
      return `${what} ${when}`;
    }
    return err.detail ?? 'Something went wrong. Please try again.';
  }
  return 'Something went wrong. Please try again.';
}
function humanWait(s: number): string {
  if (s < 90) return `${Math.ceil(s)} seconds`;
  if (s < 5400) return `${Math.ceil(s / 60)} minutes`;
  const h = Math.floor(s / 3600);
  const m = Math.round((s % 3600) / 60);
  return m ? `${h} h ${m} min` : `${h} h`;
}

const STEP_ICON: Record<Step['kind'], [string, string]> = {
  info: ['info', '#3B82F6'],
  tool: ['play_arrow', '#0F172A'],
  result: ['check', '#64748B'],
  warn: ['warning', '#F59E0B'],
};

function StepLog({ steps, label, open }: { steps: Step[]; label: string; open: boolean }) {
  return (
    <details className="chat-status" open={open}>
      <summary>{label}</summary>
      {steps.length > 0 && (
        <div className="chat-steps" aria-live="polite">
          {steps.slice(-6).map((s, i) => {
            const [icon, color] = STEP_ICON[s.kind];
            return (
              <div key={`${steps.length}-${i}`} style={{ color, fontSize: s.kind === 'result' ? '0.78rem' : '0.8rem' }}>
                <Icon name={icon} size={13} /> {s.kind === 'result' ? s.text.slice(0, 220) : s.text}
              </div>
            );
          })}
        </div>
      )}
    </details>
  );
}

function MessageView({ m }: { m: Message }) {
  if (m.role === 'user') {
    return (
      <div className="msg user" data-role="user">
        <div className="user-bubble">
          <Markdown text={m.content} />
        </div>
      </div>
    );
  }
  const meta = m.metadata as Record<string, unknown>;
  if (m.type === 'prediction' && meta && Object.keys(meta).length > 0) {
    const ticker = typeof meta['ticker'] === 'string' ? meta['ticker'] : null;
    return (
      <div className="msg assistant" data-role="assistant">
        <PredictionCard data={meta} elapsed={typeof meta['elapsed'] === 'number' ? meta['elapsed'] : null} />
        {ticker && <TickerPanel ticker={ticker} />}
      </div>
    );
  }
  return (
    <div className="msg assistant" data-role="assistant">
      <Markdown text={m.content} />
    </div>
  );
}

export default function Chat() {
  const qc = useQueryClient();
  const nav = useNavigate();
  const raw = useParams()['*'] ?? '';
  const sessionId = SESSION_ID.test(raw) ? raw : null;

  const [input, setInput] = useState('');
  const [turn, setTurn] = useState<TurnState | null>(null);
  const [pending, setPending] = useState<string | null>(null);
  const [sendError, setSendError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string[]>([]);
  const [actionError, setActionError] = useState<unknown>(null);
  const abortRef = useRef<AbortController | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);
  const streaming = turn !== null && turn.phase === 'streaming';

  const sessions = useQuery({
    queryKey: ['chat', 'sessions'],
    queryFn: () => api.get<PageOf<Session>>('/chat/sessions', { query: { limit: 80 } }),
  });
  const messages = useQuery({
    queryKey: ['chat', 'messages', sessionId],
    enabled: sessionId !== null,
    queryFn: () => api.get<PageOf<Message>>(`/chat/sessions/${sessionId}/messages`, { query: { limit: 200 } }),
  });
  const attention = useQuery({
    queryKey: ['chat', 'attention'],
    enabled: sessionId === null,
    queryFn: () => api.get<Attention>('/attention', { query: { limit: 3 } }),
  });

  // Leaving the page or switching to another conversation aborts a running turn (the server cancels the model call when the connection
  // closes). A navigation WE start (a new conversation created by the send itself) is recognised through activeSid and keeps the turn.
  const activeSid = useRef<string | null>(null);
  useEffect(
    () => () => {
      abortRef.current?.abort();
    },
    [],
  );
  useEffect(() => {
    if (activeSid.current !== null && activeSid.current === sessionId) {
      activeSid.current = null;
      return;
    }
    abortRef.current?.abort();
    setTurn(null);
    setPending(null);
    setSendError(null);
    setNotice([]);
  }, [sessionId]);
  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: 'end' });
  }, [turn?.answer, turn?.steps.length, turn?.plans.length, messages.data?.items.length, pending]);

  const groups = useMemo(() => groupSessions(sessions.data?.items ?? []), [sessions.data]);

  const newChat = useCallback(async (): Promise<string | null> => {
    try {
      const s = await api.post<Session>('/chat/sessions', {});
      activeSid.current = s.id;
      await qc.invalidateQueries({ queryKey: ['chat', 'sessions'] });
      nav(`/chat/${s.id}`);
      return s.id;
    } catch (e) {
      setActionError(e);
      return null;
    }
  }, [nav, qc]);

  async function removeSession(id: string) {
    setActionError(null);
    try {
      await api.delete(`/chat/sessions/${id}`);
      await qc.invalidateQueries({ queryKey: ['chat', 'sessions'] });
      if (id === sessionId) nav('/chat');
    } catch (e) {
      setActionError(e);
    }
  }

  const send = useCallback(
    async (text: string) => {
      const content = text.trim();
      if (!content || content.length > MAX_CHARS || streaming) return;
      setSendError(null);
      setNotice([]);
      setActionError(null);
      let sid = sessionId;
      if (!sid) {
        sid = await newChat();
        if (!sid) return;
      }
      setInput('');
      setPending(content);
      setTurn(newTurn());
      activeSid.current = sid;
      const ac = new AbortController();
      abortRef.current = ac;
      let last: TurnState = newTurn();
      try {
        await postMessageStream(sid, content, {
          signal: ac.signal,
          onEvent: (e) => {
            last = applyEvent(last, e);
            setTurn(last);
          },
        });
      } catch (err) {
        if (ac.signal.aborted) return;
        // A refused turn (409 / 429) stores nothing: put the text back so it is not lost.
        setSendError(describeSendError(err));
        setInput(content);
        setTurn(null);
        setPending(null);
        activeSid.current = null;
        return;
      }
      const lines = last.predictions
        .filter((p) => p.saved > 0)
        .map(
          (p) =>
            `${p.ticker}: prediction saved (${p.saved} horizon${p.saved !== 1 ? 's' : ''})${p.changedFrom ? ` · changed from ${p.changedFrom}` : ''}`,
        );
      if (last.phase === 'error')
        setSendError(`Error: ${last.error ?? 'The assistant could not complete this request. Please try again.'}`);
      await Promise.all([
        qc.invalidateQueries({ queryKey: ['chat', 'messages', sid] }),
        qc.invalidateQueries({ queryKey: ['chat', 'sessions'] }),
      ]);
      setNotice(lines);
      setTurn(null);
      setPending(null);
      activeSid.current = null;
    },
    [newChat, qc, sessionId, streaming],
  );

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    void send(input);
  }
  function onKey(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      void send(input);
    }
  }

  const items = messages.data?.items ?? [];
  const showHero = sessionId === null && !pending;
  const label = turn?.plans.length ? 'Analysts deliberating…' : 'Fetching data…';

  return (
    <div className="chat-layout">
      <aside className="chat-side" aria-label="Conversations">
        <div className="chat-side-head">
          <h2>
            <Icon name="smart_toy" size={18} /> Chat
          </h2>
          <p className="muted">Financial AI · stocks · markets · news</p>
        </div>
        <button className="btn primary chat-new" onClick={() => void newChat()} disabled={streaming}>
          <Icon name="edit" size={16} /> New conversation
        </button>
        {sessions.isLoading && <Spinner />}
        {sessions.isError && <ErrorNotice error={sessions.error} />}
        {sessions.data && sessions.data.items.length === 0 && (
          <p className="muted chat-empty">No conversations yet. Start by typing a question.</p>
        )}
        {groups.map(([name, list]) => (
          <div key={name}>
            <div className="date-group">{name}</div>
            <ul className="chat-sessions">
              {list.map((s) => {
                const title = s.title || 'New conversation';
                const label = title.length > 38 ? `${title.slice(0, 38)}…` : title;
                const meta =
                  (s.tickers?.length ?? 0) > 0 || s.last_rec
                    ? `${(s.tickers ?? []).slice(0, 3).join(', ')}${s.last_rec ? ` · ${s.last_rec.replace(/_/g, ' ')}` : ''}`
                    : (s.updated_at ?? '').slice(0, 16).replace('T', ' ');
                return (
                  <li key={s.id} className={s.id === sessionId ? 'active' : ''}>
                    <button
                      className="chat-session"
                      title={title}
                      onClick={() => nav(`/chat/${s.id}`)}
                      aria-current={s.id === sessionId ? 'true' : undefined}
                    >
                      <span className="chat-session-title">
                        {s.id === sessionId ? '▸ ' : ''}
                        {label}
                      </span>
                      <span className="muted chat-session-meta">{meta}</span>
                    </button>
                    <button
                      className="chat-del"
                      aria-label={`Delete conversation: ${title}`}
                      title="Delete this conversation"
                      onClick={() => void removeSession(s.id)}
                    >
                      <Icon name="delete" size={16} />
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </aside>

      <section className="chat-main" aria-label="Conversation">
        <PageHeader title="Chat" subtitle="Your AI financial assistant -- stocks, markets, economy & more" />
        <ErrorNotice error={actionError} />

        {showHero && (
          <div className="chat-hero">
            <div className="chat-hero-grid">
              <div className="hero-card" style={{ borderTopColor: '#2563EB' }}>
                <Icon name="bar_chart" size={20} />
                <h3>Stock Analysis</h3>
                <p>
                  Full 4-analyst APEX panel -- Fundamentals 40% · Research 30% · Macro 20% · News 10%. Dynamic weights
                  on earnings days &amp; Fed meetings.
                </p>
                <p className="hero-eg" style={{ color: '#2563EB' }}>
                  {'"Analyze NVDA" · "Should I buy AAPL?" · "Full report on MSFT"'}
                </p>
              </div>
              <div className="hero-card" style={{ borderTopColor: '#059669' }}>
                <Icon name="chat_bubble" size={20} />
                <h3>Financial Chat</h3>
                <p>
                  Live-data Q&amp;A. Calls market news, macro snapshot, sector performance, IPO data &amp; broker
                  research before answering.
                </p>
                <p className="hero-eg" style={{ color: '#059669' }}>
                  {'"What\'s happening in markets?" · "Latest IPOs" · "Fed rate outlook"'}
                </p>
              </div>
            </div>
            <div className="chat-chips">
              {CHIPS.map(([icon, text]) => (
                <span key={text} className="chat-chip">
                  <Icon name={icon} size={14} /> {text}
                </span>
              ))}
            </div>
            {attention.data && attention.data.items.length > 0 && (
              <div className="chat-nudge" role="region" aria-label="Items needing attention">
                <div className="chat-nudge-head">
                  <Icon name="warning" size={13} /> {attention.data.items.length} item
                  {attention.data.items.length !== 1 ? 's' : ''} need your attention
                </div>
                <div className="chat-nudge-btns">
                  {attention.data.items.map((n) => (
                    <button
                      key={`${n.ticker}-${n.title}`}
                      className="btn"
                      onClick={() => void send(n.query)}
                      disabled={streaming}
                    >
                      {n.title}
                    </button>
                  ))}
                </div>
              </div>
            )}
            <p className="chat-try">Try asking</p>
            <div className="chat-prompts">
              {PROMPTS.map(([p, icon]) => (
                <button key={p} className="btn" onClick={() => void send(p)} disabled={streaming}>
                  <Icon name={icon} size={16} /> {p}
                </button>
              ))}
            </div>
          </div>
        )}

        {sessionId !== null && messages.isLoading && <Spinner />}
        {sessionId !== null && messages.isError && <ErrorNotice error={messages.error} />}

        <div className="chat-messages" aria-live="off">
          {items.map((m) => (
            <MessageView key={m.id} m={m} />
          ))}
          {pending && (
            <div className="msg user" data-role="user">
              <div className="user-bubble">
                <Markdown text={pending} />
              </div>
            </div>
          )}
          {turn && (
            <div className="msg assistant" data-role="assistant" data-testid="live-turn">
              {turn.plans.map((p) => (
                <PlanCard key={p.ticker} plan={p} />
              ))}
              {turn.plans.length > 0 && (
                <h4 className="chat-delib">
                  <Icon name="psychology" size={18} /> Panel Deliberation --{' '}
                  <code>{turn.plans[turn.plans.length - 1]?.ticker}</code>
                </h4>
              )}
              <StepLog steps={turn.steps} label={label} open />
              {turn.answer && <Markdown text={`${turn.answer} ▌`} />}
              {turn.predictions.map((p) => (
                <div key={p.ticker}>
                  <PredictionCard data={p.data} elapsed={p.elapsed} />
                  <TickerPanel ticker={p.ticker} />
                </div>
              ))}
            </div>
          )}
          {notice.map((n) => (
            <p key={n} className="muted caption" role="status">
              <Icon name="save" size={12} /> {n}
            </p>
          ))}
          <div ref={endRef} />
        </div>

        {sendError && <Alert kind="error">{sendError}</Alert>}

        <form className="chat-input" onSubmit={onSubmit}>
          <label htmlFor="chat-text" className="sr-only">
            Message
          </label>
          <textarea
            id="chat-text"
            rows={2}
            maxLength={MAX_CHARS}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={onKey}
            disabled={streaming}
            placeholder="Ask anything financial -- 'Analyze NVDA', 'What's happening in markets?', 'Latest IPOs', 'Fed rate outlook'…"
          />
          <div className="chat-input-foot">
            <span className={`chat-count${input.length >= MAX_CHARS ? ' neg' : ' muted'}`} aria-live="polite">
              {input.length} / {MAX_CHARS}
            </span>
            <button type="submit" className="btn primary" disabled={streaming || input.trim() === ''}>
              <Icon name="send" size={16} /> Send
            </button>
          </div>
        </form>
      </section>
    </div>
  );
}
