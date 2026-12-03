import { describe, expect, it } from 'vitest';
import { IdempotencyKeyStore, uuidv4 } from './idempotency';

function counter() {
  let n = 0;
  return () => `key-${++n}`;
}

describe('IdempotencyKeyStore', () => {
  it('reuses the key when the same action is retried after an unknown outcome', () => {
    const s = new IdempotencyKeyStore(counter());
    const k1 = s.acquire('buyer.reservation', '{"a":1}');
    s.settle('buyer.reservation', k1, 'unknown');
    const k2 = s.acquire('buyer.reservation', '{"a":1}');
    expect(k2).toBe(k1);
  });

  it('reuses the key for a double click before any answer', () => {
    const s = new IdempotencyKeyStore(counter());
    expect(s.acquire('x', 'body')).toBe(s.acquire('x', 'body'));
  });

  it('issues a new key once the outcome is definitive (success or business error)', () => {
    const s = new IdempotencyKeyStore(counter());
    const k1 = s.acquire('x', 'body');
    s.settle('x', k1, 'definitive');
    expect(s.acquire('x', 'body')).not.toBe(k1);
  });

  it('issues a new key when the body changes (avoids IDEMPOTENCY_CONFLICT)', () => {
    const s = new IdempotencyKeyStore(counter());
    const k1 = s.acquire('x', 'body-1');
    s.settle('x', k1, 'unknown');
    expect(s.acquire('x', 'body-2')).not.toBe(k1);
  });

  it('keeps separate keys per action', () => {
    const s = new IdempotencyKeyStore(counter());
    expect(s.acquire('a', 'b')).not.toBe(s.acquire('c', 'b'));
  });

  it('ignores a late settle of an older key', () => {
    const s = new IdempotencyKeyStore(counter());
    const k1 = s.acquire('x', 'body-1');
    const k2 = s.acquire('x', 'body-2');
    s.settle('x', k1, 'definitive');
    expect(s.acquire('x', 'body-2')).toBe(k2);
  });
});

describe('uuidv4', () => {
  it('produces RFC 4122 v4 identifiers', () => {
    const id = uuidv4();
    expect(id).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
    expect(uuidv4()).not.toBe(id);
  });
});
