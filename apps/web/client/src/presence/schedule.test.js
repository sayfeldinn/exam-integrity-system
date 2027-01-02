import test from 'node:test';
import assert from 'node:assert/strict';

import {
  COOLDOWN_FALLBACK_SECONDS,
  deterministicJitterMs,
  getRecheckPhase,
  initialDueAt,
  nextDueAfterVerification,
  parseRetryAfterSeconds,
  PRECHECK_NOTICE_MS,
  readRecheckPolicy,
  RETRY_BACKOFF_MS,
  retryBackoffMs,
} from './schedule.js';

test('policy defaults mirror the server and env overrides are parsed safely', () => {
  assert.deepEqual(readRecheckPolicy({}), { intervalMs: 180_000, jitterMs: 30_000 });
  assert.deepEqual(
    readRecheckPolicy({
      VITE_REVERIFICATION_INTERVAL_SECONDS: '60',
      VITE_REVERIFICATION_JITTER_SECONDS: '5',
    }),
    { intervalMs: 60_000, jitterMs: 5_000 },
  );
  // Invalid/negative values fall back to defaults; zero jitter is allowed.
  assert.deepEqual(
    readRecheckPolicy({
      VITE_REVERIFICATION_INTERVAL_SECONDS: 'nope',
      VITE_REVERIFICATION_JITTER_SECONDS: '0',
    }),
    { intervalMs: 180_000, jitterMs: 0 },
  );
});

test('deterministic jitter stays within bounds and varies by session/episode', () => {
  const jitter = deterministicJitterMs('session-a:initial', 30_000);
  assert.ok(jitter >= 0 && jitter <= 30_000);
  assert.equal(jitter, deterministicJitterMs('session-a:initial', 30_000));
  assert.equal(deterministicJitterMs('session-a', 0), 0);
  const samples = new Set();
  for (let i = 0; i < 10; i += 1) {
    samples.add(deterministicJitterMs(`session-${i}:initial`, 30_000));
  }
  assert.ok(samples.size > 1);
});

test('initial and post-verification schedules are stable across reloads', () => {
  const policy = { intervalMs: 180_000, jitterMs: 30_000 };
  const due = initialDueAt({ sessionId: 'session-1', nowMs: 1_000_000, policy });
  assert.ok(due >= 1_000_000 + 180_000);
  assert.ok(due <= 1_000_000 + 210_000);
  assert.equal(due, initialDueAt({ sessionId: 'session-1', nowMs: 9_999_999, policy }) - 8_999_999);

  const verified = Date.parse('2027-01-01T12:00:00Z');
  const next = nextDueAfterVerification({
    sessionId: 'session-1',
    verifiedAtMs: verified,
    policy,
  });
  assert.ok(next >= verified + 180_000);
  assert.ok(next <= verified + 210_000);
  assert.equal(
    next,
    nextDueAfterVerification({ sessionId: 'session-1', verifiedAtMs: verified, policy }),
  );
});

test('pre-check notice starts 10s before due and countdown reaches due', () => {
  const dueAt = 1_000_000 + 60_000;
  const waiting = getRecheckPhase(dueAt, 1_000_000);
  assert.equal(waiting.phase, 'waiting');
  assert.equal(waiting.noticeCountdownSeconds, null);
  assert.equal(waiting.msUntilDue, 60_000);

  const notice = getRecheckPhase(dueAt, dueAt - PRECHECK_NOTICE_MS);
  assert.equal(notice.phase, 'notice');
  assert.equal(notice.noticeCountdownSeconds, 10);

  const noticeSmall = getRecheckPhase(dueAt, dueAt - 1200);
  assert.equal(noticeSmall.phase, 'notice');
  assert.equal(noticeSmall.noticeCountdownSeconds, 2);

  const due = getRecheckPhase(dueAt, dueAt);
  assert.equal(due.phase, 'due');
  assert.equal(due.msUntilDue, 0);

  const pastDue = getRecheckPhase(dueAt, dueAt + 5000);
  assert.equal(pastDue.phase, 'due');
});

test('server cooldown detail parsing and retry backoff are bounded', () => {
  assert.equal(
    parseRetryAfterSeconds('Re-verification cooldown active; retry after 12 seconds'),
    12,
  );
  assert.equal(
    parseRetryAfterSeconds('Re-verification cooldown active'),
    COOLDOWN_FALLBACK_SECONDS,
  );
  assert.equal(parseRetryAfterSeconds(undefined, 3), 3);

  assert.deepEqual(RETRY_BACKOFF_MS, [15000, 30000, 60000]);
  assert.equal(retryBackoffMs(0), 15000);
  assert.equal(retryBackoffMs(1), 30000);
  assert.equal(retryBackoffMs(2), 60000);
  assert.equal(retryBackoffMs(99), 60000);
});
