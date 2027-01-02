/**
 * Periodic re-verification scheduling and retry policy helpers (M3-08).
 *
 * Defaults mirror services/api/core/config.py + research/continuous_verification:
 * interval 180 s, jitter +0..30 s, pre-check notice 10 s, retry backoff 15/30/60 s.
 * Jitter is deterministic per session/verification timestamp so a page reload
 * restores the same due time instead of rescheduling or flooding the API.
 */

export const REVERIFICATION_INTERVAL_SECONDS = 180;
export const REVERIFICATION_JITTER_SECONDS = 30;
export const PRECHECK_NOTICE_MS = 10000;
export const RETRY_BACKOFF_MS = [15000, 30000, 60000];
export const COOLDOWN_FALLBACK_SECONDS = 15;

function parseNonNegativeInt(value, fallback) {
  if (value === undefined || value === null || value === '') return fallback;
  const parsed = Number.parseInt(String(value), 10);
  if (!Number.isFinite(parsed) || parsed < 0) return fallback;
  return parsed;
}

export function readRecheckPolicy(env = {}) {
  const intervalSeconds = parseNonNegativeInt(
    env?.VITE_REVERIFICATION_INTERVAL_SECONDS,
    REVERIFICATION_INTERVAL_SECONDS,
  );
  const jitterSeconds = parseNonNegativeInt(
    env?.VITE_REVERIFICATION_JITTER_SECONDS,
    REVERIFICATION_JITTER_SECONDS,
  );
  return {
    intervalMs: Math.max(1, intervalSeconds) * 1000,
    jitterMs: jitterSeconds * 1000,
  };
}

/** Small deterministic FNV-1a hash for stable per-session jitter. */
export function hashString(input) {
  const text = String(input ?? '');
  let hash = 0x811c9dc5;
  for (let i = 0; i < text.length; i += 1) {
    hash ^= text.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193);
  }
  return hash >>> 0;
}

export function deterministicJitterMs(seed, jitterMs) {
  if (!Number.isFinite(jitterMs) || jitterMs <= 0) return 0;
  const range = Math.floor(jitterMs) + 1;
  return hashString(seed) % range;
}

/**
 * Initial schedule for a session with no periodic verification yet. Persisted
 * in sessionStorage by the page so reloads keep the same due time; if storage
 * is unavailable the seed gives the same stable result for the same start.
 */
export function initialDueAt({ sessionId, nowMs = Date.now(), policy, seed = 'initial' }) {
  const jitter = deterministicJitterMs(`${sessionId}:${seed}`, policy.jitterMs);
  return nowMs + policy.intervalMs + jitter;
}

/** Next due time anchored to the server's verified_at timestamp. */
export function nextDueAfterVerification({
  sessionId,
  verifiedAtMs,
  policy,
  fallbackNowMs = Date.now(),
}) {
  const base = Number.isFinite(verifiedAtMs) ? verifiedAtMs : fallbackNowMs;
  const jitter = deterministicJitterMs(`${sessionId}:verified:${base}`, policy.jitterMs);
  return base + policy.intervalMs + jitter;
}

/** Pre-check notice starts PRECHECK_NOTICE_MS before the due time. */
export function getRecheckPhase(dueAtMs, nowMs = Date.now(), noticeMs = PRECHECK_NOTICE_MS) {
  const msUntilDue = dueAtMs - nowMs;
  if (msUntilDue <= 0) {
    return { phase: 'due', msUntilDue: 0, noticeCountdownSeconds: 0 };
  }
  if (msUntilDue <= noticeMs) {
    return {
      phase: 'notice',
      msUntilDue,
      noticeCountdownSeconds: Math.max(1, Math.ceil(msUntilDue / 1000)),
    };
  }
  return { phase: 'waiting', msUntilDue, noticeCountdownSeconds: null };
}

export function parseRetryAfterSeconds(detail, fallback = COOLDOWN_FALLBACK_SECONDS) {
  const match = /retry after\s+(\d+)\s*seconds?/i.exec(String(detail ?? ''));
  if (!match) return fallback;
  const seconds = Number.parseInt(match[1], 10);
  return Number.isFinite(seconds) && seconds >= 0 ? seconds : fallback;
}

export function retryBackoffMs(attemptIndex) {
  const index = Math.max(0, Math.min(RETRY_BACKOFF_MS.length - 1, attemptIndex));
  return RETRY_BACKOFF_MS[index];
}
