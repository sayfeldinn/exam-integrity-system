import test from 'node:test';
import assert from 'node:assert/strict';

import {
  buildIdempotencyKey,
  DETECTION_INTERVAL_MS,
  MAX_DETECTION_FPS,
  MULTIPLE_FACE_HOLD_MS,
  PresenceStateMachine,
  RECOVERY_HOLD_MS,
  T_LOSS_MS,
} from './engine.js';

test('detection throttle cap meets the NFR-2 >= 15 FPS target', () => {
  assert.equal(MAX_DETECTION_FPS, 20);
  assert.equal(DETECTION_INTERVAL_MS, 50);
  assert.ok(1000 / DETECTION_INTERVAL_MS >= 15);
});

test('face absence emits one face_absent event after T_loss and recovers after 500ms', () => {
  const machine = new PresenceStateMachine({ sessionId: 'session-1' });
  const start = 1_000_000;

  assert.deepEqual(machine.update(1, start).events, []);
  assert.equal(machine.update(0, start + 1000).events.length, 0);
  // One millisecond before T_loss: still pending, no warning/event.
  const beforeLoss = machine.update(0, start + 1000 + T_LOSS_MS - 1);
  assert.equal(beforeLoss.events.length, 0);
  assert.equal(beforeLoss.warning, null);
  assert.equal(beforeLoss.state, 'absent_pending');

  const atLoss = machine.update(0, start + 1000 + T_LOSS_MS);
  assert.equal(atLoss.warning, 'face_absent');
  assert.equal(atLoss.state, 'face_absent');
  assert.equal(atLoss.events.length, 1);
  assert.equal(atLoss.events[0].event_type, 'face_absent');
  assert.match(atLoss.events[0].idempotency_key, /^presence-session-1-face_absent-/);
  assert.ok(atLoss.events[0].idempotency_key.length <= 100);
  assert.equal(atLoss.events[0].occurred_at, new Date(start + 1000 + T_LOSS_MS).toISOString());

  // Repeated zero-face frames in the same episode never duplicate the event.
  const hold = machine.update(0, start + 1000 + T_LOSS_MS + 3000);
  assert.deepEqual(hold.events, []);
  assert.equal(hold.warning, 'face_absent');

  // One face must persist for the recovery hold before clearing the warning.
  const recovering = machine.update(1, start + 10_000);
  assert.equal(recovering.warning, 'face_absent');
  assert.equal(recovering.recovered, false);
  const stillRecovering = machine.update(1, start + 10_000 + RECOVERY_HOLD_MS - 1);
  assert.equal(stillRecovering.warning, 'face_absent');
  const recovered = machine.update(1, start + 10_000 + RECOVERY_HOLD_MS);
  assert.equal(recovered.warning, null);
  assert.equal(recovered.recovered, true);
  assert.equal(recovered.state, 'present');

  // A new absence episode gets a fresh idempotency key.
  const secondStart = start + 20_000;
  machine.update(0, secondStart);
  const second = machine.update(0, secondStart + T_LOSS_MS);
  assert.equal(second.events.length, 1);
  assert.notEqual(second.events[0].idempotency_key, atLoss.events[0].idempotency_key);
});

test('brief face flicker resets the T_loss timer and never alerts', () => {
  const machine = new PresenceStateMachine({ sessionId: 'session-flicker' });
  const start = 2_000_000;
  machine.update(0, start);
  assert.equal(machine.update(1, start + 3000).state, 'present');
  assert.deepEqual(machine.update(0, start + 4000).events, []);
  const before = machine.update(0, start + 4000 + T_LOSS_MS - 1);
  assert.deepEqual(before.events, []);
  assert.equal(before.warning, null);
  const after = machine.update(0, start + 4000 + T_LOSS_MS);
  assert.equal(after.events.length, 1);
  assert.equal(after.events[0].event_type, 'face_absent');
});

test('multiple faces emit after hold period once and recover with one stable face', () => {
  const machine = new PresenceStateMachine({ sessionId: 'session-multi' });
  const start = 3_000_000;
  assert.deepEqual(machine.update(2, start).events, []);
  const beforeHold = machine.update(2, start + MULTIPLE_FACE_HOLD_MS - 1);
  assert.deepEqual(beforeHold.events, []);
  assert.equal(beforeHold.state, 'multiple_pending');

  const atHold = machine.update(2, start + MULTIPLE_FACE_HOLD_MS);
  assert.equal(atHold.warning, 'multiple_faces');
  assert.equal(atHold.events.length, 1);
  assert.equal(atHold.events[0].event_type, 'multiple_faces');
  assert.match(atHold.events[0].idempotency_key, /^presence-session-multi-multiple_faces-/);
  assert.deepEqual(machine.update(2, start + 5000).events, []);

  // A single frame of one face does not clear immediately; need 500 ms stable.
  assert.equal(machine.update(1, start + 6000).warning, 'multiple_faces');
  assert.equal(machine.update(1, start + 6000 + RECOVERY_HOLD_MS - 1).warning, 'multiple_faces');
  const cleared = machine.update(1, start + 6000 + RECOVERY_HOLD_MS);
  assert.equal(cleared.warning, null);
  assert.equal(cleared.recovered, true);
});

test('multiple-face hold resets if the second face disappears early', () => {
  const machine = new PresenceStateMachine({ sessionId: 'session-reset' });
  const start = 4_000_000;
  machine.update(2, start);
  machine.update(1, start + 500);
  const reset = machine.update(2, start + 600);
  assert.equal(reset.state, 'multiple_pending');
  assert.deepEqual(machine.update(2, start + 1500).events, []);
  assert.equal(machine.update(2, start + 1600).events.length, 1);
});

test('idempotency keys are bounded and sanitized for any session id', () => {
  const key = buildIdempotencyKey('session/with spaces', 'face_absent', '123-0');
  assert.equal(key, 'presence-sessionwithspaces-face_absent-123-0');
  const long = buildIdempotencyKey('x'.repeat(200), 'multiple_faces', '999');
  assert.ok(long.length <= 100);
});
