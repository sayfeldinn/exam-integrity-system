/**
 * Typed API client for the Exam Integrity System backend (contract v0.5.0).
 *
 * Consumes the frozen contract (docs/API_CONTRACT.md) and the canonical shared
 * types (packages/shared/types) — type-only imports, so the existing JSX app
 * needs no TypeScript migration. Base URL comes from VITE_API_URL; the browser
 * reaches the API directly (no server proxy; CORS configured on the API).
 */
export type {
  ExamSession,
  SessionStatus,
  ExamStatus,
} from '../../../../../packages/shared/types/session';
export type {
  Violation,
  ViolationStatus,
  ViolationType,
  VerificationStatus,
  VerificationType,
} from '../../../../../packages/shared/types/violation';
export type {
  User,
  UserRole,
  StudentProfile,
  StudentProfileResponse,
  StudentProfileUpdate,
} from '../../../../../packages/shared/types/user';
export type {
  AiEvent,
  AiEventSource,
  AiEventType,
} from '../../../../../packages/shared/types/ai-event';
export type {
  AuthTokens,
  LoginRequest,
  LoginResponse,
  RefreshRequest,
  RefreshResponse,
  LogoutRequest,
  ChangePasswordRequest,
  ChangePasswordResponse,
  MessageResponse,
} from '../../../../../packages/shared/types/auth';
export type {
  Course,
  CourseCreate,
  CourseUpdate,
  CourseListResponse,
  InstructorAssignmentRequest,
  InstructorAssignment,
  InstructorListResponse,
  CourseEnrollmentRequest,
  CourseEnrollment as CourseEnrollmentResponse,
} from '../../../../../packages/shared/types/course';
export type {
  Exam,
  ExamCreate,
  ExamUpdate,
  ExamListResponse,
  ExamPublishResponse,
  ExamEnrollmentRequest,
  ExamEnrollment,
  ProctorAssignmentRequest,
  ProctorAssignment,
  ProctorAssignmentListResponse,
} from '../../../../../packages/shared/types/exam';
export type {
  StudentExamItem,
  StudentExamListResponse,
  RosterStudent,
  RosterListResponse,
  IdentityVerification,
  FaceReferenceResponse,
} from '../../../../../packages/shared/types/enrollment';
export type {
  LivenessAction,
  LivenessEvent,
  LivenessProof,
  LivenessChallenge,
  PresenceEventType,
  PresenceEventRequest,
  PresenceEventResponse,
} from '../../../../../packages/shared/types/liveness';

export const API_URL: string = import.meta.env.VITE_API_URL ?? 'http://localhost:8000';

export interface HealthResponse {
  status: 'ok' | 'degraded';
  database: string;
}

/** The API host did not respond at all (down, wrong port, CORS block, network). */
export class ApiUnreachableError extends Error {
  constructor(url: string) {
    super(`Could not reach the API at ${url}. Is the backend running?`);
    this.name = 'ApiUnreachableError';
  }
}

/** Non-2xx HTTP response with the parsed FastAPI `detail` message. */
export class ApiError extends Error {
  constructor(
    public status: number,
    public detail: string,
  ) {
    super(detail || `Request failed with HTTP ${status}`);
    this.name = 'ApiError';
  }
}

const ACCESS_TOKEN_KEY = 'exam_integrity.access_token';
const REFRESH_TOKEN_KEY = 'exam_integrity.refresh_token';
export const AUTH_LOGOUT_EVENT = 'exam-integrity:logout';

function storageGet(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function storageSet(key: string, value: string | null): void {
  try {
    if (value === null) window.localStorage.removeItem(key);
    else window.localStorage.setItem(key, value);
  } catch {
    // Storage unavailable (private mode/quota): tokens remain in memory only
    // for this page load via the module variables below.
  }
}

// In-memory fallback for environments where localStorage is unavailable.
let memoryAccessToken: string | null = null;
let memoryRefreshToken: string | null = null;

export function getAccessToken(): string | null {
  return memoryAccessToken ?? storageGet(ACCESS_TOKEN_KEY);
}

export function getRefreshToken(): string | null {
  return memoryRefreshToken ?? storageGet(REFRESH_TOKEN_KEY);
}

export function setAuthTokens(tokens: Pick<AuthTokens, 'access_token' | 'refresh_token'>): void {
  memoryAccessToken = tokens.access_token;
  memoryRefreshToken = tokens.refresh_token;
  storageSet(ACCESS_TOKEN_KEY, tokens.access_token);
  storageSet(REFRESH_TOKEN_KEY, tokens.refresh_token);
}

export function clearAuthTokens(): void {
  memoryAccessToken = null;
  memoryRefreshToken = null;
  storageSet(ACCESS_TOKEN_KEY, null);
  storageSet(REFRESH_TOKEN_KEY, null);
}

function emitLogout(): void {
  clearAuthTokens();
  window.dispatchEvent(new Event(AUTH_LOGOUT_EVENT));
}

function detailFromPayload(payload: unknown, fallback: string): string {
  if (payload && typeof payload === 'object' && 'detail' in payload) {
    const detail = payload.detail;
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) {
      const parts = detail
        .map((item) => {
          if (item && typeof item === 'object' && 'msg' in item) return String(item.msg);
          return JSON.stringify(item);
        })
        .filter(Boolean);
      if (parts.length) return parts.join('; ');
    }
  }
  return fallback;
}

