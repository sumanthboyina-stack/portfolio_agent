export type Role = 'admin' | 'member';

export interface Me {
  email_masked: string;
  role: Role;
  display_name: string;
}

export interface LogoutResponse {
  end_session_url: string | null;
}
