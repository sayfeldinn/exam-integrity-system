import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  AlertTriangle,
  Camera,
  Check,
  CheckCircle2,
  Loader2,
  LogOut,
  RefreshCw,
  User,
  XCircle,
} from 'lucide-react';

import InterfaceSelector from '../../components/InterfaceSelector.jsx';
import Steps from '../../components/Steps.jsx';
import { useAuth } from '../../auth/context.js';
import { ApiError, ApiUnreachableError, enrollFaceReference } from '../../lib/api.js';

function cameraErrorMessage(err) {
  switch (err?.name) {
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

function submitErrorMessage(err) {
  if (err instanceof ApiError) {
    if (err.status === 422) return err.detail;
    if (err.status === 400) return 'The captured image could not be processed. Retake the photo.';
    if (err.status === 413) return 'The captured image is too large. Retake the photo.';
    if (err.status === 415) return 'Unsupported image format. Please retake the photo.';
    if (err.status === 503)
      return 'Face verification is temporarily unavailable on this server. Please try again later.';
    if (err.status === 403) return err.detail;
    return err.detail || 'Enrollment failed. Please try again.';
  }
  if (err instanceof ApiUnreachableError) return err.message;
  return 'Enrollment failed. Check your connection and try again.';
}

export default function Verify() {
  const navigate = useNavigate();
  const { user, logout } = useAuth();
  const videoRef = useRef(null);
  const streamRef = useRef(null);
  const previewUrlRef = useRef(null);
  const canvasRef = useRef(null);

  // idle | starting | live | review | submitting | passed | needs_review | failed | error
  const [phase, setPhase] = useState('idle');
  const [cameraError, setCameraError] = useState('');
  const [captureBlob, setCaptureBlob] = useState(null);
  const [previewUrl, setPreviewUrl] = useState(null);
  const [result, setResult] = useState(null);
  const [submitError, setSubmitError] = useState('');

  function stopCamera() {
    const stream = streamRef.current;
    streamRef.current = null;
    if (stream) stream.getTracks().forEach((track) => track.stop());
    if (videoRef.current) videoRef.current.srcObject = null;
  }

  function clearPreview() {
    if (previewUrlRef.current) {
      URL.revokeObjectURL(previewUrlRef.current);
      previewUrlRef.current = null;
    }
    setPreviewUrl(null);
  }

  useEffect(() => {
    return () => {
      const stream = streamRef.current;
      if (stream) stream.getTracks().forEach((track) => track.stop());
      if (previewUrlRef.current) URL.revokeObjectURL(previewUrlRef.current);
    };
  }, []);

  useEffect(() => {
    if (phase !== 'live' || !videoRef.current || !streamRef.current) return;
    const video = videoRef.current;
    video.srcObject = streamRef.current;
    const playPromise = video.play();
    if (playPromise && typeof playPromise.catch === 'function') {
      playPromise.catch(() => {
        // Autoplay can be blocked; the user can press Capture again.
      });
    }
  }, [phase]);

  async function startCamera() {
    setCameraError('');
    setSubmitError('');
    setPhase('starting');
    if (!navigator.mediaDevices?.getUserMedia) {
      setCameraError(
        'Camera access is not available in this browser or context (HTTPS/localhost required).',
      );
      setPhase('error');
      return;
    }
    try {
      stopCamera();
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'user', width: { ideal: 640 }, height: { ideal: 480 } },
        audio: false,
      });
      streamRef.current = stream;
      setPhase('live');
    } catch (err) {
      setCameraError(cameraErrorMessage(err));
      setPhase('error');
    }
  }

  function capturePhoto() {
    const video = videoRef.current;
    if (!video || !streamRef.current) return;
    const width = video.videoWidth || 640;
    const height = video.videoHeight || 480;
    const canvas = canvasRef.current || document.createElement('canvas');
    canvas.width = width;
    canvas.height = height;
    const context = canvas.getContext('2d');
    if (!context) {
      setCameraError('Could not capture the camera frame. Try another browser.');
      setPhase('error');
      return;
    }
    context.drawImage(video, 0, 0, width, height);
    canvas.toBlob(
      (blob) => {
        if (!blob) {
          setCameraError('Could not capture the camera frame. Please try again.');
          setPhase('error');
          return;
        }
        stopCamera();
        clearPreview();
        const url = URL.createObjectURL(blob);
        previewUrlRef.current = url;
        setPreviewUrl(url);
        setCaptureBlob(blob);
        setResult(null);
        setSubmitError('');
        setPhase('review');
      },
      'image/jpeg',
      0.9,
    );
  }

  function retake() {
    clearPreview();
    setCaptureBlob(null);
    setResult(null);
    setSubmitError('');
    startCamera();
  }

  async function submitEnrollment() {
    if (!captureBlob || phase === 'submitting') return;
    setSubmitError('');
    setPhase('submitting');
    try {
      const response = await enrollFaceReference(captureBlob, 'face-capture.jpg');
      setResult(response);
      setPhase(response.verification.status);
    } catch (err) {
      setSubmitError(submitErrorMessage(err));
      setPhase('review');
    }
  }

  async function handleLogout() {
    stopCamera();
    await logout();
    navigate('/student/login', { replace: true });
  }

  const cameraActive = [
    'live',
    'review',
    'submitting',
    'passed',
    'needs_review',
    'failed',
  ].includes(phase);
  const enrollmentDone = phase === 'passed';
  const confidence = result?.verification?.confidence_score;
  const hasConfidence = typeof confidence === 'number';

  const cameraClass =
    phase === 'live'
      ? 'live'
      : phase === 'passed'
        ? 'verified'
        : phase === 'submitting' || phase === 'starting'
          ? 'scanning'
          : phase === 'needs_review' || phase === 'failed' || phase === 'error'
            ? 'failed'
            : '';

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
          current={2}
          title="Identity Verification"
          subtitle="Enroll a baseline face photo to verify your identity for exams."
        />

        <div className="panel compact">
          <div className={`camera ${cameraClass}`}>
            {phase === 'idle' && (
              <div className="camera-inner">
                <div className="face-circle">
                  <User size={24} aria-hidden="true" />
                </div>
                Camera preview will appear here
              </div>
            )}
            {phase === 'starting' && (
              <div className="camera-inner" role="status" aria-live="polite">
                <Loader2 size={24} className="spin" aria-hidden="true" />
                <p>Opening camera…</p>
              </div>
            )}
            {phase === 'live' && (
              <video
                ref={videoRef}
                className="camera-video"
                autoPlay
                playsInline
                muted
                aria-label="Live camera preview"
              />
            )}
            {['review', 'submitting', 'passed', 'needs_review', 'failed'].includes(phase) &&
              previewUrl && (
                <img src={previewUrl} alt="Captured photo for review" className="camera-video" />
              )}
            {phase === 'live' && (
              <span className="camera-badge">
                <Camera size={13} aria-hidden="true" /> Center your face in the frame
              </span>
            )}
            {phase === 'submitting' && (
              <span className="camera-badge">
                <Loader2 size={13} className="spin" aria-hidden="true" /> Submitting enrollment…
              </span>
            )}
            {phase === 'passed' && (
              <span className="camera-badge">
                <Check size={13} aria-hidden="true" /> Face enrolled
              </span>
            )}
            {phase === 'needs_review' && (
              <span className="camera-badge">
                <AlertTriangle size={13} aria-hidden="true" /> Needs review
              </span>
            )}
            {phase === 'failed' && (
              <span className="camera-badge">
                <XCircle size={13} aria-hidden="true" /> Match failed
              </span>
            )}
            {phase === 'error' && (
              <div className="camera-inner camera-error" role="alert">
                <AlertTriangle size={24} aria-hidden="true" />
                <p>{cameraError}</p>
              </div>
            )}
          </div>

          <div className="check-chips">
            <div className={`check-chip ${enrollmentDone ? 'ok' : cameraActive ? 'active' : ''}`}>
              {enrollmentDone ? (
                <CheckCircle2 size={14} aria-hidden="true" />
              ) : cameraActive ? (
                <Camera size={14} aria-hidden="true" />
              ) : (
                <span className="chip-ring" />
              )}{' '}
              Camera &amp; capture
            </div>
            <div
              className={`check-chip ${enrollmentDone ? 'ok' : phase === 'submitting' ? 'active' : ''}`}
            >
              {enrollmentDone ? (
                <CheckCircle2 size={14} aria-hidden="true" />
              ) : phase === 'submitting' ? (
                <Loader2 size={14} className="spin" aria-hidden="true" />
              ) : (
                <span className="chip-ring" />
              )}{' '}
              Face enrollment
            </div>
          </div>

          <div className="instructions">
            <h4>Instructions</h4>
            • Position your face in the center of the frame
            <br />
            • Ensure good lighting — avoid backlighting
            <br />
            • Remove hats, sunglasses, or face coverings
            <br />• Look directly at the camera
          </div>

          <div aria-live="polite" role="status">
            {phase === 'passed' && result && (
              <div className="notice good">
                <CheckCircle2 size={15} aria-hidden="true" />
                {hasConfidence
                  ? `Face verified (${Math.round(confidence * 100)}% match)`
                  : 'Baseline face enrolled successfully'}
              </div>
            )}
            {phase === 'needs_review' && result && (
              <div className="notice warn">
                <AlertTriangle size={15} aria-hidden="true" />{' '}
                {hasConfidence
                  ? `New capture is ${Math.round(confidence * 100)}% similar to your baseline — flagged for review.`
                  : 'Your capture needs review by the exam team.'}{' '}
                Retake the photo in good lighting, or contact your instructor.
              </div>
            )}
            {phase === 'failed' && result && (
              <div className="notice bad">
                <strong>
                  <XCircle size={15} aria-hidden="true" /> Face match failed
                </strong>
                <span>
                  {hasConfidence
                    ? `The new capture is only ${Math.round(confidence * 100)}% similar to your baseline. `
                    : ''}
                  Retake the photo and make sure your face is clearly visible.
                </span>
              </div>
            )}
            {submitError && (
              <div className="notice bad" role="alert">
                <strong>
                  <AlertTriangle size={15} aria-hidden="true" /> Submission error
                </strong>
                <span>{submitError}</span>
              </div>
            )}
          </div>

          {phase === 'idle' && (
            <button type="button" className="btn btn-blue big-btn" onClick={startCamera}>
              <Camera size={17} aria-hidden="true" /> Enable Camera
            </button>
          )}

          {phase === 'starting' && (
            <button type="button" className="btn btn-blue big-btn" disabled>
              <Loader2 size={16} className="spin" aria-hidden="true" /> Opening camera…
            </button>
          )}

          {phase === 'error' && (
            <button type="button" className="btn btn-blue big-btn" onClick={startCamera}>
              <RefreshCw size={16} aria-hidden="true" /> Try Again
            </button>
          )}

          {phase === 'live' && (
            <button type="button" className="btn btn-blue big-btn" onClick={capturePhoto}>
              <Camera size={17} aria-hidden="true" /> Capture Photo
            </button>
          )}

          {phase === 'review' && (
            <div className="capture-actions">
              <button type="button" className="btn btn-outline big-btn" onClick={retake}>
                <RefreshCw size={16} aria-hidden="true" /> Retake
              </button>
              <button type="button" className="btn btn-blue big-btn" onClick={submitEnrollment}>
                {submitError ? 'Retry Submission' : 'Submit Enrollment'}
              </button>
            </div>
          )}

          {phase === 'submitting' && (
            <button type="button" className="btn btn-blue big-btn" disabled>
              <Loader2 size={16} className="spin" aria-hidden="true" /> Submitting…
            </button>
          )}

          {phase === 'passed' && (
            <button
              type="button"
              className="btn btn-blue big-btn"
              onClick={() => navigate('/student/permissions')}
            >
              Continue
            </button>
          )}

          {(phase === 'needs_review' || phase === 'failed') && (
            <button type="button" className="btn btn-blue big-btn" onClick={retake}>
              <RefreshCw size={16} aria-hidden="true" /> Retake Photo
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
