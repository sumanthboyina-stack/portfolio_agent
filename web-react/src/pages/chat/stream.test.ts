import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '@/api/errors';
import { postMessageStream, SseParser, toChatEvent, type ChatEvent } from './stream';
import { applyEvent, newTurn } from './turn';

afterEach(() => vi.unstubAllGlobals());

/** A fixture stream with every event name, CRLF framing (what sse-starlette sends) and a keep-alive comment. */
const FIXTURE = [
  ': ping\r\n\r\n',
  'event: plan\r\ndata: {"ticker":"NVDA","gaps":["news"],"sources":[{"icon":"bolt","label":"News (7d)","detail":"No recent records","live":true}],"weights":{"fundamentals":0.45,"research":0.3,"macro":0.15,"news":0.1},"regime":"RISK_ON"}\r\n\r\n',
  'event: step\r\ndata: {"kind":"info","text":"Running live agents for: news"}\r\n\r\n',
  'event: step\r\ndata: {"kind":"tool","text":"get_news(NVDA)"}\r\n\r\n',
  'event: token\r\ndata: {"text":"Draft "}\r\n\r\n',
  'event: token\r\ndata: {"text":"answer"}\r\n\r\n',
  'event: token\r\ndata: {"reset":true}\r\n\r\n',
  'event: token\r\ndata: {"text":"Final answer."}\r\n\r\n',
  'event: prediction\r\ndata: {"ticker":"NVDA","elapsed":12.345,"model":"M1","prediction":{"recommendation":"BUY","reasoning":"r"},"saved":3,"changed_from":"HOLD"}\r\n\r\n',
  'event: done\r\ndata: {"message_id":7,"content":"Final answer.","model":"M1","mode":"chat"}\r\n\r\n',
  'event: error\r\ndata: {"message":"The assistant could not complete this request. Please try again."}\r\n\r\n',
  'event: mystery\r\ndata: {"x":1}\r\n\r\n',
].join('');

function parseAll(text: string, chunk = text.length): ChatEvent[] {
  const p = new SseParser();
  const out: ChatEvent[] = [];
  for (let i = 0; i < text.length; i += chunk) {
    for (const f of p.push(text.slice(i, i + chunk))) {
      const e = toChatEvent(f);
      if (e) out.push(e);
    }
  }
  return out;
}

describe('SSE parsing', () => {
  it('parses plan | step | token | reset | prediction | done | error and drops unknown frames and comments', () => {
    const ev = parseAll(FIXTURE);
    expect(ev.map((e) => e.type)).toEqual([
      'plan',
      'step',
      'step',
      'token',
      'token',
      'token',
      'token',
      'prediction',
      'done',
      'error',
    ]);
    const plan = ev[0];
    expect(plan).toMatchObject({ type: 'plan', plan: { ticker: 'NVDA', gaps: ['news'], regime: 'RISK_ON' } });
    expect(ev[5]).toEqual({ type: 'token', text: '', reset: true });
    expect(ev[7]).toMatchObject({ type: 'prediction', ticker: 'NVDA', saved: 3, changedFrom: 'HOLD', elapsed: 12.345 });
    expect(ev[8]).toMatchObject({ type: 'done', messageId: 7, content: 'Final answer.', mode: 'chat' });
  });

  it('gives the same events however the bytes are chunked (1 char at a time)', () => {
    expect(parseAll(FIXTURE, 1)).toEqual(parseAll(FIXTURE));
    expect(parseAll(FIXTURE, 7)).toEqual(parseAll(FIXTURE));
  });

  it('ignores malformed JSON and non-object payloads instead of throwing', () => {
    expect(toChatEvent({ event: 'token', data: '{not json' })).toBeNull();
    expect(toChatEvent({ event: 'token', data: '[1,2]' })).toBeNull();
    expect(toChatEvent({ event: 'step', data: '{"kind":"weird","text":"x"}' })).toEqual({
      type: 'step',
      kind: 'info',
      text: 'x',
    });
  });
});

