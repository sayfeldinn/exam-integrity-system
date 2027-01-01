import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowRight,
  Camera,
  Check,
  CheckCircle2,
  Clock,
  Info,
  Loader2,
  LogOut,
  RefreshCw,
  ScanFace,
  ShieldAlert,
  XCircle,
} from 'lucide-react';

import InterfaceSelector from '../../components/InterfaceSelector.jsx';
import Steps from '../../components/Steps.jsx';
import { useAuth } from '../../auth/context.js';
import {
  ApiError,
  ApiUnreachableError,
  createExamSession,
  createLivenessChallenge,
  getIdentityVerification,
  getMyExams,
  submitIdentityVerification,
} from '../../lib/api.js';
import { actionLabel, buildProof, LivenessTracker } from '../../liveness/engine.js';
import { closeFaceLandmarker, loadFaceLandmarker } from '../../liveness/mediapipe.js';

// Throttle detection to at most ~25 FPS; the NFR-2 target is >= 15 FPS and the
// server accepts measured processing FPS in [10, 120]. Software/CPU inference
// naturally lands below this ceiling on slower machines.
const FRAME_INTERVAL_MS = 1000 / 25;
const ACTION_TIMEOUT_MS = 10000;
const TTL_MARGIN_MS = 250;

const EMPTY_HUD = {
  faceCount: 0,
  actionIndex: 0,
  total: 0,
  currentAction: null,
  secondsLeft: Math.ceil(ACTION_TIMEOUT_MS / 1000),
  timedOut: false,
};

function isNoVerification(err) {
  return (
    err instanceof ApiError &&
    err.status === 404 &&
    /no identity verification/i.test(err.detail || '')
  );
}

function cameraErrorMessage(err) {
  switch (err?.name) {
    case 'UnsupportedError':
      return 'Camera access is not available in this browser or context (HTTPS/localhost required).';
    case 'NotAllowedError':
    case 'SecurityError':
      return 'Camera permission was denied. Allow camera access in your browser settings, then try again.';
    case 'NotFoundError':
    case 'DevicesNotFoundError':
      return 'No camera was found on this device. Connect a webcam and try again.';
    case 'NotReadableError':
    case 'TrackStartError':
      return 'The camera is already in use by another application. Close it and try again.';
    case 'OverconstrainedError':
      return 'The camera does not support the requested video settings. Try another camera.';
    default:
      return 'Could not start the camera. Check browser permissions and try again.';
  }
}

function sessionStatusLabel(status) {
  switch (status) {
    case 'waiting':
      return 'Not started';
    case 'active':
      return 'In progress';
    case 'submitted':
      return 'Submitted';
    case 'terminated':
      return 'Terminated';
    default:
      return 'No session yet';
  }
}

function formatExamDate(iso) {
  if (!iso) return '';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
}

function describeError(err) {
  if (err instanceof ApiUnreachableError) return err.message;
  if (err instanceof ApiError) return err.detail;
  return 'Something went wrong. Please try again.';
}

function classifySessionError(err, retryAction) {
  if (err instanceof ApiUnreachableError) {
    return {
      kind: 'unavailable',
      title: 'Connection problem',
      message: err.message,
      action: retryAction,
    };
  }
  if (err instanceof ApiError) {
    if (err.status === 409) {
      return {
        kind: 'blocked',
        title: 'Exam session closed',
        message: err.detail || 'This exam session is already closed and cannot be started.',
        action: 'none',
      };
    }
    if (err.status === 403) {
      return {
        kind: 'blocked',
        title: 'Not authorized',
        message: err.detail || 'You may not access this exam session.',
        action: 'none',
      };
    }
    if (err.status === 404) {
      return {
        kind: 'blocked',
        title: 'Not found',
        message: err.detail || 'The exam session could not be found.',
        action: 'none',
      };
    }
    if (err.status === 503) {
      return {
        kind: 'unavailable',
        title: 'Service unavailable',
        message: err.detail || 'The service is temporarily unavailable. Please try again.',
        action: retryAction,
      };
    }
    return {
      kind: 'error',
      title: 'Request failed',
      message: err.detail || 'The request could not be completed. Please try again.',
      action: retryAction,
    };
  }
  return {
    kind: 'error',
    title: 'Request failed',
    message: 'Something went wrong. Please try again.',
    action: retryAction,
  };
}

