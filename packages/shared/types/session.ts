export type ExamStatus = "draft" | "published" | "cancelled";

export type SessionStatus = "waiting" | "in_progress" | "submitted" | "terminated";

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
