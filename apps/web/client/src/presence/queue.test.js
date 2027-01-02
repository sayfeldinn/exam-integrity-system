import test from 'node:test';
import assert from 'node:assert/strict';

import { PresenceEventQueue } from './queue.js';

function makeEvent(key, type = 'face_absent') {
  return {
    event_type: type,
    occurred_at: '2027-01-01T12:05:10.000Z',
    idempotency_key: key,
  };
}

test('retries a failed event with the same key and payload, then drains the next event', async () => {
  let scheduled = null;
  const sent = [];
  let failFirst = true;
  const queue = new PresenceEventQueue({
    send: async (event) => {
      sent.push(event);
      if (failFirst) {
        failFirst = false;
        const err = new Error('network down');
        throw err;
      }
    },
    schedule: (fn, delay) => {
      scheduled = { fn, delay };
      return 1;
    },
    clearSchedule: () => {
      scheduled = null;
    },
  });

  const first = makeEvent('presence-key-1');
  await queue.enqueue(first);
  assert.equal(sent.length, 1);
  assert.equal(queue.pendingCount, 1);
  assert.equal(scheduled.delay, 5000);

  // Re-enqueueing the same idempotency key while pending does not duplicate it.
  await queue.enqueue({ ...first });
  assert.equal(sent.length, 1);
  assert.equal(queue.pendingCount, 1);

  scheduled.fn();
  await queue.flush();
  assert.equal(sent.length, 2);
  assert.deepEqual(sent[1], sent[0]);
  assert.equal(queue.pendingCount, 0);

  await queue.enqueue(makeEvent('presence-key-2', 'multiple_faces'));
  assert.equal(sent.length, 3);
  assert.equal(queue.pendingCount, 0);
  assert.equal(sent[2].idempotency_key, 'presence-key-2');
});

test('backoff grows exponentially and stays capped', async () => {
  const delays = [];
  const timers = [];
  let sends = 0;
  const queue = new PresenceEventQueue({
    send: async () => {
      sends += 1;
      throw new Error('unavailable');
    },
    schedule: (fn, delay) => {
      delays.push(delay);
      timers.push(fn);
      return fn;
    },
    clearSchedule: () => {},
    baseDelayMs: 1000,
    maxDelayMs: 4000,
  });
  await queue.enqueue(makeEvent('key-backoff'));
  assert.equal(sends, 1);
  assert.deepEqual(delays, [1000]);
  for (let i = 0; i < 3; i += 1) {
    const timer = timers.shift();
    timer();
    await queue.flush();
  }
  assert.equal(sends, 4);
  assert.deepEqual(delays, [1000, 2000, 4000, 4000]);
  queue.stop();
});

test('permanent conflicts are dropped and 401 stops the queue + notifies logout', async () => {
  let sends = 0;
  const dropped = new PresenceEventQueue({
    send: async () => {
      sends += 1;
      const err = new Error('conflict');
      err.status = 409;
      throw err;
    },
  });
  await dropped.enqueue(makeEvent('key-conflict'));
  assert.equal(sends, 1);
  assert.equal(dropped.pendingCount, 0);

  let unauthorized = 0;
  const stopped = new PresenceEventQueue({
    send: async () => {
      const err = new Error('unauthorized');
      err.status = 401;
      throw err;
    },
    onUnauthorized: () => {
      unauthorized += 1;
    },
  });
  await stopped.enqueue(makeEvent('key-auth'));
  assert.equal(stopped.pendingCount, 0);
  assert.equal(unauthorized, 1);
  await stopped.enqueue(makeEvent('key-after-stop'));
  assert.equal(stopped.pendingCount, 0);
});

test('stop clears pending work and cancels retry timer', async () => {
  let timerCleared = false;
  const queue = new PresenceEventQueue({
    send: async () => {
      throw new Error('down');
    },
    schedule: () => 42,
    clearSchedule: (handle) => {
      timerCleared = handle === 42;
    },
  });
  await queue.enqueue(makeEvent('key-stop'));
  assert.equal(queue.pendingCount, 1);
  queue.stop();
  assert.equal(timerCleared, true);
  assert.equal(queue.pendingCount, 0);
  assert.equal(queue.retryTimer, null);
});