describe('turn reducer', () => {
  it('streams tokens, drops them on reset, and finishes with the full answer', () => {
    let s = newTurn();
    for (const e of parseAll(FIXTURE).slice(0, 5)) s = applyEvent(s, e);
    expect(s.answer).toBe('Draft answer');
    expect(s.steps.map((x) => x.kind)).toEqual(['info', 'tool']);
    s = applyEvent(s, { type: 'token', text: '', reset: true });
    expect(s.answer).toBe('');
    s = applyEvent(s, { type: 'token', text: 'Final answer.', reset: false });
    s = applyEvent(s, { type: 'done', messageId: 1, content: 'Final answer.', model: 'M1', mode: 'chat' });
    expect(s).toMatchObject({ phase: 'done', answer: 'Final answer.', model: 'M1' });
  });
  it('an error event ends the turn with the fixed message', () => {
    const s = applyEvent(newTurn(), { type: 'error', message: 'boom' });
    expect(s).toMatchObject({ phase: 'error', error: 'boom' });
  });
});

function sseResponse(text: string, chunks = 3): Response {
  const enc = new TextEncoder();
  const bytes = enc.encode(text);
  const size = Math.ceil(bytes.length / chunks);
  const stream = new ReadableStream<Uint8Array>({
    start(c) {
      for (let i = 0; i < bytes.length; i += size) c.enqueue(bytes.slice(i, i + size));
      c.close();
    },
  });
  return new Response(stream, { status: 200, headers: { 'Content-Type': 'text/event-stream' } });
}

describe('postMessageStream', () => {
  it('POSTs with the CSRF header and same-origin credentials, streams typed events, and never retries', async () => {
    document.cookie = '__Host-csrf=tok123; path=/; secure';
    const fetchMock = vi.fn(async () => sseResponse(FIXTURE));
    vi.stubGlobal('fetch', fetchMock);
    const got: ChatEvent[] = [];
    await postMessageStream('abc', 'hello', { signal: new AbortController().signal, onEvent: (e) => got.push(e) });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe('/api/v1/chat/sessions/abc/messages');
    expect(init.method).toBe('POST');
    expect(init.credentials).toBe('same-origin');
    expect((init.headers as Record<string, string>)['X-CSRF-Token']).toBe('tok123');
    expect(JSON.parse(String(init.body))).toEqual({ content: 'hello' });
    expect(got.map((e) => e.type)).toContain('done');
  });

  it('turns a 429 into an ApiError carrying Retry-After and does not retry', async () => {
    document.cookie = '__Host-csrf=tok123; path=/; secure';
    const fetchMock = vi.fn(
      async () =>
        new Response(
          JSON.stringify({
            title: 'Too Many Requests',
            detail: "Today's assistant budget is used up.",
            type: 'urn:apex:problem:daily-budget',
          }),
          {
            status: 429,
            headers: { 'Content-Type': 'application/problem+json', 'Retry-After': '3600' },
          },
        ),
    );
    vi.stubGlobal('fetch', fetchMock);
    const err = await postMessageStream('abc', 'x', { signal: new AbortController().signal, onEvent: () => {} }).catch(
      (e: unknown) => e,
    );
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({ status: 429, retryAfter: 3600 });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('rejects when the caller aborts (navigation away)', async () => {
    document.cookie = '__Host-csrf=tok123; path=/; secure';
    const ac = new AbortController();
    vi.stubGlobal(
      'fetch',
      vi.fn(async (_u: string, init: RequestInit) => {
        return await new Promise<Response>((_res, rej) => {
          init.signal?.addEventListener('abort', () => rej(new DOMException('aborted', 'AbortError')));
        });
      }),
    );
    const p = postMessageStream('abc', 'x', { signal: ac.signal, onEvent: () => {} });
    ac.abort();
    await expect(p).rejects.toMatchObject({ name: 'AbortError' });
  });
});
