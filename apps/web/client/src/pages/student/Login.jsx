import { useState } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import { Shield, User, Lock, Eye, EyeOff, Loader2 } from 'lucide-react';
import InterfaceSelector from '../../components/InterfaceSelector.jsx';
import { useAuth } from '../../auth/context.js';
import { ApiError, ApiUnreachableError, roleHome } from '../../lib/api.js';

export default function Login() {
  const navigate = useNavigate();
  const { status, user, login } = useAuth();
  const [identifier, setIdentifier] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  if (status === 'authenticated' && user) {
    return (
      <Navigate to={user.must_change_password ? '/change-password' : roleHome(user)} replace />
    );
  }

  async function signIn(e) {
    e.preventDefault();
    if (!identifier.trim() || !password || submitting) return;
    setSubmitting(true);
    setError('');
    try {
      const response = await login(identifier.trim(), password);
      navigate(response.must_change_password ? '/change-password' : roleHome(response.user), {
        replace: true,
      });
    } catch (err) {
      if (err instanceof ApiError) {
        setError(
          err.status === 401
            ? 'Incorrect Student ID / email or password. Please try again.'
            : err.detail,
        );
      } else if (err instanceof ApiUnreachableError) {
        setError(err.message);
      } else {
        setError('Sign in failed. Please try again.');
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="student-page">
      <InterfaceSelector />
      <div className="student-wrap">
        <div className="logo-tile">
          <Shield size={26} />
        </div>
        <h1>ExamGuard AI</h1>
        <p className="student-tag">Online Proctoring Platform</p>

        <form className="panel" onSubmit={signIn} noValidate>
          <h2>Sign In</h2>

          {error && (
            <div className="notice bad" role="alert">
              <strong>{error}</strong>
            </div>
          )}

          <label className="field-label" htmlFor="login-identifier">
            Student ID / Email
            <div className="input-box">
              <User size={15} aria-hidden="true" />
              <input
                id="login-identifier"
                value={identifier}
                onChange={(e) => setIdentifier(e.target.value)}
                placeholder="20260001 or name@university.edu"
                autoComplete="username"
                required
                disabled={submitting}
              />
            </div>
          </label>

          <label className="field-label" htmlFor="login-password">
            Password
            <div className="input-box">
              <Lock size={15} aria-hidden="true" />
              <input
                id="login-password"
                type={showPassword ? 'text' : 'password'}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••"
                autoComplete="current-password"
                required
                disabled={submitting}
              />
              <button
                type="button"
                className="eye-btn"
                aria-label={showPassword ? 'Hide password' : 'Show password'}
                aria-pressed={showPassword}
                onClick={() => setShowPassword(!showPassword)}
                disabled={submitting}
              >
                {showPassword ? (
                  <EyeOff size={16} aria-hidden="true" />
                ) : (
                  <Eye size={16} aria-hidden="true" />
                )}
              </button>
            </div>
          </label>

          <p className="login-help">
            Accounts are provisioned by your university. If you forgot your temporary password,
            contact the exam office.
          </p>

          <button
            className="btn btn-blue big-btn"
            type="submit"
            disabled={!identifier.trim() || !password || submitting}
          >
            {submitting ? (
              <>
                <Loader2 size={16} className="spin" aria-hidden="true" /> Signing in…
              </>
            ) : (
              'Sign In to Exam Portal'
            )}
          </button>
        </form>

        <p className="student-foot">Al-Azhar University · Exam Management System v3.2</p>
      </div>
    </div>
  );
}
