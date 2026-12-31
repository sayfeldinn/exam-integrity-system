import { useEffect, useMemo, useState } from 'react';

import {
  AUTH_LOGOUT_EVENT,
  changePasswordRequest,
  clearAuthTokens,
  getAccessToken,
  getMe,
  getRefreshToken,
  loginRequest,
  logoutRequest,
  setAuthTokens,
} from '../lib/api';
import { AuthContext } from './context';

// Module-scope helper so the mount effect never calls setState synchronously
// (react-hooks/set-state-in-effect — same pattern as Health.jsx).
async function restoreSession() {
  if (!getAccessToken() && !getRefreshToken()) return null;
  try {
    return await getMe();
  } catch {
    clearAuthTokens();
    return null;
  }
}

export default function AuthProvider({ children }) {
  const [state, setState] = useState({ status: 'loading', user: null });

  useEffect(() => {
    let cancelled = false;
    restoreSession().then((user) => {
      if (cancelled) return;
      setState(user ? { status: 'authenticated', user } : { status: 'anonymous', user: null });
    });
    const onForcedLogout = () => {
      setState({ status: 'anonymous', user: null });
    };
    window.addEventListener(AUTH_LOGOUT_EVENT, onForcedLogout);
    return () => {
      cancelled = true;
      window.removeEventListener(AUTH_LOGOUT_EVENT, onForcedLogout);
    };
  }, []);

  const value = useMemo(() => {
    async function login(identifier, password) {
      const response = await loginRequest(identifier, password);
      setAuthTokens(response);
      setState({ status: 'authenticated', user: response.user });
      return response;
    }

    async function logout() {
      const refreshToken = getRefreshToken();
      try {
        if (refreshToken) await logoutRequest();
      } catch {
        // Local session is cleared even when the server call fails (offline/expired).
      } finally {
        clearAuthTokens();
        setState({ status: 'anonymous', user: null });
      }
    }

    async function changePassword(currentPassword, newPassword) {
      const response = await changePasswordRequest(currentPassword, newPassword);
      setState((prev) => ({
        ...prev,
        user: prev.user
          ? { ...prev.user, must_change_password: response.must_change_password }
          : prev.user,
      }));
      return response;
    }

    async function refreshUser() {
      const user = await getMe();
      setState({ status: 'authenticated', user });
      return user;
    }

    return {
      status: state.status,
      user: state.user,
      login,
      logout,
      changePassword,
      refreshUser,
    };
  }, [state.status, state.user]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
