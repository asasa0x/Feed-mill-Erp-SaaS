"use client";

import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import { useRouter } from "next/navigation";
import {
  apiRequest,
  clearAllAuthStorage,
  getStoredRefreshToken,
  getStoredToken,
  refreshAccessToken,
  setStoredRefreshToken,
  setStoredToken,
} from "@/lib/api";
import type { SessionData } from "@/lib/types";

interface AuthContextValue {
  session: SessionData | null;
  loading: boolean;
  hasPermission: (code: string) => boolean;
  refreshSession: () => Promise<SessionData | null>;
  establishSession: (token: string, initialSession: SessionData, refreshToken?: string | null) => void;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);
const SESSION_CACHE_KEY = "fm_erp_session_cache";

function readCachedSession(): SessionData | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.sessionStorage.getItem(SESSION_CACHE_KEY);
    return raw ? (JSON.parse(raw) as SessionData) : null;
  } catch {
    return null;
  }
}

function writeCachedSession(data: SessionData | null): void {
  if (typeof window === "undefined") return;
  try {
    if (data) {
      window.sessionStorage.setItem(SESSION_CACHE_KEY, JSON.stringify(data));
    } else {
      window.sessionStorage.removeItem(SESSION_CACHE_KEY);
    }
  } catch {
    // Ignore storage quota errors
  }
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [session, setSession] = useState<SessionData | null>(null);
  const [loading, setLoading] = useState(true);

  const refreshSession = useCallback(async (): Promise<SessionData | null> => {
    let token = getStoredToken();
    if (!token && getStoredRefreshToken()) {
      token = await refreshAccessToken();
    }
    if (!token) {
      writeCachedSession(null);
      setSession(null);
      setLoading(false);
      return null;
    }
    // Instant hydration from sessionStorage while revalidating live against /api/v1/auth/me
    const cached = readCachedSession();
    if (cached) {
      setSession(cached);
      setLoading(false);
    }
    try {
      const data = await apiRequest<SessionData>("/api/v1/auth/me");
      writeCachedSession(data);
      setSession(data);
      return data;
    } catch {
      clearAllAuthStorage();
      writeCachedSession(null);
      setSession(null);
      return null;
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshSession();
  }, [refreshSession]);

  const establishSession = useCallback(
    (token: string, initialSession: SessionData, refreshToken?: string | null) => {
      setStoredToken(token);
      if (refreshToken) {
        setStoredRefreshToken(refreshToken);
      }
      writeCachedSession(initialSession);
      setSession(initialSession);
      setLoading(false);
    },
    []
  );

  const logout = useCallback(async () => {
    try {
      if (getStoredToken()) {
        await apiRequest("/api/v1/auth/logout", { method: "POST" });
      }
    } catch {
      // Clear local session even if server already invalidated the token
    } finally {
      clearAllAuthStorage();
      writeCachedSession(null);
      setSession(null);
      router.replace("/login");
    }
  }, [router]);

  const permissionSet = useMemo(
    () => new Set(session?.permissions ?? []),
    [session]
  );

  const hasPermission = useCallback(
    (code: string) => permissionSet.has(code),
    [permissionSet]
  );

  const value = useMemo(
    () => ({
      session,
      loading,
      hasPermission,
      refreshSession,
      establishSession,
      logout,
    }),
    [session, loading, hasPermission, refreshSession, establishSession, logout]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