function mapSubmitError(err) {
  if (err instanceof ApiUnreachableError) {
    return {
      kind: 'unavailable',
      title: 'Connection problem',
      message: 'Could not reach the verification service. Check your connection and try again.',
      action: 'check',
    };
  }
  if (err instanceof ApiError) {
    if (err.status === 503) {
      return {
        kind: 'unavailable',
        title: 'Verification service unavailable',
        message:
          'Face verification is temporarily unavailable. Your challenge has not been used — please try again.',
        action: 'check',
      };
    }
    if (err.status === 410) {
      return {
        kind: 'expired',
        title: 'Challenge expired',
        message:
          'Your liveness challenge expired before it could be verified. Request a new challenge and try again.',
        action: 'check',
      };
    }
    if (err.status === 409) {
      if (/face reference/i.test(err.detail || '')) {
        return {
          kind: 'enroll',
          title: 'Face enrollment required',
          message:
            'You do not have an active face enrollment. Enroll your face first, then return to the liveness check.',
          action: 'enroll',
        };
      }
      if (/superseded|consumed/i.test(err.detail || '')) {
        return {
          kind: 'expired',
          title: 'Challenge no longer valid',
          message:
            'This liveness challenge is no longer valid. Request a new challenge and try again.',
          action: 'check',
        };
      }
      if (/closed/i.test(err.detail || '')) {
        return {
          kind: 'blocked',
          title: 'Exam session closed',
          message: err.detail || 'This exam session is already closed.',
          action: 'none',
        };
      }
      return {
        kind: 'error',
        title: 'Verification could not be completed',
        message: err.detail || 'Please try again.',
        action: 'check',
      };
    }
    if (err.status === 422) {
      return {
        kind: 'error',
        title: 'Verification could not be completed',
        message: `${err.detail}. Make sure exactly one face is clearly visible, then try again.`,
        action: 'check',
      };
    }
    if (err.status === 400) {
      return {
        kind: 'error',
        title: 'Frame could not be processed',
        message: 'The captured frame could not be processed. Try again in a well-lit room.',
        action: 'check',
      };
    }
    if (err.status === 413) {
      return {
        kind: 'error',
        title: 'Frame too large',
        message: 'The captured frame was too large. Please try again.',
        action: 'check',
      };
    }
    if (err.status === 415) {
      return {
        kind: 'error',
        title: 'Unsupported image',
        message: 'The captured frame format is not supported. Please try again.',
        action: 'check',
      };
    }
    if (err.status === 403) {
      return {
        kind: 'blocked',
        title: 'Not authorized',
        message: err.detail || 'You are not authorized to verify this session.',
        action: 'none',
      };
    }
    if (err.status === 404) {
      return {
        kind: 'blocked',
        title: 'Session not found',
        message: err.detail || 'The exam session could not be found.',
        action: 'none',
      };
    }
    return {
      kind: 'error',
      title: 'Verification failed',
      message: err.detail || 'Please try again.',
      action: 'check',
    };
  }
  return {
    kind: 'error',
    title: 'Verification failed',
    message: 'Something went wrong while verifying your identity. Please try again.',
    action: 'check',
  };
}

function stopStream(stream) {
  if (!stream) return;
  stream.getTracks().forEach((track) => track.stop());
}

// Update the address bar without a router navigation: the page manages its
// own state machine, and a router location change would remount/re-run boot.
function replaceLivenessUrl(params) {
  const query = params?.toString() ?? '';
  const next = query ? `/student/liveness?${query}` : '/student/liveness';
  window.history.replaceState(window.history.state, '', next);
}

function readInitialQuery() {
  const params = new URLSearchParams(window.location.search);
  return { examId: params.get('examId'), sessionId: params.get('sessionId') };
}

function unsupportedCameraError() {
  const err = new Error('camera_unsupported');
  err.name = 'UnsupportedError';
  return err;
}

async function openCamera() {
  if (!navigator.mediaDevices?.getUserMedia) throw unsupportedCameraError();
  return navigator.mediaDevices.getUserMedia({
    video: { facingMode: 'user', width: { ideal: 640 }, height: { ideal: 480 } },
    audio: false,
  });
}

async function waitForVideoElement(videoRef, isCurrent) {
  for (let i = 0; i < 100; i += 1) {
    if (!isCurrent()) return null;
    if (videoRef.current) return videoRef.current;
    await new Promise((resolve) => setTimeout(resolve, 20));
  }
  return null;
}

