import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import Chat, { MAX_CHARS, describeSendError, groupSessions } from './index';
import { ApiError } from '@/api/errors';

const json = (body: unknown, status = 200, headers: Record<string, string> = {}) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json', ...headers } });
const page = (items: unknown[]) => ({ items, next_cursor: null, total: items.length });
// Local calendar date (the page groups by local time; toISOString() is UTC and flips a day in the evening).
const _n = new Date();
const today = `${_n.getFullYear()}-${String(_n.getMonth() + 1).padStart(2, '0')}-${String(_n.getDate()).padStart(2, '0')}`;
const SESSIONS = [
  {
    id: 's1',
    title: 'Analyze NVDA',
    tickers: ['NVDA'],
    last_rec: 'STRONG_BUY',
    created_at: `${today}T10:00:00`,
    updated_at: `${today}T10:05:00`,
  },
  {
    id: 's2',
    title: 'Old chat',
    tickers: [],
    last_rec: null,
    created_at: '2020-01-01T10:00:00',
    updated_at: '2020-01-01T10:05:00',
  },
];

interface Opts {
  messages?: Record<string, unknown[]>;
  post?: () => Response;
  postedBodies?: unknown[];
  calls?: { url: string; method: string }[];
  attention?: unknown[];
}
function setup(path = '/chat', o: Opts = {}) {
  document.cookie = '__Host-csrf=tok; path=/; secure';
  const messages = o.messages ?? { s1: [], s2: [] };
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? 'GET';
      o.calls?.push({ url, method });
      if (url.startsWith('/api/v1/chat/sessions') && method === 'GET' && !url.includes('/messages'))
        return json(page(SESSIONS));
      const m = /\/chat\/sessions\/(\w+)\/messages/.exec(url);
      if (m && method === 'GET') return json(page(messages[m[1] ?? ''] ?? []));
      if (m && method === 'POST') {
        o.postedBodies?.push(JSON.parse(String(init?.body)));
        return o.post ? o.post() : new Response('', { status: 200 });
      }
      if (url.startsWith('/api/v1/attention')) return json({ items: o.attention ?? [] });
      if (url.includes('/ticker-context/'))
        return json({
          ticker: 'NVDA',
          permission: { decision: 'BLOCKED', memo: 'On the restricted list.' },
          permission_error: false,
          fit: null,
          position: null,
        });
      if (url === '/api/v1/chat/sessions' && method === 'POST')
        return json({ ...SESSIONS[0], id: 'new1', title: 'New conversation', tickers: [] }, 201);
      if (url.startsWith('/api/v1/chat/sessions/') && method === 'DELETE') return json({ removed: 1 });
      return json({}, 404);
    }),
  );
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="chat/*" element={<Chat />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
beforeEach(() => {
  Element.prototype.scrollIntoView = vi.fn();
});
afterEach(() => vi.unstubAllGlobals());

const sse = (...frames: string[]) =>
  new Response(frames.join(''), { status: 200, headers: { 'Content-Type': 'text/event-stream' } });
const frame = (event: string, data: unknown) => `event: ${event}\r\ndata: ${JSON.stringify(data)}\r\n\r\n`;

describe('helpers', () => {
  it('groups sessions into Today / Yesterday / Last 7 days / Older', () => {
    const now = new Date(2026, 11, 3, 12);
    const mk = (id: string, d: string) => ({
      id,
      title: id,
      tickers: [],
      last_rec: null,
      created_at: d,
      updated_at: d,
    });
    const g = groupSessions(
      [
        mk('a', '2026-12-03T01:00:00'),
        mk('b', '2026-12-02T23:00:00'),
        mk('c', '2026-11-30T00:00:00'),
        mk('d', '2026-01-01T00:00:00'),
        mk('e', 'junk'),
      ],
      now,
    );
    expect(g.map(([n, l]) => [n, l.map((s) => s.id)])).toEqual([
      ['Today', ['a']],
      ['Yesterday', ['b']],
      ['Last 7 days', ['c']],
      ['Older', ['d', 'e']],
    ]);
  });
  it('explains 409 and 429 (with Retry-After) differently from a generic error', () => {
    expect(
      describeSendError(
        new ApiError({ status: 409, title: 'Conflict', detail: 'This conversation is full. Start a new one.' }),
      ),
    ).toBe('This conversation is full. Start a new one.');
    expect(
      describeSendError(
        new ApiError({
          status: 429,
          title: 'x',
          detail: "Today's assistant budget is used up. It resets at midnight UTC.",
          type: 'urn:apex:problem:daily-budget',
          retryAfter: 7200,
        }),
      ),
    ).toBe("Today's assistant budget is used up. It resets at midnight UTC. Try again in 2 h.");
    expect(describeSendError(new ApiError({ status: 429, title: 'x', retryAfter: 30 }))).toBe(
      'Too many messages. Slow down. Try again in 30 seconds.',
    );
    expect(describeSendError(new ApiError({ status: 429, title: 'x' }))).toContain('Try again shortly.');
  });
});

describe('Chat page', () => {
  it('shows the hero, grouped sessions and the send box with a 4000-char counter', async () => {
    setup();
    expect(await screen.findByText('Stock Analysis')).toBeInTheDocument();
    expect(await screen.findByText('Today')).toBeInTheDocument();
    expect(screen.getByText('Older')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Analyze NVDA' })).toBeInTheDocument(); // the suggested prompt
    const box = screen.getByLabelText('Message');
    expect(box).toHaveAttribute('maxlength', String(MAX_CHARS));
    expect(screen.getByText(`0 / ${MAX_CHARS}`)).toBeInTheDocument();
    await userEvent.type(box, 'hello');
    expect(screen.getByText(`5 / ${MAX_CHARS}`)).toBeInTheDocument();
  });

  it('shows attention nudges on the hero', async () => {
    setup('/chat', { attention: [{ ticker: 'TSLA', title: 'TSLA SELL signal', query: 'Review TSLA' }] });
    expect(await screen.findByText('1 item need your attention')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'TSLA SELL signal' })).toBeInTheDocument();
  });

  it('neutralises an XSS payload in a model answer (no script, no inline handler, no javascript: link)', async () => {
    const payload =
      'Hi <script>window.__x=1</script><img src=x onerror="window.__x=2"> [click](javascript:alert(1)) <a href="javascript:alert(2)">y</a>';
    setup('/chat/s1', {
      messages: { s1: [{ id: 1, role: 'assistant', type: 'text', content: payload, metadata: {}, created_at: null }] },
    });
    const msg = await screen.findByText(/^Hi/);
    const root = msg.closest('.msg') as HTMLElement;
    expect(root.querySelector('script')).toBeNull();
    expect(root.innerHTML).not.toMatch(/onerror/i);
    expect(root.innerHTML).not.toMatch(/javascript:/i);
    expect((window as unknown as Record<string, unknown>)['__x']).toBeUndefined();
  });

  it('renders history: user bubble, markdown answer, prediction card with the policy banner', async () => {
    setup('/chat/s1', {
      messages: {
        s1: [
          { id: 1, role: 'user', type: 'text', content: 'Analyze NVDA', metadata: {}, created_at: null },
          { id: 2, role: 'assistant', type: 'text', content: 'Some **bold** point', metadata: {}, created_at: null },
          {
            id: 3,
            role: 'assistant',
            type: 'prediction',
            content: 'because',
            metadata: {
              ticker: 'NVDA',
              recommendation: 'STRONG_BUY',
              prediction: 'BULLISH',
              composite_score: 8,
              confidence: 7,
              target_price: 1200.5,
              horizon: '1m',
              fundamental_score: 9,
              research_score: 7,
              macro_score: 6,
              news_score: 5,
              reasoning: 'Strong <b>growth</b>',
              elapsed: 3.5,
              panel_summary: { chen_verdict: 'Bullish', key_debate: 'Valuation' },
              horizons: [
                {
                  horizon_days: 21,
                  predicted_direction: 'UP',
                  predicted_return_low: 1,
                  predicted_return_high: 6.5,
                  conviction_score: 7,
                  reasoning_text: 'momentum',
                },
              ],
              pt_mean: 1300,
              pt_current_price: 1000,
              pt_num_analysts: 30,
            },
            created_at: null,
          },
        ],
      },
    });
    expect((await screen.findByText('bold')).tagName).toBe('STRONG');
    const card = await screen.findByRole('article', { name: 'Prediction for NVDA' });
    expect(within(card).getByText('STRONG BUY')).toBeInTheDocument();
    expect(within(card).getByText(/Target \$1,200\.50/)).toBeInTheDocument();
    expect(within(card).getByText('21d · Month')).toBeInTheDocument();
    expect(within(card).getByText('↑ +1.00% to +6.50%')).toBeInTheDocument();
    expect(within(card).getByText('Strong <b>growth</b>')).toBeInTheDocument(); // model text is escaped, not interpreted
    expect(within(card).getByText('(+30.00%)')).toBeInTheDocument();
    expect(await screen.findByText(/Action permission: BLOCKED/)).toBeInTheDocument();
  });

  it('streams a chat turn: steps, answer, then reloads the stored messages', async () => {
    const calls: { url: string; method: string }[] = [];
    const posted: unknown[] = [];
    const messages: Record<string, unknown[]> = { s1: [] };
    setup('/chat/s1', {
      calls,
      postedBodies: posted,
      messages,
      post: () => {
        messages['s1'] = [
          { id: 1, role: 'user', type: 'text', content: 'What is up?', metadata: {}, created_at: null },
          { id: 2, role: 'assistant', type: 'text', content: 'Final answer.', metadata: {}, created_at: null },
        ];
        return sse(
          frame('step', { kind: 'tool', text: 'get_market_news()' }),
          frame('token', { text: 'Draft' }),
          frame('token', { reset: true }),
          frame('token', { text: 'Final answer.' }),
          frame('done', { message_id: 2, content: 'Final answer.', model: 'M1', mode: 'chat' }),
        );
      },
    });
    await screen.findByText('Stock Analysis').catch(() => undefined);
    const box = await screen.findByLabelText('Message');
    await userEvent.type(box, 'What is up?');
    await userEvent.click(screen.getByRole('button', { name: /Send/ }));
    await waitFor(() => expect(posted).toEqual([{ content: 'What is up?' }]));
    expect(await screen.findByText('Final answer.')).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByTestId('live-turn')).toBeNull());
    expect(screen.getByText('What is up?')).toBeInTheDocument();
    expect(calls.filter((c) => c.method === 'POST' && c.url.includes('/messages'))).toHaveLength(1); // no auto-retry
  });

  it('shows the plan card and a saved-prediction caption for a predict turn', async () => {
    setup('/chat/s1', {
      post: () =>
        sse(
          frame('plan', {
            ticker: 'NVDA',
            gaps: ['news'],
            sources: [
              { icon: 'bolt', label: 'News (7d)', detail: 'No recent records -- live agent will run', live: true },
            ],
            weights: { fundamentals: 0.5, research: 0.3, macro: 0.1, news: 0.1 },
            regime: 'EARNINGS_RELEASE',
          }),
          frame('step', { kind: 'info', text: 'Running live agents for: news' }),
          frame('prediction', {
            ticker: 'NVDA',
            elapsed: 2,
            model: 'M1',
            prediction: { recommendation: 'HOLD', reasoning: 'ok' },
            saved: 2,
            changed_from: 'BUY',
          }),
          frame('done', { message_id: 9, mode: 'predict' }),
        ),
    });
    await userEvent.type(await screen.findByLabelText('Message'), 'Analyze NVDA');
    await userEvent.click(screen.getByRole('button', { name: /Send/ }));
    expect(await screen.findByText('NVDA: prediction saved (2 horizons) · changed from BUY')).toBeInTheDocument();
  });

  it.each([
    [
      409,
      { title: 'Conflict', detail: 'A reply is already being written for this conversation.' },
      {},
      'A reply is already being written for this conversation.',
    ],
    [
      429,
      {
        title: 'Too Many Requests',
        detail: "Today's assistant budget is used up. It resets at midnight UTC.",
        type: 'urn:apex:problem:daily-budget',
      },
      { 'Retry-After': '5400' },
      'Try again in 1 h 30 min',
    ],
  ])('a %s answer is explained, keeps the typed text and is not retried', async (status, body, headers, expected) => {
    const calls: { url: string; method: string }[] = [];
    setup('/chat/s1', {
      calls,
      post: () => json(body, status, { 'Content-Type': 'application/problem+json', ...headers }),
    });
    await userEvent.type(await screen.findByLabelText('Message'), 'keep me');
    await userEvent.click(screen.getByRole('button', { name: /Send/ }));
    expect(await screen.findByRole('alert')).toHaveTextContent(expected);
    expect(screen.getByLabelText('Message')).toHaveValue('keep me');
    expect(calls.filter((c) => c.method === 'POST' && c.url.includes('/messages'))).toHaveLength(1);
  });

  it('creates and deletes conversations', async () => {
    const calls: { url: string; method: string }[] = [];
    setup('/chat', { calls });
    await userEvent.click(await screen.findByRole('button', { name: /New conversation/ }));
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.url === '/api/v1/chat/sessions')).toBe(true));
    await userEvent.click(await screen.findByRole('button', { name: 'Delete conversation: Old chat' }));
    await waitFor(() =>
      expect(calls.some((c) => c.method === 'DELETE' && c.url === '/api/v1/chat/sessions/s2')).toBe(true),
    );
  });
});
