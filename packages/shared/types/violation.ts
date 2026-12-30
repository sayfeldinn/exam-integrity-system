export type ViolationType =
  | "phone"
  | "person"
  | "face_loss"
  | "head_turn"
  | "voice"
  | "noise"
  | "screen_leave";

export type ViolationStatus = "suspected" | "confirmed" | "dismissed";

export interface Violation {
  id: string;
  exam_session_id: string;
  status: ViolationStatus;
  is_flagged: boolean;
  flagged_by: string | null;
  flagged_at: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
  created_at: string;
  updated_at: string;
}
