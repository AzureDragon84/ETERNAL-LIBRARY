import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import { ApiError, apiFetch, UNAUTHORIZED_EVENT } from "@/api/client";
import type { AuthUser, LoginResponse } from "@/api/auth";
import { clearToken, getToken, onTokenChange, setToken as persistToken } from "@/auth/token";
import { errorText } from "@/lib/errors";

type AuthStatus = "loading" | "authenticated" | "anonymous" | "error";

type AuthContextValue = {
  status: AuthStatus;
  user: AuthUser | null;
  token: string | null;
  error: string | null;
  retry: () => void;
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [token, setTokenState] = useState<string | null>(() => getToken());
  const [user, setUser] = useState<AuthUser | null>(null);
  const [status, setStatus] = useState<AuthStatus>(token ? "loading" : "anonymous");
  const [authError, setAuthError] = useState<string | null>(null);

  const meQuery = useQuery({
    queryKey: ["auth", "me"],
    queryFn: () => apiFetch<AuthUser>("/auth/me"),
    enabled: Boolean(token),
    retry: false,
    staleTime: 60_000,
  });

  useEffect(
    () =>
      onTokenChange((next) => {
        setTokenState(next);
        if (!next) {
          setUser(null);
          setStatus("anonymous");
          setAuthError(null);
        }
      }),
    [],
  );

  useEffect(() => {
    if (!token) {
      setUser(null);
      setStatus("anonymous");
      setAuthError(null);
      return;
    }
    if (meQuery.isSuccess) {
      setUser(meQuery.data);
      setStatus("authenticated");
      setAuthError(null);
      return;
    }
    if (!meQuery.isError) return;

    // Only an auth rejection invalidates the token. A network failure or a
    // server 5xx must leave the stored session alone and offer a retry.
    const statusCode = meQuery.error instanceof ApiError ? meQuery.error.status : null;
    if (statusCode === 401 || statusCode === 403) {
      clearToken();
      queryClient.clear();
      setTokenState(null);
      setUser(null);
      setStatus("anonymous");
      setAuthError(null);
      return;
    }

    setUser(null);
    setStatus("error");
    setAuthError(
      meQuery.error instanceof ApiError
        ? errorText(meQuery.error, "The server could not verify your session.")
        : "Could not reach the server. Your session is still saved.",
    );
  }, [token, meQuery.isSuccess, meQuery.isError, meQuery.data, meQuery.error, queryClient]);

  const retry = useCallback(() => {
    setStatus("loading");
    setAuthError(null);
    // Reset first so an error state cannot immediately win the retry race.
    void queryClient.resetQueries({ queryKey: ["auth", "me"] });
  }, [queryClient]);

  const login = useCallback(
    async (email: string, password: string) => {
      const data = await apiFetch<LoginResponse>("/auth/login", {
        method: "POST",
        json: { email, password },
      });
      // Never let another account's cached jobs survive a fresh sign-in.
      queryClient.clear();
      persistToken(data.token);
      setTokenState(data.token);
      setUser(data.user);
      setStatus("authenticated");
      setAuthError(null);
      queryClient.setQueryData(["auth", "me"], data.user);
    },
    [queryClient],
  );

  const logout = useCallback(() => {
    clearToken();
    setTokenState(null);
    setUser(null);
    setStatus("anonymous");
    setAuthError(null);
    // Job and novel caches are user-scoped; drop them all, not just auth.
    queryClient.clear();
  }, [queryClient]);

  useEffect(() => {
    const handleUnauthorized = () => {
      clearToken();
      queryClient.clear();
    };
    window.addEventListener(UNAUTHORIZED_EVENT, handleUnauthorized);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, handleUnauthorized);
  }, [queryClient]);

  const value = useMemo(
    () => ({ status, user, token, error: authError, retry, login, logout }),
    [status, user, token, authError, retry, login, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used inside AuthProvider");
  return context;
}