async function waitForVideoReady(video, timeoutMs = 7000) {
  const started = performance.now();
  while (performance.now() - started < timeoutMs) {
    if (video.readyState >= 2 && video.videoWidth > 0) return;
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
  throw new Error('camera_ready_timeout');
}

function captureFrameBlob(video) {
  const width = video.videoWidth || 640;
  const height = video.videoHeight || 480;
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  const context = canvas.getContext('2d');
  if (!context) return Promise.reject(new Error('canvas_unavailable'));
  context.drawImage(video, 0, 0, width, height);
  return new Promise((resolve, reject) => {
    canvas.toBlob(
      (blob) => {
        if (blob) resolve(blob);
        else reject(new Error('frame_capture_failed'));
      },
      'image/jpeg',
      0.9,
    );
  });
}

async function loadInitialState({ examId, sessionId }) {
  let exams = [];
  let examsError = '';
  try {
    exams = (await getMyExams()).items;
  } catch (err) {
    examsError = describeError(err);
  }

  let activeSessionId = sessionId || null;
  let activeExamId = examId || null;
  let verification = null;
  let sessionError = null;
  let createdSessionId = null;

  if (sessionId) {
    try {
      verification = await getIdentityVerification(sessionId);
    } catch (err) {
      if (!isNoVerification(err)) sessionError = err;
    }
  } else if (examId) {
    try {
      const session = await createExamSession(examId);
      createdSessionId = session.id;
      activeSessionId = session.id;
      activeExamId = session.exam_id ?? examId;
      try {
        verification = await getIdentityVerification(session.id);
      } catch (err) {
        if (!isNoVerification(err)) sessionError = err;
      }
    } catch (err) {
      sessionError = err;
    }
  }

  if (!activeExamId && sessionId) {
    const matched = exams.find((exam) => exam.session_id === sessionId);
    if (matched) activeExamId = matched.exam_id;
  }

  return {
    exams,
    examsError,
    activeSessionId,
    activeExamId,
    verification,
    sessionError,
    createdSessionId,
  };
}

function LivenessResultIcon({ status }) {
  if (status === 'passed') {
    return (
      <div className="liveness-result-icon ok">
        <CheckCircle2 size={30} aria-hidden="true" />
      </div>
    );
  }
  if (status === 'needs_review') {
    return (
      <div className="liveness-result-icon warn">
        <AlertTriangle size={30} aria-hidden="true" />
      </div>
    );
  }
  return (
    <div className="liveness-result-icon bad">
      <XCircle size={30} aria-hidden="true" />
    </div>
  );
}

function StoppedIcon({ kind }) {
  if (kind === 'enroll') {
    return (
      <div className="liveness-result-icon info">
        <ScanFace size={30} aria-hidden="true" />
      </div>
    );
  }
  if (kind === 'expired') {
    return (
      <div className="liveness-result-icon warn">
        <Clock size={30} aria-hidden="true" />
      </div>
    );
  }
  if (kind === 'blocked') {
    return (
      <div className="liveness-result-icon bad">
        <ShieldAlert size={30} aria-hidden="true" />
      </div>
    );
  }
  return (
    <div className="liveness-result-icon warn">
      <AlertTriangle size={30} aria-hidden="true" />
    </div>
  );
}

export default function Liveness() {
  const navigate = useNavigate();
  const { user, logout } = useAuth();
  const initialQueryRef = useRef(readInitialQuery());

  const videoRef = useRef(null);
  const streamRef = useRef(null);
  const captureRef = useRef(null);
  const loopRef = useRef({ rafId: null });
  const runIdRef = useRef(0);

  // boot | select | ready | starting | capturing | submitting
  // passed | needs_review | failed | stopped
  const [phase, setPhase] = useState('boot');
  const [busyLabel, setBusyLabel] = useState('');
  const [exams, setExams] = useState([]);
  const [examsError, setExamsError] = useState('');
  const [selectedExamId, setSelectedExamId] = useState(initialQueryRef.current.examId ?? '');
  const [activeSessionId, setActiveSessionId] = useState(initialQueryRef.current.sessionId ?? null);
  const [activeExamId, setActiveExamId] = useState(initialQueryRef.current.examId ?? null);
  const [verification, setVerification] = useState(null);
  const [retryInfo, setRetryInfo] = useState(null);
  const [challenge, setChallenge] = useState(null);
  const [hud, setHud] = useState(EMPTY_HUD);

  const activeExam = useMemo(
    () =>
      exams.find((exam) => exam.exam_id === activeExamId) ??
      exams.find((exam) => exam.session_id === activeSessionId) ??
      null,
    [exams, activeExamId, activeSessionId],
  );

  const applyInitialState = useCallback((data) => {
    setExams(data.exams);
    setExamsError(data.examsError);
    setActiveSessionId(data.activeSessionId);
    setActiveExamId(data.activeExamId ?? null);
    setSelectedExamId(data.activeExamId ?? '');
    if (data.createdSessionId) {
      const params = new URLSearchParams({ sessionId: data.activeSessionId });
      if (data.activeExamId) params.set('examId', data.activeExamId);
      replaceLivenessUrl(params);
    }
    if (data.activeSessionId) {
      if (data.sessionError) {
        setRetryInfo(classifySessionError(data.sessionError, 'reload_status'));
        setPhase('stopped');
        return;
      }
      if (data.verification) {
        setVerification(data.verification);
        setPhase(data.verification.status);
        return;
      }
      setPhase('ready');
      return;
    }
    setPhase('select');
  }, []);

  useEffect(() => {
    const loop = loopRef.current;
    let cancelled = false;
    (async () => {
      const data = await loadInitialState(initialQueryRef.current);
      if (cancelled) return;
      applyInitialState(data);
    })();

    return () => {
      cancelled = true;
      runIdRef.current += 1;
      if (loop.rafId != null) {
        cancelAnimationFrame(loop.rafId);
        loop.rafId = null;
      }
      if (captureRef.current) {
        captureRef.current.stopped = true;
        captureRef.current = null;
      }
      stopStream(streamRef.current);
      streamRef.current = null;
      void closeFaceLandmarker();
    };
  }, [applyInitialState]);

  function stopActiveCapture() {
    if (loopRef.current.rafId != null) {
      cancelAnimationFrame(loopRef.current.rafId);
      loopRef.current.rafId = null;
    }
    if (captureRef.current) {
      captureRef.current.stopped = true;
      captureRef.current = null;
    }
  }

  function stopCamera() {
    stopActiveCapture();
    const stream = streamRef.current;
    streamRef.current = null;
    stopStream(stream);
    if (videoRef.current) videoRef.current.srcObject = null;
  }

  async function retryInitialLoad() {
    const runId = ++runIdRef.current;
    stopCamera();
    setBusyLabel('Loading your exams…');
    setPhase('boot');
    const data = await loadInitialState(initialQueryRef.current);
    if (runId !== runIdRef.current) return;
    applyInitialState(data);
  }

  async function beginSelectedExam() {
    if (!selectedExamId) return;
    const runId = ++runIdRef.current;
    stopCamera();
    setRetryInfo(null);
    setVerification(null);
    setChallenge(null);
    setHud(EMPTY_HUD);
    setBusyLabel('Preparing your exam session…');
    setPhase('boot');
    setActiveExamId(selectedExamId);
    try {
      const session = await createExamSession(selectedExamId);
      if (runId !== runIdRef.current) return;
      setActiveSessionId(session.id);
      setActiveExamId(session.exam_id ?? selectedExamId);
      const params = new URLSearchParams({ sessionId: session.id });
      params.set('examId', session.exam_id ?? selectedExamId);
      replaceLivenessUrl(params);
      let latest = null;
      try {
        latest = await getIdentityVerification(session.id);
      } catch (err) {
        if (!isNoVerification(err)) {
          if (runId !== runIdRef.current) return;
          setRetryInfo(classifySessionError(err, 'reload_status'));
          setPhase('stopped');
          return;
        }
      }
      if (runId !== runIdRef.current) return;
      if (latest) {
        setVerification(latest);
        setPhase(latest.status);
      } else {
        setVerification(null);
        setPhase('ready');
      }
    } catch (err) {
      if (runId !== runIdRef.current) return;
      setRetryInfo(classifySessionError(err, 'bootstrap'));
      setPhase('stopped');
    }
  }

  async function retryVerificationStatus() {
    if (!activeSessionId) {
      await retryInitialLoad();
      return;
    }
    const runId = ++runIdRef.current;
    stopCamera();
    setRetryInfo(null);
    setBusyLabel('Checking verification status…');
    setPhase('boot');
    try {
      const latest = await getIdentityVerification(activeSessionId);
      if (runId !== runIdRef.current) return;
      setVerification(latest);
      setPhase(latest.status);
    } catch (err) {
      if (runId !== runIdRef.current) return;
      if (isNoVerification(err)) {
        setVerification(null);
        setPhase('ready');
        return;
      }
      setRetryInfo(classifySessionError(err, 'reload_status'));
      setPhase('stopped');
    }
  }

  function enterStopped(info, runId) {
    if (runId !== runIdRef.current) return;
    stopCamera();
    setRetryInfo(info);
    setPhase('stopped');
  }

  function failCapture(capture, title, message) {
    enterStopped({ kind: 'error', title, message, action: 'check' }, capture.runId);
  }

  function updateHud(capture, values) {
    const total = capture.tracker.actions.length;
    const key = [
      values.faceCount,
      values.actionIndex,
      values.currentAction ?? '',
      values.secondsLeft,
      values.timedOut ? 1 : 0,
    ].join('|');
    if (key === capture.lastHudKey) return;
    capture.lastHudKey = key;
    setHud({ ...values, total });
  }

  async function finishCapture(capture, completedAtMs, fps) {
    if (loopRef.current.rafId != null) {
      cancelAnimationFrame(loopRef.current.rafId);
      loopRef.current.rafId = null;
    }
    capture.stopped = true;
    setPhase('submitting');
    setBusyLabel('Capturing your final frame…');

    let blob;
    try {
      blob = await captureFrameBlob(capture.video);
    } catch {
      if (capture.runId !== runIdRef.current) return;
      stopCamera();
      setRetryInfo({
        kind: 'error',
        title: 'Frame capture failed',
        message: 'Could not capture the final frame. Please try again.',
        action: 'check',
      });
      setPhase('stopped');
      return;
    }
    stopCamera();
    if (capture.runId !== runIdRef.current) return;

    const proof = buildProof({
      challengeId: capture.challenge.challenge_id,
      tracker: capture.tracker,
      fps: Math.max(0.01, fps),
      completedAtMs,
    });
    captureRef.current = null;
    setBusyLabel('Verifying liveness and matching your face…');

    try {
      const result = await submitIdentityVerification(capture.sessionId, {
        file: blob,
        challengeId: capture.challenge.challenge_id,
        proof,
      });
      if (capture.runId !== runIdRef.current) return;
      setVerification(result);
      setChallenge(null);
      setPhase(result.status);
    } catch (err) {
      if (capture.runId !== runIdRef.current) return;
      setRetryInfo(mapSubmitError(err));
      setPhase('stopped');
    }
  }

  function loopStep() {
    const capture = captureRef.current;
    if (!capture || capture.stopped) return;
    if (capture.runId !== runIdRef.current) return;
    const nowPerf = performance.now();
    loopRef.current.rafId = requestAnimationFrame(loopStep);

    if (nowPerf - capture.lastDetectPerf < FRAME_INTERVAL_MS) return;
    const video = capture.video;
    if (!video || video.readyState < 2 || video.videoWidth === 0) return;
    if (video.currentTime === capture.lastVideoTime) return;

    capture.lastDetectPerf = nowPerf;
    capture.lastVideoTime = video.currentTime;

    let result;
    try {
      result = capture.landmarker.detectForVideo(video, nowPerf);
    } catch {
      failCapture(
        capture,
        'Liveness detection failed',
        'The on-device liveness detector stopped unexpectedly. Please try again.',
      );
      return;
    }

    capture.frames += 1;
    const faces = result?.faceLandmarks ?? [];
    const faceCount = faces.length;
    const landmarks = faceCount === 1 ? faces[0] : null;
    const timestampMs = Math.round(capture.serverStartMs + (nowPerf - capture.perfStart));
    const expiresAtMs = Date.parse(capture.challenge.expires_at);

    if (timestampMs >= expiresAtMs - TTL_MARGIN_MS) {
      enterStopped(
        {
          kind: 'expired',
          title: 'Challenge expired',
          message:
            'Your liveness challenge expired before it was completed. Request a new challenge and try again.',
          action: 'check',
        },
        capture.runId,
      );
      return;
    }

    const tracker = capture.tracker;
    tracker.processFrame({ timestampMs, faceCount, landmarks });

    if (tracker.index !== capture.lastActionIndex) {
      capture.lastActionIndex = tracker.index;
      capture.actionStartedPerf = nowPerf;
    }

    if (!tracker.completed) {
      const actionElapsed = nowPerf - capture.actionStartedPerf;
      if (actionElapsed >= ACTION_TIMEOUT_MS) {
        tracker.resetCurrentAction();
        capture.actionStartedPerf = nowPerf;
        capture.timeoutNoticeUntil = nowPerf + 2500;
      }
    }

    if (tracker.completed) {
      const elapsedSeconds = (nowPerf - capture.perfStart) / 1000;
      const fps = elapsedSeconds > 0 ? capture.frames / elapsedSeconds : 0;
      void finishCapture(capture, timestampMs, fps);
      return;
    }

    const actionElapsed = nowPerf - capture.actionStartedPerf;
    const secondsLeft = Math.ceil(Math.max(0, ACTION_TIMEOUT_MS - actionElapsed) / 1000);
    updateHud(capture, {
      faceCount,
      actionIndex: tracker.index,
      currentAction: tracker.currentAction,
      secondsLeft,
      timedOut: nowPerf < capture.timeoutNoticeUntil,
    });
  }

  async function startLivenessCheck() {
    if (!activeSessionId) return;
    const runId = ++runIdRef.current;
    stopCamera();
    setRetryInfo(null);
    setVerification(null);
    setChallenge(null);
    setHud(EMPTY_HUD);
    setBusyLabel('Requesting a liveness challenge…');
    setPhase('starting');

    let newChallenge;
    try {
      newChallenge = await createLivenessChallenge(activeSessionId);
    } catch (err) {
      if (runId !== runIdRef.current) return;
      setRetryInfo(classifySessionError(err, 'check'));
      setPhase('stopped');
      return;
    }
    if (runId !== runIdRef.current) return;
    setChallenge(newChallenge);
    const serverOffsetMs = Date.parse(newChallenge.issued_at) - Date.now();
    setHud({
      ...EMPTY_HUD,
      total: newChallenge.actions.length,
      currentAction: newChallenge.actions[0] ?? null,
    });

    setBusyLabel('Opening camera…');
    let stream;
    try {
      stream = await openCamera();
    } catch (err) {
      if (runId !== runIdRef.current) return;
      setRetryInfo({
        kind: 'error',
        title: 'Camera unavailable',
        message: cameraErrorMessage(err),
        action: 'check',
      });
      setPhase('stopped');
      return;
    }
    if (runId !== runIdRef.current) {
      stopStream(stream);
      return;
    }
    streamRef.current = stream;

    try {
      const video = await waitForVideoElement(videoRef, () => runId === runIdRef.current);
      if (!video) throw new Error('camera_ready_timeout');
      video.srcObject = stream;
      try {
        await video.play();
      } catch (playErr) {
        if (runId !== runIdRef.current) return;
        throw playErr;
      }
      await waitForVideoReady(video);
      if (runId !== runIdRef.current) return;
    } catch (err) {
      if (runId !== runIdRef.current) return;
      stopCamera();
      setRetryInfo({
        kind: 'error',
        title: 'Camera unavailable',
        message: cameraErrorMessage(err),
        action: 'check',
      });
      setPhase('stopped');
      return;
    }

    setBusyLabel('Loading the on-device liveness detector…');
    let landmarker;
    try {
      landmarker = await loadFaceLandmarker();
    } catch {
      if (runId !== runIdRef.current) return;
      stopCamera();
      setRetryInfo({
        kind: 'error',
        title: 'Liveness detector unavailable',
        message:
          'Could not load the on-device liveness detector. Check your connection and try again.',
        action: 'check',
      });
      setPhase('stopped');
      return;
    }
    if (runId !== runIdRef.current) return;

    const video = videoRef.current;
    if (!video || !streamRef.current) {
      stopCamera();
      setRetryInfo({
        kind: 'error',
        title: 'Camera unavailable',
        message: 'The camera preview was interrupted. Please try again.',
        action: 'check',
      });
      setPhase('stopped');
      return;
    }

    const nowPerf = performance.now();
    const tracker = new LivenessTracker(newChallenge.actions);
    const capture = {
      runId,
      sessionId: activeSessionId,
      challenge: newChallenge,
      tracker,
      landmarker,
      video,
      perfStart: nowPerf,
      serverStartMs: Date.now() + serverOffsetMs,
      lastDetectPerf: -Infinity,
      lastVideoTime: -1,
      frames: 0,
      actionStartedPerf: nowPerf,
      lastActionIndex: tracker.index,
      timeoutNoticeUntil: 0,
      lastHudKey: '',
      stopped: false,
    };
    captureRef.current = capture;
    setBusyLabel('');
    setHud({
      faceCount: 0,
      actionIndex: 0,
      total: newChallenge.actions.length,
      currentAction: newChallenge.actions[0] ?? null,
      secondsLeft: Math.ceil(ACTION_TIMEOUT_MS / 1000),
      timedOut: false,
    });
    setPhase('capturing');
    loopRef.current.rafId = requestAnimationFrame(loopStep);
  }

  function cancelCheck() {
    runIdRef.current += 1;
    stopCamera();
    setChallenge(null);
    setHud(EMPTY_HUD);
    setBusyLabel('');
    setRetryInfo(null);
    setPhase('ready');
  }

  function chooseAnotherExam() {
    runIdRef.current += 1;
    stopCamera();
    setRetryInfo(null);
    setVerification(null);
    setChallenge(null);
    setHud(EMPTY_HUD);
    setActiveSessionId(null);
    setActiveExamId(null);
    setSelectedExamId('');
    initialQueryRef.current = { examId: null, sessionId: null };
    replaceLivenessUrl();
    setPhase('select');
  }

  function goToExam() {
    if (!activeSessionId) return;
    const params = new URLSearchParams({ sessionId: activeSessionId });
    if (activeExamId) params.set('examId', activeExamId);
    navigate(`/student/exam?${params.toString()}`);
  }

  function handleRetry() {
    const action = retryInfo?.action;
    if (action === 'check') {
      void startLivenessCheck();
    } else if (action === 'bootstrap') {
      void beginSelectedExam();
    } else if (action === 'reload_status') {
      void retryVerificationStatus();
    } else if (action === 'reload') {
      void retryInitialLoad();
    } else if (action === 'enroll') {
      navigate('/student/verify');
    }
  }

  async function handleLogout() {
    runIdRef.current += 1;
    stopCamera();
    await closeFaceLandmarker();
    await logout();
    navigate('/student/login', { replace: true });
  }

  const isActiveCamera = phase === 'starting' || phase === 'capturing';
  const canChangeExam =
    Boolean(activeSessionId) &&
    ['ready', 'passed', 'needs_review', 'failed', 'stopped'].includes(phase);
  const confidence = verification?.confidence_score;
  const hasConfidence = typeof confidence === 'number';
  const confidencePercent = hasConfidence ? Math.round(confidence * 100) : null;
  const stageLabel = busyLabel || 'Loading…';

  const cameraClass =
    phase === 'capturing'
      ? 'live'
      : phase === 'starting' || phase === 'submitting'
        ? 'scanning'
        : '';
  const resultStatus =
    phase === 'passed' || phase === 'needs_review' || phase === 'failed' ? phase : null;

  return (
    <div className="student-page">
      <InterfaceSelector />
      <div className="student-wrap wide">
        <div className="account-bar">
          <div>
            <strong>{user?.full_name}</strong>
            <small>Student · {user?.email}</small>
          </div>
          <button type="button" className="btn btn-outline btn-small" onClick={handleLogout}>
            <LogOut size={14} aria-hidden="true" /> Sign out
          </button>
        </div>

        <Steps
          current={5}
          title="Liveness Verification"
          subtitle="Complete a quick randomized motion check to confirm your identity before entering the exam."
        />

        {activeSessionId && phase !== 'select' && (
          <div className="liveness-exam-bar">
            <div>
              <strong>{activeExam?.title ?? 'Exam session'}</strong>
              <small>
                {activeExam
                  ? `${activeExam.course_code} · ${activeExam.course_name}`
                  : `Session ${activeSessionId.slice(0, 8)}…`}
              </small>
            </div>
            {canChangeExam && (
              <button
                type="button"
                className="btn btn-outline btn-small"
                onClick={chooseAnotherExam}
              >
                Change exam
              </button>
            )}
          </div>
        )}

        {phase === 'boot' && (
          <div className="panel compact liveness-panel" role="status" aria-live="polite">
            <div className="liveness-loading">
              <Loader2 size={24} className="spin" aria-hidden="true" />
              <p>{stageLabel}</p>
            </div>
          </div>
        )}

        {phase === 'select' && (
          <div className="panel compact liveness-panel">
            <h3 className="liveness-section-title">Choose your exam</h3>
            {examsError && (
              <div className="notice bad" role="alert">
                <strong>
                  <AlertTriangle size={15} aria-hidden="true" /> Could not load exams
                </strong>
                <span>{examsError}</span>
              </div>
            )}
            {exams.length === 0 ? (
              <>
                <p className="liveness-help">
                  No published exams are available for your account yet. Check back once your
                  instructor publishes an exam and enrolls you.
                </p>
                {examsError && (
                  <button
                    type="button"
                    className="btn btn-blue big-btn"
                    onClick={() => void retryInitialLoad()}
                  >
                    <RefreshCw size={16} aria-hidden="true" /> Try Again
                  </button>
                )}
              </>
            ) : (
              <>
                <div className="liveness-exam-list" role="group" aria-label="Available exams">
                  {exams.map((exam) => {
                    const selected = selectedExamId === exam.exam_id;
                    return (
                      <button
                        key={exam.exam_id}
                        type="button"
                        className={`liveness-exam-option ${selected ? 'selected' : ''}`}
                        aria-pressed={selected}
                        onClick={() => setSelectedExamId(exam.exam_id)}
                      >
                        <span className="liveness-exam-radio" aria-hidden="true">
                          {selected && <Check size={12} />}
                        </span>
                        <span className="liveness-exam-info">
                          <strong>{exam.title}</strong>
                          <small>
                            {exam.course_code} · {exam.course_name}
                          </small>
                          <small>
                            {formatExamDate(exam.scheduled_start_at)} · Session:{' '}
                            {sessionStatusLabel(exam.session_status)}
                          </small>
                        </span>
                      </button>
                    );
                  })}
                </div>
                <button
                  type="button"
                  className="btn btn-blue big-btn"
                  disabled={!selectedExamId}
                  onClick={() => void beginSelectedExam()}
                >
                  Continue to Identity Check
                </button>
              </>
            )}
          </div>
        )}

        {phase === 'ready' && (
          <div className="panel compact liveness-panel">
            <div className="camera liveness-camera">
              <div className="camera-inner">
                <div className="face-circle">
                  <ScanFace size={24} aria-hidden="true" />
                </div>
                Camera preview will appear here
              </div>
            </div>

            <div className="instructions liveness-instructions">
              <h4>Before you begin</h4>
              • You will complete a short random sequence of actions, such as blinking twice or
              turning your head left or right.
              <br />• Keep exactly one face in frame with good lighting. Remove hats, masks, or dark
              glasses.
              <br />• Frames are processed on this device. Only the final photo and action timing
              are sent for verification — no video is recorded.
            </div>

            <button
              type="button"
              className="btn btn-blue big-btn"
              onClick={() => void startLivenessCheck()}
            >
              <Camera size={17} aria-hidden="true" /> Enable Camera &amp; Start Check
            </button>
          </div>
        )}

        {(phase === 'starting' || phase === 'capturing' || phase === 'submitting') && (
          <div className="panel compact liveness-panel">
            <div className={`camera liveness-camera ${cameraClass}`}>
              {isActiveCamera && (
                <video
                  ref={videoRef}
                  className="camera-video"
                  autoPlay
                  playsInline
                  muted
                  aria-label="Live camera preview"
                />
              )}
              {phase === 'starting' && (
                <div className="liveness-camera-overlay" role="status" aria-live="polite">
                  <Loader2 size={24} className="spin" aria-hidden="true" />
                  <span>{stageLabel}</span>
                </div>
              )}
              {phase === 'capturing' && (
                <span
                  className={`liveness-face-badge ${
                    hud.faceCount === 1 ? 'ok' : hud.faceCount > 1 ? 'bad' : 'warn'
                  }`}
                >
                  {hud.faceCount === 1 ? (
                    <>
                      <Check size={13} aria-hidden="true" /> Face detected
                    </>
                  ) : hud.faceCount > 1 ? (
                    <>
                      <AlertTriangle size={13} aria-hidden="true" /> Multiple faces
                    </>
                  ) : (
                    <>
                      <ScanFace size={13} aria-hidden="true" /> No face detected
                    </>
                  )}
                </span>
              )}
              {phase === 'submitting' && (
                <div className="camera-inner liveness-submitting" role="status" aria-live="polite">
                  <Loader2 size={24} className="spin" aria-hidden="true" />
                  <p>{stageLabel}</p>
                </div>
              )}
            </div>

            {challenge && phase === 'capturing' && (
              <>
                <div className="liveness-prompt">
                  <div role="status" aria-live="polite">
                    <span className="liveness-prompt-kicker">
                      Action {Math.min(hud.actionIndex + 1, hud.total)} of {hud.total}
                    </span>
                    <strong>
                      {hud.currentAction ? actionLabel(hud.currentAction) : 'Completing check…'}
                    </strong>
                  </div>
                  <small className="liveness-countdown">
                    {hud.timedOut
                      ? "Time's up — try that action again."
                      : `${hud.secondsLeft}s remaining for this action`}
                  </small>
                </div>

                {hud.faceCount === 0 && (
                  <div className="notice warn liveness-hint">
                    <Info size={15} aria-hidden="true" /> Center your face in the frame.
                  </div>
                )}
                {hud.faceCount > 1 && (
                  <div className="notice warn liveness-hint">
                    <AlertTriangle size={15} aria-hidden="true" /> Only one person should be in
                    frame.
                  </div>
                )}

                <div className="liveness-actions" aria-label="Challenge actions">
                  {challenge.actions.map((action, index) => {
                    const state =
                      index < hud.actionIndex
                        ? 'done'
                        : index === hud.actionIndex
                          ? 'current'
                          : 'upcoming';
                    return (
                      <div key={`${action}-${index}`} className={`liveness-action ${state}`}>
                        {state === 'done' ? (
                          <Check size={14} aria-hidden="true" />
                        ) : state === 'current' ? (
                          <span className="liveness-action-dot" aria-hidden="true" />
                        ) : (
                          <span className="liveness-action-num" aria-hidden="true">
                            {index + 1}
                          </span>
                        )}
                        <span>{actionLabel(action)}</span>
                        {state === 'done' && <span className="sr-only">completed</span>}
                        {state === 'current' && <span className="sr-only">current action</span>}
                      </div>
                    );
                  })}
                </div>
                <p className="liveness-help liveness-mirror-note">
                  The preview is mirrored for you; the liveness check runs on the raw camera frames.
                </p>
              </>
            )}

            {phase === 'submitting' && (
              <p className="liveness-help">
                Verifying your liveness actions and matching your face against your enrolled
                reference. This usually takes a moment.
              </p>
            )}

            {(phase === 'starting' || phase === 'capturing') && (
              <button type="button" className="btn btn-outline big-btn" onClick={cancelCheck}>
                Cancel Check
              </button>
            )}
          </div>
        )}

        {resultStatus && (
          <div
            className="panel compact liveness-panel liveness-result"
            role="status"
            aria-live="polite"
          >
            <LivenessResultIcon status={resultStatus} />
            {resultStatus === 'passed' && (
              <>
                <h3>Identity verified</h3>
                <p className="liveness-result-text">
                  {hasConfidence
                    ? `Face match confirmed (${confidencePercent}% similarity). `
                    : 'Liveness check passed and your face matched your enrolled reference. '}
                  You can now enter the exam.
                </p>
                <button type="button" className="btn btn-blue big-btn" onClick={goToExam}>
                  Continue to Exam <ArrowRight size={16} aria-hidden="true" />
                </button>
              </>
            )}
            {resultStatus === 'needs_review' && (
              <>
                <h3>Verification needs review</h3>
                <p className="liveness-result-text">
                  {hasConfidence
                    ? `Your face matched your enrolled photo at ${confidencePercent}%, which is below the automatic pass threshold. Your attempt was flagged for review.`
                    : 'Your capture could not be automatically matched to your enrolled photo and was flagged for review.'}{' '}
                  You can try the liveness check again now. If it still needs review, contact your
                  course instructor.
                </p>
                <div className="liveness-stack-actions">
                  <button
                    type="button"
                    className="btn btn-blue big-btn"
                    onClick={() => void startLivenessCheck()}
                  >
                    <RefreshCw size={16} aria-hidden="true" /> Try Again
                  </button>
                  <button
                    type="button"
                    className="btn btn-outline big-btn"
                    onClick={chooseAnotherExam}
                  >
                    Choose Another Exam
                  </button>
                </div>
              </>
            )}
            {resultStatus === 'failed' && (
              <>
                <h3>Liveness verification failed</h3>
                <p className="liveness-result-text">
                  {hasConfidence
                    ? `Your face matched your enrolled photo at only ${confidencePercent}%, below the review threshold. Make sure your face is clearly lit and matches your enrolled photo, then try again.`
                    : 'The liveness actions could not be verified on the server. Make sure one face is clearly visible, follow each prompt carefully, and try again.'}
                </p>
                <div className="liveness-stack-actions">
                  <button
                    type="button"
                    className="btn btn-blue big-btn"
                    onClick={() => void startLivenessCheck()}
                  >
                    <RefreshCw size={16} aria-hidden="true" /> Try Again
                  </button>
                  <button
                    type="button"
                    className="btn btn-outline big-btn"
                    onClick={chooseAnotherExam}
                  >
                    Choose Another Exam
                  </button>
                </div>
                <button
                  type="button"
                  className="liveness-text-link"
                  onClick={() => navigate('/student/verify')}
                >
                  Having trouble matching your photo? Re-enroll your face
                </button>
              </>
            )}
          </div>
        )}

        {phase === 'stopped' && retryInfo && (
          <div className="panel compact liveness-panel liveness-result" role="alert">
            <StoppedIcon kind={retryInfo.kind} />
            <h3>{retryInfo.title}</h3>
            <p className="liveness-result-text">{retryInfo.message}</p>
            <div className="liveness-stack-actions">
              {retryInfo.action === 'enroll' ? (
                <button
                  type="button"
                  className="btn btn-blue big-btn"
                  onClick={() => navigate('/student/verify')}
                >
                  Go to Face Enrollment
                </button>
              ) : retryInfo.action && retryInfo.action !== 'none' ? (
                <button type="button" className="btn btn-blue big-btn" onClick={handleRetry}>
                  <RefreshCw size={16} aria-hidden="true" /> Try Again
                </button>
              ) : null}
              {exams.length > 0 && (
                <button
                  type="button"
                  className="btn btn-outline big-btn"
                  onClick={chooseAnotherExam}
                >
                  Choose Another Exam
                </button>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
