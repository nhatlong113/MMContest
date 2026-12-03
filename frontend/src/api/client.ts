import { ApiError, messageForCode } from './errors';
import { idempotencyKeys } from './idempotency';
import type { ApiErrorBody, NotAvailable } from './types';

export const API_BASE = '/api/v1';

const DEFAULT_TIMEOUT_MS = 30_000;
const RETRY_DELAYS_MS = [600, 1500];
const RETRYABLE_STATUSES = new Set([502, 503, 504]);

type Method = 'GET' | 'POST' | 'PATCH' | 'DELETE';

export interface RequestOptions {
  method?: Method;
  body?: unknown;
  /** Required for every write (§9). Use `write()` to get one tied to a user action. */
  idempotencyKey?: string;
  timeoutMs?: number;
  signal?: AbortSignal;
  /** Retry transient failures (network, 502/503/504) with the same idempotency key. */
  retries?: number;
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function isErrorBody(x: unknown): x is ApiErrorBody {
  return typeof x === 'object' && x !== null && 'code' in x && typeof (x as { code: unknown }).code === 'string';
}

async function once<T>(path: string, opts: RequestOptions): Promise<T> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), opts.timeoutMs ?? DEFAULT_TIMEOUT_MS);
  const onAbort = () => controller.abort();
  opts.signal?.addEventListener('abort', onAbort);
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (opts.body !== undefined) headers['Content-Type'] = 'application/json';
  if (opts.idempotencyKey) headers['Idempotency-Key'] = opts.idempotencyKey;

  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      method: opts.method ?? 'GET',
      headers,
      body: opts.body === undefined ? undefined : JSON.stringify(opts.body),
      credentials: 'include',
      signal: controller.signal,
    });
  } catch (e) {
    const aborted = e instanceof DOMException && e.name === 'AbortError';
    if (aborted && opts.signal?.aborted) throw e; // caller cancelled (e.g. query unmounted)
    throw new ApiError({
      status: 0,
      code: aborted ? 'TIMEOUT' : 'NETWORK',
      kind: aborted ? 'timeout' : 'network',
      message: aborted
        ? 'Máy chủ phản hồi quá lâu. Bạn có thể thử lại — thao tác sẽ không bị ghi hai lần.'
        : 'Không kết nối được máy chủ. Kiểm tra mạng rồi thử lại — thao tác sẽ không bị ghi hai lần.',
    });
  } finally {
    clearTimeout(timeout);
    opts.signal?.removeEventListener('abort', onAbort);
  }

  const text = await res.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      if (res.ok) {
        throw new ApiError({ status: res.status, code: 'BAD_RESPONSE', kind: 'parse', message: 'Phản hồi máy chủ không hợp lệ.' });
      }
    }
  }
  if (res.ok) return data as T;

  if (isErrorBody(data)) {
    throw new ApiError({
      status: res.status,
      code: data.code,
      kind: 'http',
      message: messageForCode(data.code, data.message),
      details: data.details ?? null,
      serverMessage: data.message,
    });
  }
  const code = res.status === 401 ? 'SESSION_NOT_FOUND' : res.status === 503 ? 'SERVICE_STARTING' : `HTTP_${res.status}`;
  throw new ApiError({
    status: res.status,
    code,
    kind: 'http',
    message: messageForCode(code, `Lỗi máy chủ (HTTP ${res.status}).`),
  });
}

/** Low-level request with automatic retry of transient failures (same idempotency key on every attempt). */
export async function request<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const retries = opts.retries ?? (opts.method && opts.method !== 'GET' ? RETRY_DELAYS_MS.length : 0);
  for (let attempt = 0; ; attempt += 1) {
    try {
      return await once<T>(path, opts);
    } catch (e) {
      const transient =
        e instanceof ApiError && (e.kind === 'network' || (e.kind === 'http' && RETRYABLE_STATUSES.has(e.status) && e.code !== 'OVERLOADED'));
      if (!transient || attempt >= retries) throw e;
      await sleep(RETRY_DELAYS_MS[attempt] ?? 1500);
    }
  }
}

export function get<T>(path: string, signal?: AbortSignal): Promise<T> {
  return request<T>(path, { method: 'GET', signal });
}

/**
 * A write tied to a user action. The idempotency key is reused while the outcome stays unknown
 * (network error / timeout / 5xx) and the body is unchanged; a definitive answer releases it.
 */
export async function write<T>(
  actionId: string,
  method: Exclude<Method, 'GET'>,
  path: string,
  body?: unknown,
  opts: Pick<RequestOptions, 'timeoutMs'> = {},
): Promise<T> {
  const fingerprint = `${method} ${path} ${body === undefined ? '' : JSON.stringify(body)}`;
  const key = idempotencyKeys.acquire(actionId, fingerprint);
  try {
    const result = await request<T>(path, { method, body, idempotencyKey: key, timeoutMs: opts.timeoutMs });
    idempotencyKeys.settle(actionId, key, 'definitive');
    return result;
  } catch (e) {
    idempotencyKeys.settle(actionId, key, e instanceof ApiError && e.uncertain ? 'unknown' : 'definitive');
    throw e;
  }
}

/** Calls that run AI but write nothing business-wise (§9.2: no Idempotency-Key required). */
export function post<T>(path: string, body: unknown, opts: Pick<RequestOptions, 'timeoutMs'> = {}): Promise<T> {
  return request<T>(path, { method: 'POST', body, timeoutMs: opts.timeoutMs, retries: 1 });
}

export function isNotAvailable(x: unknown): x is NotAvailable {
  return typeof x === 'object' && x !== null && (x as { status?: unknown }).status === 'not_available_yet';
}
