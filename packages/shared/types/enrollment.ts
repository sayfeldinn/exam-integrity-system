import type { ExamStatus, SessionStatus } from "./session";
import type { StudentProfileResponse, StudentProfileUpdate } from "./user";

export type { StudentProfileResponse, StudentProfileUpdate };

export type VerificationType = "enrollment" | "exam_entry" | "periodic";
export type VerificationStatus = "passed" | "failed" | "needs_review";

export interface StudentExamItem {
  exam_id: string;
  exam_code: string;
  title: string;
  course_id: string;
  course_code: string;
  course_name: string;
  status: ExamStatus;
  scheduled_start_at: string;
  scheduled_end_at: string;
  published_at: string | null;
  enrolled_at: string;
  session_id: string | null;
  session_status: SessionStatus | null;
}

export interface StudentExamListResponse {
  items: StudentExamItem[];
}

export interface RosterStudent {
  student_user_id: string;
  student_code: string;
  full_name: string;
  email: string;
  faculty: string | null;
  academic_year: number | null;
  enrolled_at: string;
}

export interface RosterListResponse {
  items: RosterStudent[];
}

export interface IdentityVerification {
  id: string;
  student_user_id: string;
  face_reference_id: string | null;
  exam_session_id: string | null;
  verification_type: VerificationType;
  status: VerificationStatus;
  confidence_score: number | null;
  model_version: string | null;
  verified_at: string;
  reviewed_by: string | null;
  reviewed_at: string | null;
  created_at: string;
}

export interface FaceReferenceResponse {
  id: string;
  student_user_id: string;
  model_version: string;
  is_active: boolean;
  created_at: string;
  verification: IdentityVerification;
}
