/**
 * Face-presence state machine for the active exam monitor (M3-07).
 *
 * Mirrors the policy in research/continuous_verification/README.md:
 * - face absent for T_loss (5000 ms) -> one accessible warning + one face_absent event
 * - multiple faces held for 1000 ms -> warning + one multiple_faces event
 * - recovery requires exactly one face stable for 500 ms
 * - one event per episode; retries reuse the same idempotency key
 *
 * Pure JS (no DOM / MediaPipe) so it can be unit-tested with `node --test`.
 */

export const T_LOSS_MS = 5000;
export const MULTIPLE_FACE_HOLD_MS = 1000;
export const RECOVERY_HOLD_MS = 500;
// Throttle MediaPipe detection to at most 20 FPS. Under 60 Hz rAF the 50 ms
// minimum interval yields every third frame (~20 FPS), keeping a safety margin
// above the NFR-2 >= 15 FPS target (a 66.7 ms throttle quantizes to 12 FPS).
export const DETECTION_INTERVAL_MS = 1000 / 20;
export const MAX_DETECTION_FPS = 20;

export const PRESENCE_EVENT_TYPES = {
  FACE_ABSENT: 'face_absent',
  MULTIPLE_FACES: 'multiple_faces',
};

export function buildIdempotencyKey(sessionId, eventType, episodeId) {
  const safeSession = String(sessionId ?? 'session').replace(/[^a-zA-Z0-9_-]/g, '');
  const safeEpisode = String(episodeId).replace(/[^a-zA-Z0-9_-]/g, '');
  return `presence-${safeSession}-${eventType}-${safeEpisode}`.slice(0, 100);
}

export class PresenceStateMachine {
  constructor({
    sessionId = 'session',
    tLossMs = T_LOSS_MS,
    multipleFaceHoldMs = MULTIPLE_FACE_HOLD_MS,
    recoveryHoldMs = RECOVERY_HOLD_MS,
  } = {}) {
    this.sessionId = sessionId;
    this.tLossMs = tLossMs;
    this.multipleFaceHoldMs = multipleFaceHoldMs;
    this.recoveryHoldMs = recoveryHoldMs;
    this.reset();
  }

  reset() {
    this.warning = null;
    this.absentSince = null;
    this.multipleSince = null;
    this.recoverySince = null;
    this.absentEpisodeActive = false;
    this.multipleEpisodeActive = false;
    this.episodeCounter = 0;
    this.lastFaceCount = null;
  }

  get state() {
    if (this.warning === PRESENCE_EVENT_TYPES.MULTIPLE_FACES) return 'multiple_faces';
    if (this.warning === PRESENCE_EVENT_TYPES.FACE_ABSENT) return 'face_absent';
    if (this.multipleSince !== null) return 'multiple_pending';
    if (this.absentSince !== null) return 'absent_pending';
    return 'present';
  }

  _emit(eventType, now) {
    const episodeId = `${Math.floor(now)}-${this.episodeCounter}`;
    this.episodeCounter += 1;
    return {
      event_type: eventType,
      occurred_at: new Date(now).toISOString(),
      idempotency_key: buildIdempotencyKey(this.sessionId, eventType, episodeId),
    };
  }

  /**
   * Feed one detection timestamp. Returns:
   * { faceCount, state, warning, events: [...new events], recovered }
   */
  update(rawFaceCount, now = Date.now()) {
    const faceCount = Math.max(0, Math.floor(Number(rawFaceCount) || 0));
    const events = [];
    let recovered = false;

    if (faceCount >= 2) {
      // Any faces visible ends a pending absence window, and recovery needs
      // exactly one face — cancel an in-progress recovery timer.
      this.absentSince = null;
      this.recoverySince = null;
      if (this.multipleSince === null) this.multipleSince = now;
      if (!this.multipleEpisodeActive && now - this.multipleSince >= this.multipleFaceHoldMs) {
        this.multipleEpisodeActive = true;
        this.warning = PRESENCE_EVENT_TYPES.MULTIPLE_FACES;
        events.push(this._emit(PRESENCE_EVENT_TYPES.MULTIPLE_FACES, now));
      }
    } else if (faceCount === 1) {
      this.multipleSince = null;
      this.multipleEpisodeActive = false;
      if (this.warning !== null) {
        if (this.recoverySince === null) this.recoverySince = now;
        if (now - this.recoverySince >= this.recoveryHoldMs) {
          this.warning = null;
          this.absentSince = null;
          this.absentEpisodeActive = false;
          this.recoverySince = null;
          recovered = true;
        }
      } else {
        this.absentSince = null;
        this.absentEpisodeActive = false;
        this.recoverySince = null;
      }
    } else {
      this.multipleSince = null;
      this.multipleEpisodeActive = false;
      this.recoverySince = null;
      if (!this.absentEpisodeActive) {
        if (this.absentSince === null) this.absentSince = now;
        if (now - this.absentSince >= this.tLossMs) {
          this.absentEpisodeActive = true;
          this.warning = PRESENCE_EVENT_TYPES.FACE_ABSENT;
          events.push(this._emit(PRESENCE_EVENT_TYPES.FACE_ABSENT, now));
        }
      }
    }

    this.lastFaceCount = faceCount;
    return {
      faceCount,
      state: this.state,
      warning: this.warning,
      events,
      recovered,
    };
  }
}
