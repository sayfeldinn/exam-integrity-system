/**
 * In-memory retry queue for client presence telemetry (M3-07).
 *
 * Presence events are non-blocking telemetry: failures are retried with the
 * same idempotency_key and payload (so the API's duplicate-key path returns
 * the existing row), with bounded exponential backoff. Permanent conflicts or
 * validation errors are dropped; a 401 stops the queue and lets the existing
 * auth logout path unmount the exam screen.
 */

const PERMANENT_DROP_STATUSES = new Set([400, 403, 404, 409, 422]);

export class PresenceEventQueue {
  constructor({
    send,
    schedule = (fn, delay) => setTimeout(fn, delay),
    clearSchedule = (handle) => clearTimeout(handle),
    baseDelayMs = 5000,
    maxDelayMs = 60000,
    onUnauthorized = null,
  }) {
    if (typeof send !== 'function') throw new Error('send callback is required');
    this.send = send;
    this.schedule = schedule;
    this.clearSchedule = clearSchedule;
    this.baseDelayMs = baseDelayMs;
    this.maxDelayMs = maxDelayMs;
    this.onUnauthorized = onUnauthorized;
    this.queue = [];
    this.retryTimer = null;
    this.flushing = false;
    this.flushPromise = null;
    this.stopped = false;
  }

  get pendingCount() {
    return this.queue.length;
  }

  enqueue(event) {
    if (this.stopped || !event?.idempotency_key) return Promise.resolve();
    if (this.queue.some((item) => item.event.idempotency_key === event.idempotency_key)) {
      return this.flushPromise ?? Promise.resolve();
    }
    this.queue.push({ event, attempts: 0 });
    return this.flush();
  }

  async flush() {
    if (this.flushing) return this.flushPromise;
    this.flushing = true;
    this.flushPromise = (async () => {
      while (!this.stopped && this.queue.length > 0) {
        const item = this.queue[0];
        try {
          await this.send(item.event);
          if (this.stopped) return;
          this.queue.shift();
          item.attempts = 0;
        } catch (err) {
          if (this.stopped) return;
          if (err?.status === 401) {
            this.queue = [];
            this.stopped = true;
            if (typeof this.onUnauthorized === 'function') this.onUnauthorized(err);
            return;
          }
          if (PERMANENT_DROP_STATUSES.has(err?.status)) {
            this.queue.shift();
            continue;
          }
          item.attempts += 1;
          const delay = Math.min(this.baseDelayMs * 2 ** (item.attempts - 1), this.maxDelayMs);
          this._scheduleRetry(delay);
          return;
        }
      }
    })();
    try {
      await this.flushPromise;
    } finally {
      this.flushing = false;
      this.flushPromise = null;
    }
  }

  _scheduleRetry(delay) {
    if (this.retryTimer !== null || this.stopped) return;
    this.retryTimer = this.schedule(() => {
      this.retryTimer = null;
      void this.flush();
    }, delay);
  }

  stop() {
    this.stopped = true;
    this.queue = [];
    if (this.retryTimer !== null) {
      this.clearSchedule(this.retryTimer);
      this.retryTimer = null;
    }
  }
}
