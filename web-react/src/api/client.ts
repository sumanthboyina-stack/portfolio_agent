/**
 * The ONE fetch wrapper (requirement 33). Every request:
 *  - uses credentials 'same-origin' (the session is an HttpOnly cookie; the SPA never sees a token),
 *  - adds X-CSRF-Token (copied from the readable __Host-csrf cookie) on every non-GET request,
 *  - adds If-Match when a row version is given,
 *  - parses problem+json into a typed ApiError,
 *  - sends the user to /login on a 401 (except where the caller handles it itself).
 * Nothing here touches localStorage / sessionStorage (requirement 31).
 */
import { ApiError, parseProblem } from './errors';

export const API_BASE = '/api/v1';
const CSRF_COOKIES = ['__Host-csrf', 'csrf']; // 'csrf' only when the API runs in plain-http localhost dev mode (Safari)
const SAFE = new Set(['GET', 'HEAD', 'OPTIONS']);

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  body?: unknown;
  /** Row version for optimistic concurrency; sent as a strong ETag: If-Match: "3". */
  version?: number | string;
  signal?: AbortSignal;
  headers?: Record<string, string>;
  /** Callers that treat 401 as a normal answer (the auth probe) opt out of the redirect. */
  redirectOn401?: boolean;
  query?: Record<string, string | number | boolean | null | undefined>;
}

let onUnauthorized: () => void = () => {
  if (!['/login', '/unsubscribe'].includes(window.location.pathname)) {
    const next = window.location.pathname + window.location.search;
    window.location.assign(`/login?next=${encodeURIComponent(next)}`);
  }
};

/** Tests (and the router, if it ever needs to) replace the 401 behaviour. */
export function setUnauthorizedHandler(fn: () => void): void {
  onUnauthorized = fn;
}

export function readCsrfCookie(): string | undefined {
  for (const name of CSRF_COOKIES) {
    const hit = document.cookie.split('; ').find((c) => c.startsWith(`${name}=`));
    if (hit) return decodeURIComponent(hit.slice(name.length + 1));
  }
  return undefined;
}

function url(path: string, query?: RequestOptions['query']): string {
  const u = new URL(API_BASE + path, window.location.origin);
  for (const [k, v] of Object.entries(query ?? {})) {
    if (v !== undefined && v !== null) u.searchParams.set(k, String(v));
  }
  return u.pathname + u.search;
}

async function ensureCsrf(): Promise<string | undefined> {
  const have = readCsrfCookie();
  if (have) return have;
  // GET /auth/me sets the cookie even on its 401: it is how a signed-out visitor (the Register dialog) gets a token.
  await fetch(url('/auth/me'), { credentials: 'same-origin' });
  return readCsrfCookie();
}

export async function apiFetch<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const method = opts.method ?? 'GET';
  const headers: Record<string, string> = { Accept: 'application/json', ...opts.headers };
  if (!SAFE.has(method)) {
    const token = await ensureCsrf();
    if (token) headers['X-CSRF-Token'] = token;
  }
  if (opts.version !== undefined) headers['If-Match'] = `"${opts.version}"`;
  let payload: BodyInit | undefined;
  if (opts.body instanceof FormData) {
    payload = opts.body; // multipart upload: the browser sets Content-Type with its boundary
  } else if (opts.body !== undefined) {
    headers['Content-Type'] = 'application/json';
    payload = JSON.stringify(opts.body);
  }
  const res = await fetch(url(path, opts.query), {
    method,
    headers,
    body: payload,
    signal: opts.signal ?? null,
    credentials: 'same-origin',
  });
  if (!res.ok) {
    const err = await parseProblem(res);
    if (res.status === 401 && opts.redirectOn401 !== false) onUnauthorized();
    throw err;
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const api = {
  get: <T>(path: string, opts?: Omit<RequestOptions, 'method' | 'body'>) =>
    apiFetch<T>(path, { ...opts, method: 'GET' }),
  post: <T>(path: string, body?: unknown, opts?: Omit<RequestOptions, 'method' | 'body'>) =>
    apiFetch<T>(path, { ...opts, method: 'POST', body }),
  put: <T>(path: string, body?: unknown, opts?: Omit<RequestOptions, 'method' | 'body'>) =>
    apiFetch<T>(path, { ...opts, method: 'PUT', body }),
  patch: <T>(path: string, body?: unknown, opts?: Omit<RequestOptions, 'method' | 'body'>) =>
    apiFetch<T>(path, { ...opts, method: 'PATCH', body }),
  /** Multipart file upload (CSRF, same-origin credentials, problem+json and the 401 redirect all still apply). */
  upload: <T>(path: string, form: FormData, opts?: Omit<RequestOptions, 'method' | 'body'>) =>
    apiFetch<T>(path, { ...opts, method: 'POST', body: form }),
  delete: <T>(path: string, opts?: Omit<RequestOptions, 'method' | 'body'>) =>
    apiFetch<T>(path, { ...opts, method: 'DELETE' }),
};

export { ApiError };
