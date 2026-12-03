/** A problem+json response (RFC 9457) as the API sends it: no stack traces, SQL, paths or echoed input. */
export interface FieldError {
  loc: string[];
  msg: string;
  type: string;
}

export class ApiError extends Error {
  readonly status: number;
  readonly title: string;
  readonly detail: string | undefined;
  readonly type: string;
  readonly requestId: string | undefined;
  readonly errors: FieldError[];
  readonly retryAfter: number | undefined;

  constructor(init: {
    status: number;
    title: string;
    detail?: string | undefined;
    type?: string | undefined;
    requestId?: string | undefined;
    errors?: FieldError[] | undefined;
    retryAfter?: number | undefined;
  }) {
    super(init.detail ?? init.title);
    this.name = 'ApiError';
    this.status = init.status;
    this.title = init.title;
    this.detail = init.detail;
    this.type = init.type ?? 'about:blank';
    this.requestId = init.requestId;
    this.errors = init.errors ?? [];
    this.retryAfter = init.retryAfter;
  }

  /** 409 / 412: someone (or another tab) changed it. The UI says "This changed since you loaded it — reload". */
  get isConflict(): boolean {
    return this.status === 409 || this.status === 412;
  }
  get isUnauthenticated(): boolean {
    return this.status === 401;
  }
  get isRateLimited(): boolean {
    return this.status === 429;
  }
}

export const CHANGED_SINCE_LOADED = 'This changed since you loaded it — reload';

function isRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === 'object' && v !== null;
}

function asFieldErrors(v: unknown): FieldError[] {
  if (!Array.isArray(v)) return [];
  return v.filter(isRecord).map((e) => ({
    loc: Array.isArray(e['loc']) ? e['loc'].map(String) : [],
    msg: String(e['msg'] ?? ''),
    type: String(e['type'] ?? ''),
  }));
}

/** Parse an error response. Never throws: a non-JSON body (a proxy error page) becomes a generic ApiError. */
export async function parseProblem(res: Response): Promise<ApiError> {
  let body: unknown;
  try {
    body = await res.json();
  } catch {
    body = undefined;
  }
  const retry = Number(res.headers.get('Retry-After'));
  const p = isRecord(body) ? body : {};
  return new ApiError({
    status: res.status,
    title: typeof p['title'] === 'string' ? p['title'] : res.statusText || 'Request failed',
    detail: typeof p['detail'] === 'string' ? p['detail'] : undefined,
    type: typeof p['type'] === 'string' ? p['type'] : undefined,
    requestId: typeof p['request_id'] === 'string' ? p['request_id'] : (res.headers.get('X-Request-ID') ?? undefined),
    errors: asFieldErrors(p['errors']),
    retryAfter: Number.isFinite(retry) && retry > 0 ? retry : undefined,
  });
}
