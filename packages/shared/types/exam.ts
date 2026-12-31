import type { ExamStatus } from "./session";

export type { ExamStatus };

export interface Exam {
  id: string;
  course_id: string;
  exam_code: string;
  title: string;
  status: ExamStatus;
  scheduled_start_at: string;
  scheduled_end_at: string;
  created_by: string;
  published_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ExamCreate {
  exam_code: string;
  title: string;
  scheduled_start_at: string;
  scheduled_end_at: string;
}

export interface ExamUpdate {
  exam_code?: string;
  title?: string;
  scheduled_start_at?: string;
  scheduled_end_at?: string;
}

export interface ExamListResponse {
  items: Exam[];
}

export interface ExamPublishResponse {
  exam: Exam;
  enrolled_count: number;
}

export interface ExamEnrollmentRequest {
  student_user_id: string;
}

export interface ExamEnrollment {
  exam_id: string;
  student_user_id: string;
  created_at: string;
}

export interface ProctorAssignmentRequest {
  proctor_user_id: string;
}

export interface ProctorAssignment {
  exam_id: string;
  proctor_user_id: string;
  assigned_by: string;
  created_at: string;
}

export interface ProctorAssignmentListResponse {
  items: ProctorAssignment[];
}