async function parseError(res: Response): Promise<ApiError> {
  let detail = `Request failed with HTTP ${res.status}`;
  try {
    const payload = await res.json();
    detail = detailFromPayload(payload, detail);
  } catch {
    // Non-JSON error body; keep the HTTP fallback message.
  }
  return new ApiError(res.status, detail);
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  /** Re-evaluated on every attempt so a retried request can use rotated tokens. */
  bodyFactory?: () => unknown;
  formData?: FormData;
  auth?: boolean;
  signal?: AbortSignal;
  retryOn401?: boolean;
}

async function rawFetch(url: string, init: RequestInit): Promise<Response> {
  try {
    return await fetch(url, init);
  } catch {
    // fetch rejects on network failure AND on CORS blocks — both mean
    // "unreachable from the browser" for the caller.
    throw new ApiUnreachableError(url);
  }
}

// Single-flight refresh so parallel 401s do not rotate the refresh token twice.
let refreshPromise: Promise<RefreshResponse> | null = null;

async function refreshTokens(): Promise<RefreshResponse> {
  if (refreshPromise) return refreshPromise;
  const refreshToken = getRefreshToken();
  if (!refreshToken) {
    throw new ApiError(401, 'Session expired — please sign in again');
  }
  refreshPromise = (async () => {
    const url = `${API_URL}/api/v1/auth/refresh`;
    const res = await rawFetch(url, {
      method: 'POST',
      headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: refreshToken }),
    });
    if (!res.ok) throw await parseError(res);
    const data = (await res.json()) as RefreshResponse;
    setAuthTokens(data);
    return data;
  })();
  try {
    return await refreshPromise;
  } finally {
    refreshPromise = null;
  }
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const {
    method = 'GET',
    body,
    bodyFactory,
    formData,
    auth = true,
    signal,
    retryOn401 = true,
  } = options;
  const url = `${API_URL}${path}`;

  const makeInit = (): RequestInit => {
    const resolvedBody = bodyFactory ? bodyFactory() : body;
    const headers: Record<string, string> = { Accept: 'application/json' };
    if (resolvedBody !== undefined) headers['Content-Type'] = 'application/json';
    const token = getAccessToken();
    if (auth && token) headers.Authorization = `Bearer ${token}`;
    const init: RequestInit = { method, headers, signal };
    if (resolvedBody !== undefined) init.body = JSON.stringify(resolvedBody);
    if (formData !== undefined) init.body = formData;
    return init;
  };

  let res = await rawFetch(url, makeInit());
  if (res.status === 401 && auth && retryOn401 && getRefreshToken()) {
    try {
      await refreshTokens();
    } catch {
      emitLogout();
      throw await parseError(res);
    }
    res = await rawFetch(url, makeInit());
  }
  if (res.status === 401 && auth) emitLogout();
  if (!res.ok) throw await parseError(res);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

/** GET /api/v1/health — public, no auth (contract: docs/API_CONTRACT.md). */
export function getHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return request<HealthResponse>('/api/v1/health', { auth: false, signal });
}

// --- Auth (M1-02/M1-03) -----------------------------------------------------

export function loginRequest(identifier: string, password: string): Promise<LoginResponse> {
  return request<LoginResponse>('/api/v1/auth/login', {
    method: 'POST',
    body: { identifier, password } satisfies LoginRequest,
    auth: false,
  });
}

export function refreshRequest(refreshToken: string): Promise<RefreshResponse> {
  return request<RefreshResponse>('/api/v1/auth/refresh', {
    method: 'POST',
    body: { refresh_token: refreshToken } satisfies RefreshRequest,
    auth: false,
  });
}

export function logoutRequest(): Promise<MessageResponse> {
  return request<MessageResponse>('/api/v1/auth/logout', {
    method: 'POST',
    // Read the token per attempt: if the access token expires, the request
    // layer rotates the refresh token first and logout must revoke the new one.
    bodyFactory: () => ({ refresh_token: getRefreshToken() ?? '' }) satisfies LogoutRequest,
  });
}

export function getMe(signal?: AbortSignal): Promise<User> {
  return request<User>('/api/v1/auth/me', { signal });
}

