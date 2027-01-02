import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  Camera,
  Check,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Loader2,
  Mic,
  RefreshCw,
  ShieldAlert,
  XCircle,
} from 'lucide-react';
import InterfaceSelector from '../../components/InterfaceSelector.jsx';
import { questions } from '../../data.js';
import {
  AUTH_LOGOUT_EVENT,
  ApiError,
  ApiUnreachableError,
  createPresenceEvent,
  getIdentityVerification,
  getMyExams,
  startExamSession,
  submitExamSession,
  submitPeriodicReverification,
} from '../../lib/api.js';
import { closeFaceLandmarker, loadFaceLandmarker } from '../../liveness/mediapipe.js';
import { captureFrameBlob } from '../../presence/capture.js';
import { DETECTION_INTERVAL_MS, PresenceStateMachine } from '../../presence/engine.js';
import { PresenceEventQueue } from '../../presence/queue.js';
import {
  getRecheckPhase,
  initialDueAt,
  nextDueAfterVerification,
  parseRetryAfterSeconds,
  readRecheckPolicy,
  retryBackoffMs,
} from '../../presence/schedule.js';

const LETTERS = ['A', 'B', 'C', 'D'];
const EXAM_SECONDS = 90 * 60;
const DUE_STORAGE_PREFIX = 'exam_integrity.recheck_due.';

function formatTime(total) {
  const safe = Math.max(0, Math.floor(total));
  const h = Math.floor(safe / 3600);
  const m = Math.floor((safe % 3600) / 60);
  const s = safe % 60;
  return [h, m, s].map((n) => String(n).padStart(2, '0')).join(':');
}

