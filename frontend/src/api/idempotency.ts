/**
 * Idempotency keys (BR-25, §9): one UUID per *user action*.
 *
 * - The same action retried with the same body reuses its key, so the server answers with the first result
 *   instead of acting twice (double click, flaky network, timeout).
 * - Once the outcome is definitive (2xx, or a 4xx business answer the server has stored) the next attempt
 *   is a new action and gets a new key.
 * - When the outcome is unknown (network error, timeout, 5xx) the key is kept for the retry.
 * - A different body for the same action gets a new key (otherwise the server would answer
 *   IDEMPOTENCY_CONFLICT).
 */

export type Outcome = 'definitive' | 'unknown';

interface Entry {
  key: string;
  fingerprint: string;
}

export function uuidv4(): string {
  const c: Crypto | undefined = typeof globalThis.crypto !== 'undefined' ? globalThis.crypto : undefined;
  if (c && typeof c.randomUUID === 'function') return c.randomUUID();
  const bytes = new Uint8Array(16);
  if (c && typeof c.getRandomValues === 'function') {
    c.getRandomValues(bytes);
  } else {
    for (let i = 0; i < 16; i += 1) bytes[i] = Math.floor(Math.random() * 256);
  }
  bytes[6] = ((bytes[6] ?? 0) & 0x0f) | 0x40;
  bytes[8] = ((bytes[8] ?? 0) & 0x3f) | 0x80;
  const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

export class IdempotencyKeyStore {
  private readonly entries = new Map<string, Entry>();

  constructor(private readonly generate: () => string = uuidv4) {}

  /** Key for `actionId` with this request `fingerprint` (e.g. the JSON body). */
  acquire(actionId: string, fingerprint: string): string {
    const existing = this.entries.get(actionId);
    if (existing && existing.fingerprint === fingerprint) return existing.key;
    const entry = { key: this.generate(), fingerprint };
    this.entries.set(actionId, entry);
    return entry.key;
  }

  /** Record how the attempt ended: definitive → forget the key; unknown → keep it for the retry. */
  settle(actionId: string, key: string, outcome: Outcome): void {
    const existing = this.entries.get(actionId);
    if (!existing || existing.key !== key) return;
    if (outcome === 'definitive') this.entries.delete(actionId);
  }

  /** Forget everything (e.g. after a session reset). */
  clear(): void {
    this.entries.clear();
  }

  has(actionId: string): boolean {
    return this.entries.has(actionId);
  }
}

/** Process-wide store used by the API layer. */
export const idempotencyKeys = new IdempotencyKeyStore();
