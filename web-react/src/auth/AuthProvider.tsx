import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { createContext, useCallback, useContext, useMemo, type ReactNode } from 'react';
import { api } from '@/api/client';
import { ApiError } from '@/api/errors';
import type { LogoutResponse, Me } from '@/api/types';

interface AuthState {
  user: Me | null;
  isLoading: boolean;
  isAdmin: boolean;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);
export const ME_KEY = ['auth', 'me'] as const;

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  // A 401 here just means "signed out": it must not bounce the visitor away from /login.
  const me = useQuery<Me | null>({
    queryKey: ME_KEY,
    retry: false,
    staleTime: 60_000,
    queryFn: async () => {
      try {
        return await api.get<Me>('/auth/me', { redirectOn401: false });
      } catch (e) {
        if (e instanceof ApiError && e.isUnauthenticated) return null;
        throw e;
      }
    },
  });
  const out = useMutation({
    mutationFn: () => api.post<LogoutResponse>('/auth/logout', undefined, { redirectOn401: false }),
  });

  const logout = useCallback(async () => {
    let end: string | null = null;
    try {
      end = (await out.mutateAsync()).end_session_url;
    } catch {
      /* the server session may already be gone: still clear local state */
    }
    qc.clear();
    window.location.assign(end ?? '/login');
  }, [out, qc]);

  const value = useMemo<AuthState>(
    () => ({ user: me.data ?? null, isLoading: me.isLoading, isAdmin: me.data?.role === 'admin', logout }),
    [me.data, me.isLoading, logout],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const v = useContext(AuthContext);
  if (!v) throw new Error('useAuth must be used inside <AuthProvider>');
  return v;
}
