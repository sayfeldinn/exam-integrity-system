/**
 * Client-side liveness landmark geometry + challenge state machine (M2-08).
 *
 * Mirrors the thresholds in research/liveness/README.md and
 * research/liveness/prototype.py. Detection runs on raw (non-mirrored) camera
 * pixels; only the CSS preview is mirrored. The proof is validated again
 * server-side by services/cv-identity — this module only produces the compact
 * completion events (action + start/end timestamps), never frames or landmark
 * streams.
 */

export const EAR_CLOSED = 0.2;
export const EAR_OPEN = 0.28;
export const BLINK_MIN_MS = 60;
export const BLINK_PAIR_MIN_GAP_MS = 150;
export const YAW_TURN_THRESHOLD = 0.25;
export const TURN_HOLD_MIN_MS = 400;

export const ACTION_MIN_MS = {
  blink_twice: 250,
  turn_head_left: 400,
  turn_head_right: 400,
};
export const ACTION_MAX_MS = {
  blink_twice: 6000,
  turn_head_left: 8000,
  turn_head_right: 8000,
};

export const ACTIONS = ['blink_twice', 'turn_head_left', 'turn_head_right'];

// MediaPipe Face Mesh (468 landmark) indices used by the research prototype.
export const LEFT_EYE = [33, 160, 158, 133, 153, 144];
export const RIGHT_EYE = [362, 385, 387, 263, 373, 380];
export const LEFT_EYE_OUTER = 33;
export const RIGHT_EYE_OUTER = 263;
export const NOSE_TIP = 1;
export const MIN_LANDMARKS = 468;

export const ACTION_LABELS = {
  blink_twice: 'Blink twice',
  turn_head_left: 'Turn your head left',
  turn_head_right: 'Turn your head right',
};

export function actionLabel(action) {
  return ACTION_LABELS[action] ?? action;
}

function coord(point) {
  return point && typeof point.x === 'number' && typeof point.y === 'number' ? point : null;
}

export function eyeAspectRatio(landmarks, indices) {
  const points = indices.map((i) => coord(landmarks[i]));
  if (points.some((p) => !p)) return null;
  const [p1, p2, p3, p4, p5, p6] = points;
  const horizontal = Math.abs(p1.x - p4.x);
  if (horizontal <= 1e-6) return 0;
  const vertical = Math.abs(p2.y - p6.y) + Math.abs(p3.y - p5.y);
  return vertical / (2 * horizontal);
}

export function normalizedYaw(landmarks) {
  const left = coord(landmarks[LEFT_EYE_OUTER]);
  const right = coord(landmarks[RIGHT_EYE_OUTER]);
  const nose = coord(landmarks[NOSE_TIP]);
  if (!left || !right || !nose) return null;
  const ipd = Math.abs(right.x - left.x);
  if (ipd <= 1e-6) return 0;
  const eyeMidX = (left.x + right.x) / 2;
  return (nose.x - eyeMidX) / ipd;
}

/** Returns `{ear, yaw}` for one detected face, or null if landmarks are invalid. */
export function analyzeFace(landmarks) {
  if (!landmarks || landmarks.length < MIN_LANDMARKS) return null;
  const leftEar = eyeAspectRatio(landmarks, LEFT_EYE);
  const rightEar = eyeAspectRatio(landmarks, RIGHT_EYE);
  if (leftEar === null || rightEar === null) return null;
  const yaw = normalizedYaw(landmarks);
  if (yaw === null) return null;
  return { ear: (leftEar + rightEar) / 2, yaw };
}

/**
 * Stateful action detector. Actions must complete in the exact issued order;
 * wrong-direction turns or partial blinks are ignored until the right action
 * completes. `processFrame` accepts timestamps as integer milliseconds so
 * emitted durations match the ISO-8601 proof values exactly.
 */
export class LivenessTracker {
  constructor(actions) {
    if (!Array.isArray(actions) || actions.length === 0) {
      throw new Error('LivenessTracker requires at least one action');
    }
    this.actions = [...actions];
    this.index = 0;
    this.events = [];
    this.faceCount = 0;
    this.lastMetrics = null;
    this.lastEventAt = null;
    this._resetActionState();
  }

  get currentAction() {
    return this.actions[this.index] ?? null;
  }

  get completed() {
    return this.index >= this.actions.length;
  }

  _resetActionState() {
    this.eyeClosed = false;
    this.closedStart = null;
    this.blinks = [];
    this._blinkPending = null;
    this.turnDir = null;
    this.turnStart = null;
  }

