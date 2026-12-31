import type { User, UserRole, UserWithRoles } from "./user";

export type { UserRole, User, UserWithRoles };

export interface AuthTokens {
  access_token: string;
  refresh_token: string;
  token_type: "bearer";
  expires_in: number;
}

export interface LoginRequest {
  identifier: string;
  password: string;
}

export interface LoginResponse extends AuthTokens {
  must_change_password: boolean;
  user: User;
}

export interface RefreshRequest {
  refresh_token: string;
}

export interface RefreshResponse extends AuthTokens {
  must_change_password: boolean;
  user: User;
}

export interface LogoutRequest {
  refresh_token: string;
}

export interface ChangePasswordRequest {
  current_password: string;
  new_password: string;
}

export interface ChangePasswordResponse {
  message: string;
  must_change_password: boolean;
}

export interface MessageResponse {
  message: string;
}
