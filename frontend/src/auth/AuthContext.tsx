import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import * as api from '../api/client';
import { ApiError, setTokenGetter } from '../api/client';
import type { User } from '../api/types';

const TOKEN_STORAGE_KEY = 'devgate.token';

interface AuthState {
  token: string | null;
  user: User | null;
  /** True while we are restoring a session (validating a stored token). */
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthState | null>(null);

function readStoredToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() => readStoredToken());
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState<boolean>(() => readStoredToken() !== null);

  // Keep the latest token in a ref so the API client can read it synchronously.
  const tokenRef = useRef<string | null>(token);
  tokenRef.current = token;

  useEffect(() => {
    setTokenGetter(() => tokenRef.current);
  }, []);

  const persistToken = useCallback((next: string | null) => {
    tokenRef.current = next;
    setToken(next);
    try {
      if (next) localStorage.setItem(TOKEN_STORAGE_KEY, next);
      else localStorage.removeItem(TOKEN_STORAGE_KEY);
    } catch {
      // localStorage unavailable (private mode) — session stays in-memory only.
    }
  }, []);

  const logout = useCallback(() => {
    persistToken(null);
    setUser(null);
  }, [persistToken]);

  // On mount (or when a token appears), fetch the current user to validate it.
  useEffect(() => {
    let cancelled = false;
    if (!token) {
      setUser(null);
      setLoading(false);
      return;
    }
    setLoading(true);
    api
      .me()
      .then((u) => {
        if (!cancelled) setUser(u);
      })
      .catch((err) => {
        if (cancelled) return;
        // Stale/expired token: clear it.
        if (err instanceof ApiError && err.status === 401) {
          persistToken(null);
        }
        setUser(null);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [token, persistToken]);

  const doLogin = useCallback(
    async (email: string, password: string) => {
      const tok = await api.login({ email, password });
      persistToken(tok.access_token);
      const u = await api.me();
      setUser(u);
    },
    [persistToken],
  );

  const doRegister = useCallback(
    async (email: string, password: string) => {
      await api.register({ email, password });
      // Auto-login after successful registration.
      const tok = await api.login({ email, password });
      persistToken(tok.access_token);
      const u = await api.me();
      setUser(u);
    },
    [persistToken],
  );

  const value = useMemo<AuthState>(
    () => ({
      token,
      user,
      loading,
      login: doLogin,
      register: doRegister,
      logout,
    }),
    [token, user, loading, doLogin, doRegister, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used within an <AuthProvider>');
  }
  return ctx;
}

/** Route guard: redirects to /login when there is no active session. */
export function ProtectedRoute({ children }: { children: ReactNode }) {
  const { token, user, loading } = useAuth();
  const location = useLocation();

  if (token && loading) {
    return (
      <div className="center-screen">
        <div className="spinner" aria-label="Loading session" />
      </div>
    );
  }

  if (!token || !user) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }

  return <>{children}</>;
}
