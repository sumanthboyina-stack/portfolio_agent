import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { api, setUnauthorizedHandler } from './client';
import { ApiError } from './errors';

const json = (status: number, body: unknown, headers: Record<string, string> = {}) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': status >= 400 ? 'application/problem+json' : 'application/json', ...headers },
  });

let fetchMock: ReturnType<typeof vi.fn>;
beforeEach(() => {
  fetchMock = vi.fn();
  vi.stubGlobal('fetch', fetchMock);
  document.cookie = '__Host-csrf=tok123; path=/; secure';
});
afterEach(() => {
  vi.unstubAllGlobals();
  document.cookie = '__Host-csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/; secure';
});

function lastInit(): RequestInit & { headers: Record<string, string> } {
  return fetchMock.mock.calls.at(-1)![1] as RequestInit & { headers: Record<string, string> };
}

describe('api client', () => {
  it('uses same-origin credentials and no CSRF header on GET', async () => {
    fetchMock.mockResolvedValue(json(200, { ok: true }));
    await api.get('/health');
    expect(lastInit().credentials).toBe('same-origin');
    expect(lastInit().headers['X-CSRF-Token']).toBeUndefined();
  });

  it.each(['post', 'put', 'patch', 'delete'] as const)('adds X-CSRF-Token on %s', async (m) => {
    fetchMock.mockResolvedValue(json(200, {}));
    if (m === 'delete') await api.delete('/x');
    else await api[m]('/x', { a: 1 });
    expect(lastInit().headers['X-CSRF-Token']).toBe('tok123');
  });

  it('adds a strong If-Match when a version is given, and not otherwise', async () => {
    fetchMock.mockImplementation(async () => json(200, {}));
    await api.put('/accounts/1', { name: 'n' }, { version: 3 });
    expect(lastInit().headers['If-Match']).toBe('"3"');
    await api.put('/accounts/1', { name: 'n' });
    expect(lastInit().headers['If-Match']).toBeUndefined();
  });

  it('fetches a CSRF cookie first when there is none (signed-out Register dialog)', async () => {
    document.cookie = '__Host-csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/; secure';
    fetchMock.mockImplementation(async (u: string) => {
      if (u.endsWith('/auth/me')) document.cookie = '__Host-csrf=fresh; path=/; secure';
      return json(200, {});
    });
    await api.post('/public/access-requests', { name: 'a' });
    expect(fetchMock.mock.calls[0]![0]).toContain('/auth/me');
    expect(lastInit().headers['X-CSRF-Token']).toBe('fresh');
  });

  it('serialises query params and skips undefined', async () => {
    fetchMock.mockResolvedValue(json(200, {}));
    await api.get('/portfolio/holdings', { query: { limit: 50, cursor: undefined, scope: 'all' } });
    expect(fetchMock.mock.calls.at(-1)![0]).toBe('/api/v1/portfolio/holdings?limit=50&scope=all');
  });

  it('parses problem+json into a typed ApiError', async () => {
    fetchMock.mockResolvedValue(
      json(422, {
        type: 'urn:apex:problem:validation',
        title: 'Validation failed',
        status: 422,
        request_id: 'abc',
        errors: [{ loc: ['body', 'name'], msg: 'bad', type: 'x' }],
      }),
    );
    const err = await api.post('/x', {}).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    const e = err as ApiError;
    expect([e.status, e.title, e.requestId, e.errors[0]?.loc]).toEqual([
      422,
      'Validation failed',
      'abc',
      ['body', 'name'],
    ]);
  });

  it('marks 409 and 412 as conflicts and 429 with Retry-After', async () => {
    fetchMock.mockResolvedValueOnce(json(412, { title: 'Precondition Failed', status: 412 }));
    expect(((await api.put('/x', {}).catch((e: unknown) => e)) as ApiError).isConflict).toBe(true);
    fetchMock.mockResolvedValueOnce(json(429, { title: 'Too Many Requests', status: 429 }, { 'Retry-After': '30' }));
    const e = (await api.post('/x', {}).catch((x: unknown) => x)) as ApiError;
    expect([e.isRateLimited, e.retryAfter]).toEqual([true, 30]);
  });

  it('survives a non-JSON error body (a proxy page)', async () => {
    fetchMock.mockResolvedValue(new Response('<html>Bad gateway</html>', { status: 502, statusText: 'Bad Gateway' }));
    const e = (await api.get('/x').catch((x: unknown) => x)) as ApiError;
    expect([e.status, e.title, e.detail]).toEqual([502, 'Bad Gateway', undefined]);
  });

  it('sends the user to login on 401, unless the caller opts out', async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    fetchMock.mockResolvedValue(json(401, { title: 'Unauthorized', status: 401 }));
    await api.get('/portfolio/holdings').catch(() => undefined);
    expect(handler).toHaveBeenCalledTimes(1);
    await api.get('/auth/me', { redirectOn401: false }).catch(() => undefined);
    expect(handler).toHaveBeenCalledTimes(1);
  });

  it('never touches browser storage', async () => {
    const spy = vi.spyOn(Storage.prototype, 'setItem');
    fetchMock.mockResolvedValue(json(200, {}));
    await api.post('/x', { a: 1 });
    expect(spy).not.toHaveBeenCalled();
  });
});
