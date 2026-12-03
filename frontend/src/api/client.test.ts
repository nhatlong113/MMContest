import { afterEach, describe, expect, it, vi } from 'vitest';
import { write } from './client';
import { ApiError } from './errors';

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

afterEach(() => vi.unstubAllGlobals());

describe('write() idempotency', () => {
  it('reuses the same Idempotency-Key when a network failure is retried automatically', async () => {
    const keys: string[] = [];
    let calls = 0;
    vi.stubGlobal('fetch', async (_url: string, init: RequestInit) => {
      keys.push((init.headers as Record<string, string>)['Idempotency-Key'] ?? '');
      calls += 1;
      if (calls === 1) throw new TypeError('network down');
      return json(200, { ok: true });
    });
    await write('test.retry-auto', 'POST', '/x', { a: 1 });
    expect(keys).toHaveLength(2);
    expect(keys[0]).toBe(keys[1]);
    expect(keys[0]).not.toBe('');
  });

  it('reuses the key on a user retry after an unknown outcome, and rotates it after a definitive answer', async () => {
    const keys: string[] = [];
    const answers: (() => Response)[] = [
      () => json(500, { status: 500, code: 'INTERNAL_INVARIANT', message: 'x', details: null }),
      () => json(200, { ok: true }),
      () => json(200, { ok: true }),
    ];
    vi.stubGlobal('fetch', async (_url: string, init: RequestInit) => {
      keys.push((init.headers as Record<string, string>)['Idempotency-Key'] ?? '');
      return (answers.shift() as () => Response)();
    });
    await expect(write('test.retry-user', 'POST', '/y', { a: 1 })).rejects.toBeInstanceOf(ApiError);
    await write('test.retry-user', 'POST', '/y', { a: 1 });
    await write('test.retry-user', 'POST', '/y', { a: 1 });
    expect(keys[1]).toBe(keys[0]);
    expect(keys[2]).not.toBe(keys[1]);
  });

  it('maps error codes to Vietnamese messages and keeps details', async () => {
    vi.stubGlobal('fetch', async () =>
      json(409, { status: 409, code: 'HOLD_LIMIT', message: 'too many', details: { violations: [] } }),
    );
    const err = await write('test.err', 'POST', '/z', {}).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).code).toBe('HOLD_LIMIT');
    expect((err as ApiError).message).toContain('tối đa 2 nhóm');
    expect((err as ApiError).uncertain).toBe(false);
  });
});