function formatShortClock(totalSeconds) {
  const safe = Math.max(0, Math.ceil(totalSeconds));
  const m = Math.floor(safe / 60);
  const s = safe % 60;
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

function stopStream(stream) {
  if (!stream) return;
  stream.getTracks().forEach((track) => track.stop());
}

function cameraErrorMessage(err) {
  switch (err?.name) {
    case 'UnsupportedError':
      return 'Camera access is not available in this browser or context (HTTPS/localhost required).';
    case 'NotAllowedError':
    case 'SecurityError':
      return 'Camera permission was denied. Allow camera access, then retry the camera.';
    case 'NotFoundError':
    case 'DevicesNotFoundError':
      return 'No camera was found on this device. Connect a webcam to enable face monitoring.';
    case 'NotReadableError':
    case 'TrackStartError':
      return 'The camera is already in use by another application. Close it and retry.';
    case 'OverconstrainedError':
      return 'The camera does not support the requested video settings. Try another camera.';
    default:
      return 'Could not start the camera. Check browser permissions and retry.';
  }
}

function describeError(err) {
  if (err instanceof ApiUnreachableError) return err.message;
  if (err instanceof ApiError) return err.detail;
  return 'Something went wrong. Please try again.';
}

function loadDueFromStorage(sessionId) {
  try {
    const raw = window.sessionStorage.getItem(`${DUE_STORAGE_PREFIX}${sessionId}`);
    if (!raw) return null;
    const value = Number.parseInt(raw, 10);
    return Number.isFinite(value) ? value : null;
  } catch {
    return null;
  }
}

function saveDueToStorage(sessionId, dueAt) {
  try {
    window.sessionStorage.setItem(`${DUE_STORAGE_PREFIX}${sessionId}`, String(dueAt));
  } catch {
    // Storage unavailable: schedule still lives in memory for this page load.
  }
}

function resolveSessionItem(items, sessionId) {
  return items.find((item) => item.session_id === sessionId) ?? null;
}

function statusLabel(status) {
  switch (status) {
    case 'passed':
      return 'Passed';
    case 'needs_review':
      return 'Needs review';
    case 'failed':
      return 'Failed';
    default:
      return status ?? '';
  }
}

function statusClass(status) {
  if (status === 'passed') return 'ok';
  if (status === 'needs_review') return 'warn';
  return 'bad';
}

async function waitForVideoReady(video, timeoutMs = 7000) {
  const started = performance.now();
  while (performance.now() - started < timeoutMs) {
    if (video.readyState >= 2 && video.videoWidth > 0) return;
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
  throw new Error('camera_ready_timeout');
}

// M3-09: server-authoritative exam gate. Restores the student's session status
// (waiting / in_progress / submitted / terminated) and latest exam_entry
// verification after reload, then wires start and submit to the API.
export default function Exam() {
  const [searchParams] = useSearchParams();
  const sessionId = searchParams.get('sessionId');
  const examId = searchParams.get('examId');
  return <ExamGate key={sessionId ?? 'none'} sessionId={sessionId} examId={examId} />;
}

function GateShell({ title, message, role, children }) {
  return (
    <div className="student-page">
      <InterfaceSelector />
      <div className="student-wrap wide">
        <div className="panel compact liveness-result" role={role}>
          <div className="liveness-result-icon bad">
            <ShieldAlert size={30} aria-hidden="true" />
          </div>
          <h3>{title}</h3>
          <p className="liveness-result-text">{message}</p>
          <div className="liveness-stack-actions">{children}</div>
        </div>
      </div>
    </div>
  );
}

function SubmittedScreen({ answeredCount = null, restored = false }) {
  return (
    <div className="student-page">
      <InterfaceSelector />
      <div className="student-wrap">
        <div className="logo-tile" style={{ background: '#12a35f', color: '#fff' }}>
          <Check size={26} />
        </div>
        <h1>Exam submitted</h1>
        <p className="student-tag">
          {restored || answeredCount === null
            ? 'Your exam session has been submitted. Your proctor will review the session.'
            : `Your ${answeredCount} answers were recorded. Your proctor will review the session.`}
        </p>
        <Link to="/" className="btn btn-blue">
          Back to home
        </Link>
      </div>
    </div>
  );
}

function ExamGate({ sessionId, examId }) {
  const [phase, setPhase] = useState(sessionId ? 'checking' : 'blocked');
  const [message, setMessage] = useState(
    sessionId
      ? ''
      : 'Start an exam session and complete the liveness check before entering the exam.',
  );
  const [attempt, setAttempt] = useState(0);
  const [examItem, setExamItem] = useState(null);
  const [session, setSession] = useState(null);
  const [startError, setStartError] = useState('');
  const [submittedMeta, setSubmittedMeta] = useState({ answeredCount: null, restored: false });

  useEffect(() => {
    if (!sessionId) return undefined;
    let cancelled = false;
    const controller = new AbortController();
    (async () => {
      try {
        const [latest, examList] = await Promise.all([
          getIdentityVerification(sessionId, controller.signal),
          getMyExams(controller.signal),
        ]);
        if (cancelled) return;
        if (latest.status !== 'passed') {
          setPhase('blocked');
          setMessage(
            latest.status === 'needs_review'
              ? 'Your latest exam-entry verification needs review. Complete a successful liveness check before entering the exam.'
              : 'Your latest exam-entry verification failed. Complete a successful liveness check before entering the exam.',
          );
          return;
        }
        const item = resolveSessionItem(examList.items, sessionId);
        if (!item || !item.session_status) {
          setPhase('error');
          setMessage('Could not restore this exam session from the server. Please try again.');
          return;
        }
        setExamItem(item);
        if (item.session_status === 'submitted') {
          setSubmittedMeta({ answeredCount: null, restored: true });
          setPhase('submitted');
        } else if (item.session_status === 'terminated') {
          setPhase('terminated');
          setMessage(
            'This exam session has been terminated and can no longer be accessed. Contact your proctor.',
          );
        } else if (item.session_status === 'in_progress') {
          setPhase('active');
        } else {
          setPhase('start_ready');
        }
      } catch (err) {
        if (cancelled || controller.signal.aborted) return;
        if (err instanceof ApiError && err.status === 404) {
          setPhase('blocked');
          setMessage(
            'No exam-entry verification was found for this session. Complete the liveness check before entering the exam.',
          );
          return;
        }
        if (err instanceof ApiError && err.status === 403) {
          setPhase('blocked');
          setMessage(err.detail || 'You are not authorized to enter this exam session.');
          return;
        }
        setPhase('error');
        setMessage(
          err instanceof ApiUnreachableError
            ? err.message
            : err?.detail || 'Could not verify your exam-entry status. Please try again.',
        );
      }
    })();
    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [sessionId, attempt]);

  async function handleStart() {
    if (!sessionId) return;
    setStartError('');
    setPhase('starting');
    try {
      const started = await startExamSession(sessionId);
      setSession(started);
      setPhase('active');
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        // Reconcile a race (double click/tab): the server remains authoritative.
        try {
          const examList = await getMyExams();
          const item = resolveSessionItem(examList.items, sessionId);
          if (item?.session_status === 'in_progress') {
            setExamItem(item);
            setPhase('active');
            return;
          }
          if (item?.session_status === 'submitted') {
            setSubmittedMeta({ answeredCount: null, restored: true });
            setPhase('submitted');
            return;
          }
          if (item?.session_status === 'terminated') {
            setPhase('terminated');
            setMessage('This exam session has been terminated. Contact your proctor.');
            return;
          }
        } catch {
          // Fall through to showing the start error.
        }
        setPhase('start_ready');
        setStartError(err.detail || 'The exam session could not be started.');
        return;
      }
      setPhase('start_ready');
      setStartError(describeError(err));
    }
  }

  const reconcileSession = useCallback(async () => {
    if (!sessionId) return;
    try {
      const examList = await getMyExams();
      const item = resolveSessionItem(examList.items, sessionId);
      if (!item || !item.session_status) {
        setPhase('blocked');
        setMessage('This exam session is no longer active.');
        return;
      }
      setExamItem(item);
      if (item.session_status === 'submitted') {
        setSubmittedMeta({ answeredCount: null, restored: true });
        setPhase('submitted');
      } else if (item.session_status === 'terminated') {
        setPhase('terminated');
        setMessage(
          'This exam session has been terminated and can no longer be accessed. Contact your proctor.',
        );
      } else if (item.session_status === 'in_progress') {
        // The server still reports the session active; keep the screen as-is.
        setPhase('active');
      } else {
        setPhase('blocked');
        setMessage('This exam session is no longer in progress.');
      }
    } catch {
      setPhase('blocked');
      setMessage('This exam session is no longer active or could not be confirmed.');
    }
  }, [sessionId]);

  function handleSubmitted(submittedSession, answeredCount) {
    setSession(submittedSession);
    setSubmittedMeta({ answeredCount, restored: false });
    setPhase('submitted');
  }

  if (phase === 'checking') {
    return (
      <div className="student-page">
        <InterfaceSelector />
        <div className="student-wrap">
          <div className="logo-tile">
            <ShieldAlert size={26} aria-hidden="true" />
          </div>
          <h1>Checking exam access</h1>
          <p className="student-tag inline-status" role="status" aria-live="polite">
            <Loader2 size={16} className="spin" aria-hidden="true" /> Verifying your exam-entry
            identity check…
          </p>
        </div>
      </div>
    );
  }

  if (phase === 'submitted') {
    return (
      <SubmittedScreen
        answeredCount={submittedMeta.answeredCount}
        restored={submittedMeta.restored}
      />
    );
  }

  if (phase === 'active' && sessionId) {
    return (
      <ExamScreen
        sessionId={sessionId}
        examId={examId}
        examItem={examItem}
        onSubmitted={handleSubmitted}
        onSessionEnded={reconcileSession}
      />
    );
  }

  if (phase === 'start_ready' || phase === 'starting') {
    const starting = phase === 'starting';
    return (
      <div className="student-page">
        <InterfaceSelector />
        <div className="student-wrap wide">
          <div className="panel compact liveness-result">
            <div className="liveness-result-icon ok">
              <CheckCircle2 size={30} aria-hidden="true" />
            </div>
            <h3>Ready to start your exam</h3>
            <p className="liveness-result-text">
              Your exam-entry identity verification passed. Starting the session activates the
              camera presence monitor and scheduled identity re-checks.
            </p>
            {startError && (
              <p className="liveness-result-text gate-error" role="alert">
                {startError}
              </p>
            )}
            <div className="liveness-stack-actions">
              <button
                type="button"
                className="btn btn-blue big-btn"
                onClick={() => void handleStart()}
                disabled={starting}
              >
                {starting ? (
                  <>
                    <Loader2 size={16} className="spin" aria-hidden="true" /> Starting exam…
                  </>
                ) : (
                  'Start Exam'
                )}
              </button>
              <Link className="btn btn-outline big-btn" to="/">
                Back to Home
              </Link>
            </div>
          </div>
        </div>
      </div>
    );
  }

  const query = new URLSearchParams();
  if (examId) query.set('examId', examId);
  if (sessionId) query.set('sessionId', sessionId);
  const livenessLink = query.toString()
    ? `/student/liveness?${query.toString()}`
    : '/student/liveness';

  if (phase === 'terminated') {
    return (
      <GateShell title="Exam session terminated" message={message} role="alert">
        <Link className="btn btn-outline big-btn" to="/">
          Back to Home
        </Link>
      </GateShell>
    );
  }

  return (
    <div className="student-page">
      <InterfaceSelector />
      <div className="student-wrap wide">
        <div
          className="panel compact liveness-result"
          role={phase === 'error' ? 'alert' : undefined}
        >
          <div className="liveness-result-icon bad">
            <ShieldAlert size={30} aria-hidden="true" />
          </div>
          <h3>
            {phase === 'error' ? 'Could not verify exam access' : 'Identity verification required'}
          </h3>
          <p className="liveness-result-text">{message}</p>
          <div className="liveness-stack-actions">
            {phase === 'error' ? (
              <button
                type="button"
                className="btn btn-blue big-btn"
                onClick={() => {
                  setPhase('checking');
                  setMessage('');
                  setAttempt((value) => value + 1);
                }}
              >
                <RefreshCw size={16} aria-hidden="true" /> Try Again
              </button>
            ) : (
              <Link className="btn btn-blue big-btn" to={livenessLink}>
                Go to Liveness Verification
              </Link>
            )}
            <Link className="btn btn-outline big-btn" to="/">
              Back to Home
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}

function RecheckIcon({ mode }) {
  if (mode === 'passed') {
    return (
      <div className="liveness-result-icon ok">
        <CheckCircle2 size={30} aria-hidden="true" />
      </div>
    );
  }
  if (mode === 'needs_review' || mode === 'cooldown' || mode === 'unavailable') {
    return (
      <div className="liveness-result-icon warn">
        <AlertTriangle size={30} aria-hidden="true" />
      </div>
    );
  }
  if (mode === 'submitting') {
    return (
      <div className="liveness-result-icon info">
        <Loader2 size={30} className="spin" aria-hidden="true" />
      </div>
    );
  }
  return (
    <div className="liveness-result-icon bad">
      <XCircle size={30} aria-hidden="true" />
    </div>
  );
}

function ExamScreen({ sessionId, examId, examItem, onSubmitted, onSessionEnded }) {
  const [current, setCurrent] = useState(0);
  const [answers, setAnswers] = useState({}); // question index -> option index
  const [secondsLeft, setSecondsLeft] = useState(EXAM_SECONDS);
  const [confirming, setConfirming] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState('');

  const [policy] = useState(() => readRecheckPolicy(import.meta.env));
  const [dueAt, setDueAt] = useState(() => {
    const stored = loadDueFromStorage(sessionId);
    if (stored !== null) return stored;
    const computed = initialDueAt({ sessionId, nowMs: Date.now(), policy });
    saveDueToStorage(sessionId, computed);
    return computed;
  });
  const [clockNow, setClockNow] = useState(() => Date.now());
  const [lastPeriodic, setLastPeriodic] = useState(null);
  const [failedChecks, setFailedChecks] = useState(0);
  const [recheckModal, setRecheckModal] = useState(null);

  const [cameraAttempt, setCameraAttempt] = useState(0);
  const [presenceHud, setPresenceHud] = useState({
    status: 'starting', // starting | active | error
    faceCount: null,
    warning: null,
    error: '',
  });

  const videoRef = useRef(null);
  const streamRef = useRef(null);
  const monitorStopRef = useRef(null);
  const busyRef = useRef(false);
  const modalOpenRef = useRef(false);
  const submittedRef = useRef(false);
  const confirmingRef = useRef(false);
  const retryTimerRef = useRef(null);
  const retryAttemptRef = useRef(0);
  const failedChecksRef = useRef(0);
  const runRecheckRef = useRef(null);

  const phaseInfo = useMemo(() => getRecheckPhase(dueAt, clockNow), [dueAt, clockNow]);

  useEffect(() => {
    const timer = setInterval(() => setClockNow(Date.now()), 500);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    if (submittedRef.current) return undefined;
    const timer = setInterval(() => setSecondsLeft((s) => Math.max(0, s - 1)), 1000);
    return () => clearInterval(timer);
  }, []);

  useEffect(
    () => () => {
      if (retryTimerRef.current !== null) {
        clearTimeout(retryTimerRef.current);
        retryTimerRef.current = null;
      }
      submittedRef.current = true;
    },
    [],
  );

  // Restore latest periodic verification after reload and anchor the schedule
  // to its server verified_at (deterministic jitter keeps the due time stable).
  useEffect(() => {
    let cancelled = false;
    const controller = new AbortController();
    const storedDue = dueAt;
    (async () => {
      try {
        const latest = await getIdentityVerification(sessionId, controller.signal, 'periodic');
        if (cancelled) return;
        setLastPeriodic(latest);
        const nextDue = nextDueAfterVerification({
          sessionId,
          verifiedAtMs: Date.parse(latest.verified_at),
          policy,
        });
        saveDueToStorage(sessionId, nextDue);
        setDueAt(nextDue);
      } catch (err) {
        if (cancelled || controller.signal.aborted) return;
        if (
          err instanceof ApiError &&
          err.status === 404 &&
          /no identity verification/i.test(err.detail || '')
        ) {
          saveDueToStorage(sessionId, storedDue);
          return;
        }
        if (err instanceof ApiError && (err.status === 403 || err.status === 404)) {
          void onSessionEnded();
        }
        // Network/5xx errors keep the local schedule; the re-check flow handles
        // transient failures when the check is due.
      }
    })();
    return () => {
      cancelled = true;
      controller.abort();
    };
    // dueAt is intentionally read only as the initial stored schedule.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId, policy]);

  // M3-07: lazy MediaPipe Face Landmarker presence monitor on the exam camera.
  useEffect(() => {
    let cancelled = false;
    let rafId = null;
    let stream = null;
    let lastDetectPerf = 0;
    let lastVideoTime = -1;
    let lastHudKey = '';
    const machine = new PresenceStateMachine({ sessionId });
    const metrics = { startedAt: performance.now(), frames: 0, detects: 0, faceFrames: 0 };
    if (typeof window !== 'undefined') window.__examPresenceMetrics = metrics;

    const queue = new PresenceEventQueue({
      send: (event) =>
        createPresenceEvent(sessionId, {
          event_type: event.event_type,
          occurred_at: event.occurred_at,
          idempotency_key: event.idempotency_key,
        }),
    });

    const stop = () => {
      if (rafId !== null) {
        cancelAnimationFrame(rafId);
        rafId = null;
      }
      queue.stop();
      if (stream) {
        stopStream(stream);
        stream = null;
      }
      streamRef.current = null;
      if (videoRef.current) videoRef.current.srcObject = null;
      machine.reset();
      if (typeof window !== 'undefined' && window.__examPresenceMetrics === metrics) {
        delete window.__examPresenceMetrics;
      }
    };
    monitorStopRef.current = stop;

    const onForcedLogout = () => {
      cancelled = true;
      stop();
    };
    window.addEventListener(AUTH_LOGOUT_EVENT, onForcedLogout);

    (async () => {
      try {
        if (!navigator.mediaDevices?.getUserMedia) {
          const err = new Error('camera_unsupported');
          err.name = 'UnsupportedError';
          throw err;
        }
        stream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: 'user', width: { ideal: 640 }, height: { ideal: 480 } },
          audio: false,
        });
        if (cancelled) {
          stopStream(stream);
          stream = null;
          return;
        }
        streamRef.current = stream;
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
          await videoRef.current.play().catch(() => {});
        }
      } catch (err) {
        if (cancelled) return;
        stopStream(stream);
        stream = null;
        streamRef.current = null;
        setPresenceHud({
          status: 'error',
          faceCount: null,
          warning: null,
          error: cameraErrorMessage(err),
        });
        return;
      }

      let landmarker;
      try {
        landmarker = await loadFaceLandmarker();
      } catch {
        if (cancelled) return;
        setPresenceHud({
          status: 'error',
          faceCount: null,
          warning: null,
          error: 'Face presence monitor could not load; your exam continues.',
        });
        return;
      }
      if (cancelled) return;

      try {
        if (videoRef.current) await waitForVideoReady(videoRef.current);
      } catch {
        if (cancelled) return;
        setPresenceHud({
          status: 'error',
          faceCount: null,
          warning: null,
          error: 'Camera preview did not become ready; your exam continues.',
        });
        return;
      }
      if (cancelled) return;

      setPresenceHud({ status: 'active', faceCount: null, warning: null, error: '' });

      const loop = () => {
        if (cancelled) return;
        rafId = requestAnimationFrame(loop);
        const video = videoRef.current;
        if (!video || video.readyState < 2 || video.videoWidth === 0) return;
        const nowPerf = performance.now();
        metrics.frames += 1;
        if (nowPerf - lastDetectPerf < DETECTION_INTERVAL_MS) return;
        if (video.currentTime === lastVideoTime) return;
        lastDetectPerf = nowPerf;
        lastVideoTime = video.currentTime;

        let result;
        try {
          result = landmarker.detectForVideo(video, nowPerf);
        } catch {
          if (cancelled) return;
          setPresenceHud((prev) => ({
            ...prev,
            status: 'error',
            error: 'The on-device face monitor stopped unexpectedly; your exam continues.',
          }));
          cancelled = true;
          if (rafId !== null) {
            cancelAnimationFrame(rafId);
            rafId = null;
          }
          return;
        }
        metrics.detects += 1;
        const faceCount = result?.faceLandmarks?.length ?? 0;
        if (faceCount === 1) metrics.faceFrames += 1;
        metrics.lastFaceCount = faceCount;
        const nowMs = Date.now();
        const outcome = machine.update(faceCount, nowMs);
        metrics.lastWarning = outcome.warning;
        const hudKey = `${outcome.faceCount}|${outcome.state}|${outcome.warning ?? ''}`;
        if (hudKey !== lastHudKey) {
          lastHudKey = hudKey;
          setPresenceHud((prev) => ({
            ...prev,
            status: 'active',
            faceCount: outcome.faceCount,
            warning: outcome.warning,
            error: '',
          }));
        }
        for (const event of outcome.events) {
          void queue.enqueue(event);
        }
      };
      rafId = requestAnimationFrame(loop);
    })();

    return () => {
      cancelled = true;
      window.removeEventListener(AUTH_LOGOUT_EVENT, onForcedLogout);
      stop();
      if (monitorStopRef.current === stop) monitorStopRef.current = null;
      void closeFaceLandmarker();
    };
  }, [sessionId, cameraAttempt]);

  const openModal = useCallback((modal) => {
    modalOpenRef.current = true;
    setRecheckModal(modal);
  }, []);

  const closeRecheckModal = useCallback(() => {
    modalOpenRef.current = false;
    setRecheckModal(null);
  }, []);

  const runRecheck = useCallback(async () => {
    if (busyRef.current || submittedRef.current) return;
    busyRef.current = true;
    if (retryTimerRef.current !== null) {
      clearTimeout(retryTimerRef.current);
      retryTimerRef.current = null;
    }
    openModal({
      mode: 'submitting',
      title: 'Identity re-check',
      message: 'Capturing a frame and checking your identity…',
    });
    try {
      const video = videoRef.current;
      if (!video || video.readyState < 2 || video.videoWidth === 0) {
        const nextDue = Date.now() + retryBackoffMs(0);
        saveDueToStorage(sessionId, nextDue);
        setDueAt(nextDue);
        openModal({
          mode: 'camera_error',
          title: 'Camera not available',
          message:
            'Your camera is not ready. Restore camera access and try the identity check again, or continue the exam.',
          canRetry: false,
          canContinue: true,
        });
        return;
      }

      let blob;
      try {
        blob = await captureFrameBlob(video);
      } catch {
        const nextDue = Date.now() + retryBackoffMs(0);
        saveDueToStorage(sessionId, nextDue);
        setDueAt(nextDue);
        openModal({
          mode: 'camera_error',
          title: 'Could not capture a frame',
          message: 'The camera frame could not be captured. Please try again.',
          canRetry: false,
          canContinue: true,
        });
        return;
      }

      let result;
      try {
        result = await submitPeriodicReverification(sessionId, blob, 'recheck.jpg');
      } catch (err) {
        await handleRecheckError(err);
        return;
      }

      retryAttemptRef.current = 0;
      setLastPeriodic(result);
      const nextDue = nextDueAfterVerification({
        sessionId,
        verifiedAtMs: Date.parse(result.verified_at),
        policy,
      });
      saveDueToStorage(sessionId, nextDue);
      setDueAt(nextDue);

      if (result.status === 'passed') {
        failedChecksRef.current = 0;
        setFailedChecks(0);
        openModal({
          mode: 'passed',
          title: 'Identity confirmed',
          message: 'Your identity check passed. You can continue your exam.',
          canContinue: true,
        });
      } else if (result.status === 'needs_review') {
        openModal({
          mode: 'needs_review',
          title: 'Identity check needs review',
          message:
            'We could not confidently confirm your identity. Your exam continues; your proctor will review this check.',
          canContinue: true,
        });
      } else {
        failedChecksRef.current += 1;
        const count = failedChecksRef.current;
        setFailedChecks(count);
        openModal({
          mode: 'failed',
          title: 'Identity check failed',
          message:
            'This identity check did not match your enrolled face. Your exam is still active — retry the check or contact your proctor.',
          failedCount: count,
          canRetry: true,
          canContinue: true,
        });
      }
    } finally {
      busyRef.current = false;
    }

    async function handleRecheckError(err) {
      if (err instanceof ApiError && err.status === 401) {
        // The API client emits the logout event; the screen unmounts cleanly.
        openModal({
          mode: 'session_inactive',
          title: 'Session expired',
          message: 'Your sign-in expired. Please sign in again to continue.',
          canContinue: false,
        });
        return;
      }
      if (err instanceof ApiError && err.status === 409 && /cooldown/i.test(err.detail || '')) {
        const seconds = parseRetryAfterSeconds(err.detail);
        const retryUntil = Date.now() + seconds * 1000;
        saveDueToStorage(sessionId, retryUntil);
        setDueAt(retryUntil);
        openModal({
          mode: 'cooldown',
          title: 'Please wait before retrying',
          message: 'A recent identity check is still in its cooldown window.',
          detail: err.detail,
          retryUntil,
          canRetry: true,
          canContinue: true,
        });
        return;
      }
      if (
        err instanceof ApiError &&
        (err.status === 403 ||
          err.status === 404 ||
          (err.status === 409 && /not in progress|closed|terminated/i.test(err.detail || '')))
      ) {
        submittedRef.current = true;
        monitorStopRef.current?.();
        await onSessionEnded();
        return;
      }
      if (err instanceof ApiError && [400, 413, 415, 422].includes(err.status)) {
        const nextDue = Date.now() + retryBackoffMs(0);
        saveDueToStorage(sessionId, nextDue);
        setDueAt(nextDue);
        const title =
          err.status === 422 ? 'Face not detected clearly' : 'Frame could not be processed';
        openModal({
          mode: 'retryable_error',
          title,
          message: `${err.detail || 'The frame could not be processed.'} Make sure exactly one face is clearly visible, then try again.`,
          detail: err.detail,
          canRetry: true,
          canContinue: true,
        });
        return;
      }
      if (
        (err instanceof ApiError && err.status >= 500) ||
        err instanceof ApiUnreachableError ||
        (err instanceof ApiError && err.status === 409)
      ) {
        const attempt = retryAttemptRef.current;
        retryAttemptRef.current = attempt + 1;
        const delay = retryBackoffMs(attempt);
        const retryAt = Date.now() + delay;
        saveDueToStorage(sessionId, retryAt);
        setDueAt(retryAt);
        if (retryTimerRef.current !== null) clearTimeout(retryTimerRef.current);
        retryTimerRef.current = setTimeout(() => {
          retryTimerRef.current = null;
          if (submittedRef.current || confirmingRef.current) return;
          void runRecheckRef.current?.();
        }, delay);
        openModal({
          mode: 'unavailable',
          title:
            err instanceof ApiUnreachableError
              ? 'Connection problem'
              : 'Verification service unavailable',
          message:
            err instanceof ApiUnreachableError
              ? err.message
              : err.detail || 'Identity verification is temporarily unavailable.',
          detail: `Your exam continues. We will retry automatically in ${Math.round(delay / 1000)}s.`,
          retryAt,
          canRetry: true,
          canContinue: true,
        });
        return;
      }
      const nextDue = Date.now() + retryBackoffMs(0);
      saveDueToStorage(sessionId, nextDue);
      setDueAt(nextDue);
      openModal({
        mode: 'retryable_error',
        title: 'Identity check failed',
        message: describeError(err),
        canRetry: true,
        canContinue: true,
      });
    }
  }, [sessionId, policy, openModal, onSessionEnded]);

  useEffect(() => {
    runRecheckRef.current = runRecheck;
  }, [runRecheck]);

  // Scheduler: the pre-check notice starts 10 s before due; at due time the
  // frame capture/submit starts unless a dialog or request is already active.
  const phase = phaseInfo.phase;
  useEffect(() => {
    if (phase !== 'due' || confirming) return undefined;
    if (busyRef.current || modalOpenRef.current || submittedRef.current) return undefined;
    const timer = setTimeout(() => {
      if (busyRef.current || modalOpenRef.current || submittedRef.current) return;
      void runRecheckRef.current?.();
    }, 0);
    return () => clearTimeout(timer);
  }, [phase, dueAt, confirming]);

  async function confirmSubmit() {
    if (submitting) return;
    setSubmitting(true);
    setSubmitError('');
    try {
      const submittedSession = await submitExamSession(sessionId);
      submittedRef.current = true;
      confirmingRef.current = false;
      monitorStopRef.current?.();
      onSubmitted(submittedSession, Object.keys(answers).length);
    } catch (err) {
      setSubmitting(false);
      if (err instanceof ApiError && err.status === 409) {
        submittedRef.current = true;
        confirmingRef.current = false;
        monitorStopRef.current?.();
        await onSessionEnded();
        return;
      }
      setSubmitError(
        err instanceof ApiError || err instanceof ApiUnreachableError
          ? err.detail || err.message || 'Could not submit the exam.'
          : 'Could not submit the exam. Please try again.',
      );
    }
  }

  const answeredCount = Object.keys(answers).length;
  const unanswered = questions.length - answeredCount;
  const q = questions[current];

  const modalSecondsLeft =
    recheckModal?.retryUntil != null
      ? Math.max(0, Math.ceil((recheckModal.retryUntil - clockNow) / 1000))
      : recheckModal?.retryAt != null
        ? Math.max(0, Math.ceil((recheckModal.retryAt - clockNow) / 1000))
        : 0;

  const nextCheckLabel =
    phaseInfo.phase === 'due'
      ? 'Due now'
      : phaseInfo.phase === 'notice'
        ? `00:${String(phaseInfo.noticeCountdownSeconds).padStart(2, '0')}`
        : formatShortClock(phaseInfo.msUntilDue / 1000);

  const showNotice = phaseInfo.phase === 'notice' && !recheckModal && !confirming;

  return (
    <div style={{ background: 'var(--page)', minHeight: '100vh' }}>
      <InterfaceSelector />

      <header className="exam-bar">
        <div>
          <strong>{examItem?.title || 'Exam'}</strong>
          <small>
            {examItem?.course_code || 'Exam'}
            {examItem?.exam_code ? ` · ${examItem.exam_code}` : ''}
          </small>
        </div>
        <div className="exam-right">
          <span className="exam-status-pill" title="Server-authoritative session status">
            <span className="status-dot" /> In progress
          </span>
          <span className="monitoring">Monitoring Active</span>
          <span className="timer">{formatTime(secondsLeft)}</span>
          <button
            className="btn btn-red btn-small"
            onClick={() => {
              confirmingRef.current = true;
              setSubmitError('');
              setConfirming(true);
            }}
            disabled={submitting}
          >
            Submit Exam
          </button>
        </div>
      </header>

      {presenceHud.warning === 'face_absent' && (
        <div className="warning-strip" role="alert">
          <AlertTriangle size={14} aria-hidden="true" /> Face not visible — please return to the
          camera.
        </div>
      )}
      {presenceHud.warning === 'multiple_faces' && (
        <div className="warning-strip" role="alert">
          <AlertTriangle size={14} aria-hidden="true" /> Multiple faces detected — only the exam
          candidate should be visible.
        </div>
      )}
      {presenceHud.status === 'error' && presenceHud.error && (
        <div className="notice-strip" role="status">
          {presenceHud.error}
        </div>
      )}
      {showNotice && (
        <div className="notice-strip" role="status" aria-live="polite">
          <Clock size={14} aria-hidden="true" /> Identity re-check in{' '}
          {phaseInfo.noticeCountdownSeconds}s — please face the camera.
        </div>
      )}

      <div className="exam-body">
        <main className="exam-main">
          <div className="exam-meta">
            <span>
              Question {current + 1} of {questions.length}
            </span>
            <span>
              {answeredCount} answered · {unanswered} remaining
            </span>
          </div>
          <div className="progress">
            <i style={{ width: `${((current + 1) / questions.length) * 100}%` }} />
          </div>

          <span className="q-tag">QUESTION {current + 1}</span>
          <h2>{q.text}</h2>

          {q.options.map((text, i) => (
            <button
              key={text}
              className={`option ${answers[current] === i ? 'picked' : ''}`}
              onClick={() => setAnswers({ ...answers, [current]: i })}
            >
              <b>{LETTERS[i]}</b>
              {text}
            </button>
          ))}

          <div className="exam-nav">
            <button
              className="btn btn-outline"
              disabled={current === 0}
              onClick={() => setCurrent(current - 1)}
            >
              <ChevronLeft size={15} /> Previous
            </button>
            <button
              className="btn btn-blue"
              disabled={current === questions.length - 1}
              onClick={() => setCurrent(current + 1)}
            >
              Next Question <ChevronRight size={15} />
            </button>
          </div>
        </main>

        <aside className="exam-side">
          <p className="side-title">MONITORING</p>
          <video
            ref={videoRef}
            className={`presence-preview ${presenceHud.status === 'active' ? '' : 'inactive'}`}
            muted
            playsInline
            autoPlay
            aria-label="Camera preview for face presence monitoring"
          />
          <div className="monitor-row">
            <span>
              <Camera size={14} /> Camera
            </span>
            <b className={presenceHud.status === 'active' ? 'ok' : 'warn'}>
              {presenceHud.status === 'active' ? 'Active' : 'Starting…'}
            </b>
          </div>
          <div className="monitor-row">
            <span>
              <Activity size={14} /> Presence
            </span>
            <b
              className={
                presenceHud.faceCount === 1 ? 'ok' : presenceHud.faceCount === null ? '' : 'bad'
              }
            >
              {presenceHud.faceCount === null
                ? '—'
                : presenceHud.faceCount === 0
                  ? 'No face'
                  : presenceHud.faceCount === 1
                    ? 'Face detected'
                    : `${presenceHud.faceCount} faces`}
            </b>
          </div>
          <div className="monitor-row">
            <span>
              <Mic size={14} /> Microphone
            </span>
            <b>Active</b>
          </div>
          <div className="monitor-row">
            <span>
              <Activity size={14} /> AI Proctoring
            </span>
            <b>Active</b>
          </div>
          {presenceHud.status === 'error' && (
            <button
              type="button"
              className="btn btn-outline btn-small side-retry"
              onClick={() => setCameraAttempt((value) => value + 1)}
            >
              <RefreshCw size={12} aria-hidden="true" /> Retry camera
            </button>
          )}

          <p className="side-title" style={{ marginTop: 26 }}>
            IDENTITY RE-CHECK
          </p>
          {lastPeriodic && (
            <div className="monitor-row">
              <span>Last check</span>
              <b className={statusClass(lastPeriodic.status)}>{statusLabel(lastPeriodic.status)}</b>
            </div>
          )}
          <div className="monitor-row">
            <span>
              <Clock size={14} /> Next check
            </span>
            <b className={phaseInfo.phase === 'due' ? 'warn' : ''}>{nextCheckLabel}</b>
          </div>
          {failedChecks > 0 && (
            <p className="side-note" role="status">
              Failed checks this session: {failedChecks}
            </p>
          )}
          <button
            type="button"
            className="btn btn-outline btn-small recheck-now"
            onClick={() => void runRecheck()}
            disabled={recheckModal?.mode === 'submitting'}
          >
            Verify identity now
          </button>

          <p className="side-title" style={{ marginTop: 26 }}>
            QUESTIONS
          </p>
          <div className="q-grid">
            {questions.map((_, i) => (
              <button
                key={i}
                aria-label={`Question ${i + 1}`}
                className={i === current ? 'current' : answers[i] !== undefined ? 'answered' : ''}
                onClick={() => setCurrent(i)}
              >
                {i + 1}
              </button>
            ))}
          </div>
          <div className="legend">
            <span>
              <i /> Current
            </span>
            <span>
              <i className="green" /> Answered
            </span>
          </div>
        </aside>
      </div>

      {recheckModal && (
        <div className="confirm-overlay">
          <div
            className="confirm-box recheck-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="recheck-title"
            aria-describedby="recheck-desc"
          >
            <RecheckIcon mode={recheckModal.mode} />
            <h3 id="recheck-title">{recheckModal.title}</h3>
            <p id="recheck-desc">{recheckModal.message}</p>
            {recheckModal.detail && recheckModal.detail !== recheckModal.message && (
              <p className="recheck-detail">{recheckModal.detail}</p>
            )}
            {recheckModal.mode === 'failed' && (
              <p className="recheck-detail" role="status">
                Failed checks this session: {recheckModal.failedCount}
              </p>
            )}
            {recheckModal.mode === 'submitting' && (
              <p className="inline-status recheck-working" role="status">
                <Loader2 size={15} className="spin" aria-hidden="true" /> Checking your identity…
              </p>
            )}
            {recheckModal.mode === 'cooldown' && (
              <p className="recheck-countdown" role="status" aria-live="polite">
                {modalSecondsLeft > 0
                  ? `Retry available in ${modalSecondsLeft}s.`
                  : 'You can retry now.'}
              </p>
            )}
            {recheckModal.mode === 'unavailable' && modalSecondsLeft > 0 && (
              <p className="recheck-countdown" role="status" aria-live="polite">
                Automatic retry in {modalSecondsLeft}s.
              </p>
            )}
            {recheckModal.canRetry && recheckModal.mode !== 'submitting' && (
              <div className="confirm-actions recheck-actions">
                {recheckModal.mode === 'camera_error' ? (
                  <button
                    type="button"
                    className="btn btn-blue"
                    onClick={() => {
                      setCameraAttempt((value) => value + 1);
                      closeRecheckModal();
                    }}
                  >
                    Retry camera
                  </button>
                ) : (
                  <button
                    type="button"
                    className="btn btn-blue"
                    disabled={recheckModal.mode === 'cooldown' && modalSecondsLeft > 0}
                    onClick={() => void runRecheck()}
                  >
                    {recheckModal.mode === 'cooldown' && modalSecondsLeft > 0
                      ? `Retry in ${modalSecondsLeft}s`
                      : 'Retry now'}
                  </button>
                )}
                {recheckModal.canContinue && (
                  <button type="button" className="btn btn-outline" onClick={closeRecheckModal}>
                    Continue exam
                  </button>
                )}
              </div>
            )}
            {!recheckModal.canRetry && recheckModal.canContinue && (
              <div className="confirm-actions recheck-actions">
                <button type="button" className="btn btn-blue" onClick={closeRecheckModal}>
                  Continue exam
                </button>
              </div>
            )}
          </div>
        </div>
      )}

      {confirming && (
        <div
          className="confirm-overlay"
          role="dialog"
          aria-modal="true"
          aria-labelledby="submit-title"
        >
          <div className="confirm-box">
            <h3 id="submit-title">Submit Exam?</h3>
            <p>Please review your progress before submitting.</p>
            <div className="count-pair">
              <div className="answered-box">
                <b>{answeredCount}</b>Answered
              </div>
              <div className="left-box">
                <b>{unanswered}</b>Unanswered
              </div>
            </div>
            <p>
              Time remaining: <span className="mono">{formatTime(secondsLeft)}</span>
            </p>
            {submitError && (
              <p className="gate-error" role="alert">
                {submitError}
              </p>
            )}
            <div className="confirm-actions">
              <button
                className="btn btn-outline"
                onClick={() => {
                  if (submitting) return;
                  confirmingRef.current = false;
                  setSubmitError('');
                  setConfirming(false);
                }}
                disabled={submitting}
              >
                Cancel
              </button>
              <button
                className="btn btn-red"
                onClick={() => void confirmSubmit()}
                disabled={submitting}
              >
                {submitting ? (
                  <>
                    <Loader2 size={14} className="spin" aria-hidden="true" /> Submitting…
                  </>
                ) : (
                  'Submit Exam'
                )}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