  /** Restart only the current action (10 s per-action prompt timeout). */
  resetCurrentAction() {
    this._resetActionState();
  }

  _emit(action, startedAt, completedAt) {
    const min = ACTION_MIN_MS[action] ?? 0;
    const max = ACTION_MAX_MS[action] ?? Number.POSITIVE_INFINITY;
    const duration = completedAt - startedAt;
    if (duration < min || duration > max) {
      // Client and server agree on bounds; a stale partial never emits.
      this._resetActionState();
      return;
    }
    this.events.push({ action, startedAt, completedAt });
    this.lastEventAt = completedAt;
    this.index += 1;
    this._resetActionState();
  }

  _processBlink(timestampMs, ear) {
    if (this._blinkPending) {
      if (timestampMs >= this._blinkPending.readyAt) {
        this._emit('blink_twice', this._blinkPending.startedAt, timestampMs);
      }
      return;
    }

    if (!this.eyeClosed && ear < EAR_CLOSED) {
      this.eyeClosed = true;
      this.closedStart = timestampMs;
      return;
    }
    if (this.eyeClosed && ear > EAR_OPEN) {
      const blink = {
        startedAt: this.closedStart,
        endedAt: timestampMs,
      };
      this.eyeClosed = false;
      this.closedStart = null;
      if (blink.endedAt - blink.startedAt < BLINK_MIN_MS) return;

      this.blinks.push(blink);
      if (this.blinks.length > 2) this.blinks = this.blinks.slice(-2);
      if (this.blinks.length < 2) return;

      const [first, second] = this.blinks;
      const startGap = second.startedAt - first.startedAt;
      if (startGap < BLINK_PAIR_MIN_GAP_MS) {
        // Too close together: slide the window so the second blink can pair
        // with a later one.
        this.blinks = [second];
        return;
      }
      const total = second.endedAt - first.startedAt;
      if (total > ACTION_MAX_MS.blink_twice) {
        this.blinks = [second];
        return;
      }
      if (total >= ACTION_MIN_MS.blink_twice) {
        this._emit('blink_twice', first.startedAt, second.endedAt);
      } else {
        // Two valid blinks completed faster than the server minimum; wait for
        // the minimum window to elapse before completing the action.
        this._blinkPending = {
          startedAt: first.startedAt,
          readyAt: first.startedAt + ACTION_MIN_MS.blink_twice,
        };
        this.blinks = [];
      }
    }
  }

  _processTurn(timestampMs, yaw, action) {
    const dir =
      yaw >= YAW_TURN_THRESHOLD
        ? 'turn_head_left'
        : yaw <= -YAW_TURN_THRESHOLD
          ? 'turn_head_right'
          : null;
    if (dir !== this.turnDir) {
      this.turnDir = dir;
      this.turnStart = dir === null ? null : timestampMs;
    }
    if (dir !== action || this.turnStart === null) return;
    const heldMs = timestampMs - this.turnStart;
    if (heldMs >= ACTION_MIN_MS[action]) {
      this._emit(action, this.turnStart, timestampMs);
    }
  }

  /**
   * Feed one processed video frame.
   * `landmarks` must be the landmark array for the single face when
   * `faceCount === 1`; ignored otherwise.
   */
  processFrame({ timestampMs, faceCount, landmarks }) {
    const t = Math.round(timestampMs);
    this.faceCount = faceCount;
    if (this.completed) return this.events;

    if (faceCount !== 1 || !landmarks) {
      if (this.faceCount !== 1) this._resetActionState();
      this.lastMetrics = null;
      return this.events;
    }

    const metrics = analyzeFace(landmarks);
    if (!metrics) {
      this._resetActionState();
      this.lastMetrics = null;
      return this.events;
    }
    this.lastMetrics = metrics;

    const action = this.currentAction;
    if (!action) return this.events;
    if (action === 'blink_twice') {
      this._processBlink(t, metrics.ear);
    } else {
      this._processTurn(t, metrics.yaw, action);
    }
    return this.events;
  }
}

export function buildProof({ challengeId, tracker, fps, completedAtMs }) {
  return {
    challenge_id: challengeId,
    events: tracker.events.map((event) => ({
      action: event.action,
      started_at: new Date(event.startedAt).toISOString(),
      completed_at: new Date(event.completedAt).toISOString(),
    })),
    fps: Number(fps.toFixed(2)),
    completed_at: new Date(completedAtMs).toISOString(),
  };
}
