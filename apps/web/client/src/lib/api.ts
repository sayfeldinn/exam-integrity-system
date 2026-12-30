/**
 * Typed API client for the Exam Integrity System backend.
 *
 * M0-19/M0-23: consumes the frozen contract (docs/API_CONTRACT.md) and the
 * canonical shared types (packages/shared/types) — type-only imports, so the
 * existing JSX app needs no TypeScript migration.
 *
 * Base URL comes from VITE_API_URL (see .env.example); the browser must reach
 * this URL directly — no server proxy (M0-24 CORS verification).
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
} from '../../../../../packages/shared/types/violation';
export type { User, UserRole, StudentProfile } from '../../../../../packages/shared/types/user';
export type {
  AiEvent,
  AiEventSource,
  AiEventType,
} from '../../../../../packages/shared/types/ai-event';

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

async function request<T>(path: string, signal?: AbortSignal): Promise<T> {
  const url = `${API_URL}${path}`;
  let res: Response;
  try {
    res = await fetch(url, { signal, headers: { Accept: 'application/json' } });
  } catch {
    // fetch rejects on network failure AND on CORS blocks — both mean
    // "unreachable from the browser" for the caller.
    throw new ApiUnreachableError(url);
  }
  if (!res.ok) {
    throw new Error(`API ${url} responded with ${res.status} ${res.statusText}`);
  }
  return (await res.json()) as T;
}

/** GET /api/v1/health — public, no auth (contract: docs/API_CONTRACT.md). */
export function getHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return request<HealthResponse>('/api/v1/health', signal);
}

// Contract types for the schema are re-exported above. Endpoint helpers for
// sessions/violations will be added in M1 together with the API routers.
