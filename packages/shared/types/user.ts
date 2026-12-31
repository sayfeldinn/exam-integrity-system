export type UserRole = "student" | "instructor" | "proctor";

export interface User {
  id: string;
  full_name: string;
  email: string;
  is_active: boolean;
  must_change_password: boolean;
  last_login_at: string | null;
  created_at: string;
  updated_at: string;
  roles: UserRole[];
}

/** @deprecated Use `User` (API responses always include `roles`). */
export type UserWithRoles = User;

export interface StudentProfile {
  user_id: string;
  student_code: string;
  faculty: string | null;
  academic_year: number | null;
}

export interface StudentProfileResponse extends StudentProfile {
  full_name: string;
  email: string;
}

export interface StudentProfileUpdate {
  faculty?: string | null;
  academic_year?: number | null;
}
