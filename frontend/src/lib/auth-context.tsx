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
import { apiRequest, getStoredToken, setStoredToken } from "@/lib/api";
import type { SessionData } from "@/lib/types";

interface AuthContextValue {
  session: SessionData | null;
  loading: boolean;
  hasPermission: (code: string) => boolean;
  refreshSession: () => Promise<SessionData | null>;
  establishSession: (token: string, initialSession: SessionData) => void;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [session, setSession] = useState<SessionData | null>(null);
  const [loading, setLoading] = useState(true);

  const refreshSession = useCallback(async (): Promise<SessionData | null> => {
    const token = getStoredToken();
    if (!token) {
      setSession(null);
      setLoading(false);
      return null;
    }
    try {
      const data = await apiRequest<SessionData>("/api/v1/auth/me");
      setSession(data);
      return data;
    } catch {
      setStoredToken(null);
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
    (token: string, initialSession: SessionData) => {
      setStoredToken(token);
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
      setStoredToken(null);
      setSession(null);
      router.replace("/login");
    }
  }, [router]);

  const hasPermission = useCallback(
    (code: string) => {
      if (!session) return false;
      return session.permissions.includes(code);
    },
    [session]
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
