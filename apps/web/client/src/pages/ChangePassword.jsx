import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { KeyRound, Loader2, LogOut } from 'lucide-react';

import InterfaceSelector from '../components/InterfaceSelector.jsx';
import { useAuth } from '../auth/context.js';
import { ApiError, ApiUnreachableError, roleHome } from '../lib/api.js';

export default function ChangePassword() {
  const navigate = useNavigate();
  const { user, changePassword, logout } = useAuth();
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  async function handleSubmit(e) {
    e.preventDefault();
    if (submitting) return;
    setError('');
    if (newPassword.length < 8) {
      setError('New password must be at least 8 characters.');
      return;
    }
    if (newPassword !== confirmPassword) {
      setError('New password and confirmation do not match.');
      return;
    }
    if (newPassword === currentPassword) {
      setError('New password must differ from the current password.');
      return;
    }
    setSubmitting(true);
    try {
      await changePassword(currentPassword, newPassword);
      navigate(user ? roleHome(user) : '/student/login', { replace: true });
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 400) setError('Current password is incorrect.');
        else setError(err.detail);
      } else if (err instanceof ApiUnreachableError) {
        setError(err.message);
      } else {
        setError('Could not change password. Please try again.');
      }
    } finally {
      setSubmitting(false);
    }
  }

  async function handleLogout() {
    await logout();
    navigate('/student/login', { replace: true });
  }

  const forced = Boolean(user?.must_change_password);

  return (
    <div className="student-page">
      <InterfaceSelector />
      <div className="student-wrap">
        <div className="logo-tile">
          <KeyRound size={26} />
        </div>
        <h1>Change Password</h1>
        <p className="student-tag">
          {forced
            ? 'You must set a new password before continuing.'
            : 'Update the password for your account.'}
        </p>

        <form className="panel" onSubmit={handleSubmit} noValidate>
          {forced && (
            <div className="notice warn" role="status">
              Your account was provisioned with a temporary password. Choose a new password (at
              least 8 characters) to activate your account.
            </div>
          )}
          {error && (
            <div className="notice bad" role="alert">
              <strong>{error}</strong>
            </div>
          )}

          <label className="field-label" htmlFor="current-password">
            Current password
            <div className="input-box">
              <input
                id="current-password"
                type="password"
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                autoComplete="current-password"
                required
                disabled={submitting}
              />
            </div>
          </label>

          <label className="field-label" htmlFor="new-password">
            New password
            <div className="input-box">
              <input
                id="new-password"
                type="password"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                autoComplete="new-password"
                minLength={8}
                required
                disabled={submitting}
              />
            </div>
          </label>

          <label className="field-label" htmlFor="confirm-password">
            Confirm new password
            <div className="input-box">
              <input
                id="confirm-password"
                type="password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                autoComplete="new-password"
                minLength={8}
                required
                disabled={submitting}
              />
            </div>
          </label>

          <button
            className="btn btn-blue big-btn"
            type="submit"
            disabled={!currentPassword || !newPassword || !confirmPassword || submitting}
          >
            {submitting ? (
              <>
                <Loader2 size={16} className="spin" aria-hidden="true" /> Updating…
              </>
            ) : (
              'Change Password'
            )}
          </button>
        </form>

        <button
          type="button"
          className="btn btn-outline btn-small logout-link"
          onClick={handleLogout}
        >
          <LogOut size={14} aria-hidden="true" /> Sign out
        </button>
      </div>
    </div>
  );
}
