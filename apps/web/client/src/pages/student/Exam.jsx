import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  Activity,
  Camera,
  Check,
  ChevronLeft,
  ChevronRight,
  Loader2,
  Mic,
  RefreshCw,
  ShieldAlert,
} from 'lucide-react';
import InterfaceSelector from '../../components/InterfaceSelector.jsx';
import { questions } from '../../data.js';
import { ApiError, ApiUnreachableError, getIdentityVerification } from '../../lib/api.js';

const LETTERS = ['A', 'B', 'C', 'D'];
const EXAM_SECONDS = 90 * 60;

function formatTime(total) {
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  return [h, m, s].map((n) => String(n).padStart(2, '0')).join(':');
}

// M2-09: server-authoritative entry gate. The exam UI only mounts after the
// latest `exam_entry` identity verification for this session is `passed`.
// On refresh/reload the gate re-fetches the latest verification state.
export default function Exam() {
  const [searchParams] = useSearchParams();
  const sessionId = searchParams.get('sessionId');
  const examId = searchParams.get('examId');
  return <ExamGate key={sessionId ?? 'none'} sessionId={sessionId} examId={examId} />;
}

function ExamGate({ sessionId, examId }) {
  const [gate, setGate] = useState(sessionId ? 'checking' : 'blocked');
  const [gateMessage, setGateMessage] = useState(
    sessionId
      ? ''
      : 'Start an exam session and complete the liveness check before entering the exam.',
  );
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!sessionId) return undefined;
    const controller = new AbortController();
    (async () => {
      try {
        const latest = await getIdentityVerification(sessionId, controller.signal);
        if (controller.signal.aborted) return;
        if (latest.status === 'passed') {
          setGate('allowed');
        } else {
          setGate('blocked');
          setGateMessage(
            latest.status === 'needs_review'
              ? 'Your latest exam-entry verification needs review. Complete a successful liveness check before entering the exam.'
              : 'Your latest exam-entry verification failed. Complete a successful liveness check before entering the exam.',
          );
        }
      } catch (err) {
        if (controller.signal.aborted) return;
        if (err instanceof ApiError && err.status === 404) {
          setGate('blocked');
          setGateMessage(
            'No exam-entry verification was found for this session. Complete the liveness check before entering the exam.',
          );
          return;
        }
        if (err instanceof ApiError && err.status === 403) {
          setGate('blocked');
          setGateMessage(err.detail || 'You are not authorized to enter this exam session.');
          return;
        }
        setGate('error');
        setGateMessage(
          err instanceof ApiUnreachableError
            ? err.message
            : err?.detail || 'Could not verify your exam-entry status. Please try again.',
        );
      }
    })();
    return () => controller.abort();
  }, [sessionId, attempt]);

  if (gate === 'allowed') return <ExamScreen />;

  if (gate === 'checking') {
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

  const query = new URLSearchParams();
  if (examId) query.set('examId', examId);
  if (sessionId) query.set('sessionId', sessionId);
  const livenessLink = query.toString()
    ? `/student/liveness?${query.toString()}`
    : '/student/liveness';

  return (
    <div className="student-page">
      <InterfaceSelector />
      <div className="student-wrap wide">
        <div
          className="panel compact liveness-result"
          role={gate === 'error' ? 'alert' : undefined}
        >
          <div className="liveness-result-icon bad">
            <ShieldAlert size={30} aria-hidden="true" />
          </div>
          <h3>
            {gate === 'error' ? 'Could not verify exam access' : 'Identity verification required'}
          </h3>
          <p className="liveness-result-text">{gateMessage}</p>
          <div className="liveness-stack-actions">
            {gate === 'error' ? (
              <button
                type="button"
                className="btn btn-blue big-btn"
                onClick={() => {
                  setGate('checking');
                  setGateMessage('');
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

function ExamScreen() {
  const [current, setCurrent] = useState(0);
  const [answers, setAnswers] = useState({}); // question index -> option index
  const [secondsLeft, setSecondsLeft] = useState(EXAM_SECONDS);
  const [confirming, setConfirming] = useState(false);
  const [submitted, setSubmitted] = useState(false);

  useEffect(() => {
    if (submitted) return;
    const timer = setInterval(() => setSecondsLeft((s) => Math.max(0, s - 1)), 1000);
    return () => clearInterval(timer);
  }, [submitted]);

  const answeredCount = Object.keys(answers).length;
  const unanswered = questions.length - answeredCount;
  const q = questions[current];

  if (submitted) {
    return (
      <div className="student-page">
        <InterfaceSelector />
        <div className="student-wrap">
          <div className="logo-tile" style={{ background: '#12a35f', color: '#fff' }}>
            <Check size={26} />
          </div>
          <h1>Exam submitted</h1>
          <p className="student-tag">
            Your {answeredCount} answers were recorded. Your proctor will review the session.
          </p>
          <Link to="/" className="btn btn-blue">
            Back to home
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div style={{ background: 'var(--page)', minHeight: '100vh' }}>
      <InterfaceSelector />

      <header className="exam-bar">
        <div>
          <strong>Machine Learning</strong>
          <small>CS-401 · Spring 2026</small>
        </div>
        <div className="exam-right">
          <span className="monitoring">Monitoring Active</span>
          <span className="timer">{formatTime(secondsLeft)}</span>
          <button className="btn btn-red btn-small" onClick={() => setConfirming(true)}>
            Submit Exam
          </button>
        </div>
      </header>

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
          <div className="monitor-row">
            <span>
              <Camera size={14} /> Camera
            </span>
            <b>Active</b>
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

      {confirming && (
        <div className="confirm-overlay" role="dialog" aria-modal="true">
          <div className="confirm-box">
            <h3>Submit Exam?</h3>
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
            <div className="confirm-actions">
              <button className="btn btn-outline" onClick={() => setConfirming(false)}>
                Cancel
              </button>
              <button className="btn btn-red" onClick={() => setSubmitted(true)}>
                Submit Exam
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
