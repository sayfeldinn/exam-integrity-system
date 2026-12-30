export type AiEventSource = "vision" | "audio" | "client";

export type AiEventType =
  | "phone_detected"
  | "multiple_faces"
  | "face_absent"
  | "head_turn"
  | "voice_detected"
  | "tab_switch";

export interface AiEvent {
  id: string;
  exam_session_id: string;
  source: AiEventSource;
  event_type: AiEventType;
  confidence_score: number | null;
  model_version: string | null;
  occurred_at: string;
  received_at: string;
  idempotency_key: string;
}
