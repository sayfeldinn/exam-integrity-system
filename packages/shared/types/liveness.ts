import type { SessionStatus } from "./session";

export type { SessionStatus };

export type LivenessAction = "blink_twice" | "turn_head_left" | "turn_head_right";

export interface LivenessEvent {
  action: LivenessAction;
  started_at: string;
  completed_at: string;
}

export interface LivenessProof {
  challenge_id: string;
  events: LivenessEvent[];
  fps: number;
  completed_at: string;
}

export interface LivenessChallenge {
  challenge_id: string;
  exam_session_id: string;
  actions: LivenessAction[];
  issued_at: string;
  expires_at: string;
  ttl_seconds: number;
}

export interface ExamSession {
  id: string;
  exam_id: string;
  student_user_id: string;
  status: SessionStatus;
  started_at: string | null;
  ended_at: string | null;
  created_at: string;
  updated_at: string;
}
