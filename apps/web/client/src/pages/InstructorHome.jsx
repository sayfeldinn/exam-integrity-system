import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { BookOpen, Loader2, LogOut, RefreshCw } from 'lucide-react';

import InterfaceSelector from '../components/InterfaceSelector.jsx';
import { useAuth } from '../auth/context.js';
import { ApiUnreachableError, getCourses } from '../lib/api.js';

async function fetchCourses(signal) {
  try {
    return { data: await getCourses(signal) };
  } catch (err) {
    if (err.name === 'AbortError') return null;
    return { error: err };
  }
}

export default function InstructorHome() {
  const navigate = useNavigate();
  const { user, logout } = useAuth();
  const [state, setState] = useState('loading');
  const [courses, setCourses] = useState([]);
  const [error, setError] = useState('');

  async function load(signal) {
    const result = await fetchCourses(signal);
    if (!result) return;
    if (result.error) {
      setError(
        result.error instanceof ApiUnreachableError
          ? result.error.message
          : result.error.message || 'Could not load courses.',
      );
      setState('error');
    } else {
      setCourses(result.data.items);
      setState('ready');
    }
  }

  useEffect(() => {
    const controller = new AbortController();
    fetchCourses(controller.signal).then((result) => {
      if (!result) return;
      if (result.error) {
        setError(result.error.message || 'Could not load courses.');
        setState('error');
      } else {
        setCourses(result.data.items);
        setState('ready');
      }
    });
    return () => controller.abort();
  }, []);

  async function handleLogout() {
    await logout();
    navigate('/student/login', { replace: true });
  }

  function retry() {
    setState('loading');
    setError('');
    load();
  }

  return (
    <div className="student-page">
      <InterfaceSelector />
      <div className="student-wrap wide">
        <div className="account-bar">
          <div>
            <strong>{user?.full_name}</strong>
            <small>Instructor · {user?.email}</small>
          </div>
          <button type="button" className="btn btn-outline btn-small" onClick={handleLogout}>
            <LogOut size={14} aria-hidden="true" /> Sign out
          </button>
        </div>

        <div className="logo-tile">
          <BookOpen size={26} />
        </div>
        <h1>Instructor Portal</h1>
        <p className="student-tag">Your assigned courses</p>

        <div className="panel">
          {state === 'loading' && (
            <p className="inline-status" role="status">
              <Loader2 size={18} className="spin" aria-hidden="true" /> Loading your courses…
            </p>
          )}
          {state === 'error' && (
            <div className="notice bad" role="alert">
              <strong>{error}</strong>
              <span>
                <button type="button" className="btn btn-outline btn-small" onClick={retry}>
                  <RefreshCw size={13} aria-hidden="true" /> Try again
                </button>
              </span>
            </div>
          )}
          {state === 'ready' && courses.length === 0 && (
            <p className="student-tag">You are not assigned as an instructor to any course yet.</p>
          )}
          {state === 'ready' && courses.length > 0 && (
            <ul className="course-list">
              {courses.map((course) => (
                <li key={course.id}>
                  <strong>{course.course_code}</strong>
                  <span>{course.name}</span>
                  <small>{course.department}</small>
                </li>
              ))}
            </ul>
          )}
          <p className="login-help">
            Course, exam, and enrollment management screens will be added in a later milestone.
          </p>
        </div>
      </div>
    </div>
  );
}
