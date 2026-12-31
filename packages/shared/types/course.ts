export interface Course {
  id: string;
  course_code: string;
  name: string;
  department: string;
  created_at: string;
  updated_at: string;
}

export interface CourseCreate {
  course_code: string;
  name: string;
  department: string;
}

export interface CourseUpdate {
  course_code?: string;
  name?: string;
  department?: string;
}

export interface CourseListResponse {
  items: Course[];
}

export interface InstructorAssignmentRequest {
  instructor_user_id: string;
}

export interface InstructorAssignment {
  course_id: string;
  instructor_user_id: string;
  created_at: string;
}

export interface InstructorListResponse {
  items: InstructorAssignment[];
}

export interface CourseEnrollmentRequest {
  student_user_id: string;
}

export interface CourseEnrollment {
  course_id: string;
  student_user_id: string;
  created_at: string;
}