export function changePasswordRequest(
  currentPassword: string,
  newPassword: string,
): Promise<ChangePasswordResponse> {
  return request<ChangePasswordResponse>('/api/v1/auth/change-password', {
    method: 'POST',
    body: { current_password: currentPassword, new_password: newPassword },
  });
}

// --- Students / enrollment (M1-07/M1-10) -----------------------------------

export function getMyStudentProfile(signal?: AbortSignal): Promise<StudentProfileResponse> {
  return request<StudentProfileResponse>('/api/v1/students/me', { signal });
}

export function updateMyStudentProfile(
  update: StudentProfileUpdate,
): Promise<StudentProfileResponse> {
  return request<StudentProfileResponse>('/api/v1/students/me', {
    method: 'PATCH',
    body: update,
  });
}

export function getMyExams(signal?: AbortSignal): Promise<StudentExamListResponse> {
  return request<StudentExamListResponse>('/api/v1/students/me/exams', { signal });
}

export function enrollFaceReference(
  file: Blob,
  filename = 'enrollment.jpg',
): Promise<FaceReferenceResponse> {
  const form = new FormData();
  form.append('file', file, filename);
  return request<FaceReferenceResponse>('/api/v1/enrollment/face-reference', {
    method: 'POST',
    formData: form,
  });
}

// --- Exam sessions, liveness & exam-entry verification (M2) ----------------

export function createExamSession(examId: string): Promise<ExamSession> {
  return request<ExamSession>(`/api/v1/exams/${examId}/sessions`, { method: 'POST' });
}

export function createLivenessChallenge(sessionId: string): Promise<LivenessChallenge> {
  return request<LivenessChallenge>(`/api/v1/sessions/${sessionId}/liveness-challenges`, {
    method: 'POST',
  });
}

export function getIdentityVerification(
  sessionId: string,
  signal?: AbortSignal,
  verificationType: 'exam_entry' | 'periodic' = 'exam_entry',
): Promise<IdentityVerification> {
  const query =
    verificationType && verificationType !== 'exam_entry'
      ? `?verification_type=${encodeURIComponent(verificationType)}`
      : '';
  return request<IdentityVerification>(
    `/api/v1/sessions/${sessionId}/identity-verification${query}`,
    { signal },
  );
}

// --- Session lifecycle & continuous re-verification (M3) --------------------

export function startExamSession(sessionId: string): Promise<ExamSession> {
  return request<ExamSession>(`/api/v1/sessions/${sessionId}/start`, { method: 'POST' });
}

export function submitExamSession(sessionId: string): Promise<ExamSession> {
  return request<ExamSession>(`/api/v1/sessions/${sessionId}/submit`, { method: 'POST' });
}

export function submitPeriodicReverification(
  sessionId: string,
  file: Blob,
  filename = 'recheck.jpg',
): Promise<IdentityVerification> {
  const form = new FormData();
  form.append('file', file, filename);
  return request<IdentityVerification>(`/api/v1/sessions/${sessionId}/reverification`, {
    method: 'POST',
    formData: form,
  });
}

export function createPresenceEvent(
  sessionId: string,
  payload: PresenceEventRequest,
): Promise<PresenceEventResponse> {
  return request<PresenceEventResponse>(`/api/v1/sessions/${sessionId}/presence-events`, {
    method: 'POST',
    body: payload,
  });
}

export function submitIdentityVerification(
  sessionId: string,
  payload: {
    file: Blob;
    challengeId: string;
    proof: LivenessProof;
    filename?: string;
  },
): Promise<IdentityVerification> {
  const form = new FormData();
  form.append('file', payload.file, payload.filename ?? 'liveness.jpg');
  form.append('challenge_id', payload.challengeId);
  form.append('proof', JSON.stringify(payload.proof));
  return request<IdentityVerification>(`/api/v1/sessions/${sessionId}/identity-verification`, {
    method: 'POST',
    formData: form,
  });
}

// --- Courses (M1-06) -------------------------------------------------------

export function getCourses(signal?: AbortSignal): Promise<CourseListResponse> {
  return request<CourseListResponse>('/api/v1/courses', { signal });
}

export function createCourse(payload: CourseCreate): Promise<Course> {
  return request<Course>('/api/v1/courses', { method: 'POST', body: payload });
}

export function updateCourse(courseId: string, payload: CourseUpdate): Promise<Course> {
  return request<Course>(`/api/v1/courses/${courseId}`, { method: 'PATCH', body: payload });
}

// --- Role helpers ----------------------------------------------------------

export type RoleHome = '/student/verify' | '/instructor' | '/proctor/dashboard';

/** Landing path for the user's highest-priority role. */
export function roleHome(user: Pick<User, 'roles'> | null | undefined): RoleHome {
  const roles = user?.roles ?? [];
  if (roles.includes('student')) return '/student/verify';
  if (roles.includes('instructor')) return '/instructor';
  return '/proctor/dashboard';
}
