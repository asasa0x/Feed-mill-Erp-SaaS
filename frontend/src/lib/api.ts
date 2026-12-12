export const API_BASE =
  (process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:5000").replace(
    /\/+$/,
    ""
  );

const TOKEN_STORAGE_KEY = "fm_erp_access_token";
const REFRESH_STORAGE_KEY = "fm_erp_refresh_token";
const SESSION_CACHE_KEY = "fm_erp_session_cache";

export class ApiError extends Error {
  status: number;
  code: string;
  details?: Array<{ field: string; message: string }>;

  constructor(
    status: number,
    code: string,
    message: string,
    details?: Array<{ field: string; message: string }>
  ) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return (
      window.localStorage.getItem(TOKEN_STORAGE_KEY) ||
      window.sessionStorage.getItem(TOKEN_STORAGE_KEY)
    );
  } catch {
    return null;
  }
}

export function getStoredRefreshToken(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage.getItem(REFRESH_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredRefreshToken(token: string | null): void {
  if (typeof window === "undefined") return;
  try {
    if (token) {
      window.localStorage.setItem(REFRESH_STORAGE_KEY, token);
    } else {
      window.localStorage.removeItem(REFRESH_STORAGE_KEY);
    }
  } catch {
    // Ignore storage quota errors
  }
}

export function setStoredToken(token: string | null): void {
  if (typeof window === "undefined") return;
  try {
    if (token) {
      window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
      window.sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
      // Lightweight non-sensitive cookie indicator for Next.js middleware route gating
      document.cookie = "fm_erp_logged_in=1; Path=/; Max-Age=2592000; SameSite=Lax";
    } else {
      window.localStorage.removeItem(TOKEN_STORAGE_KEY);
      window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
      window.sessionStorage.removeItem(SESSION_CACHE_KEY);
      document.cookie =
        "fm_erp_logged_in=; Path=/; Expires=Thu, 01 Jan 1970 00:00:00 GMT; SameSite=Lax";
    }
  } catch {
    // Ignore storage errors
  }
}

export function clearAllAuthStorage(): void {
  setStoredToken(null);
  setStoredRefreshToken(null);
}

let activeRefreshPromise: Promise<string | null> | null = null;

/**
 * Single-flight silent token refresh. Deduplicates concurrent 401 refresh attempts
 * so parallel API calls smoothly retry with one rotated token pair.
 */
export async function refreshAccessToken(): Promise<string | null> {
  if (typeof window === "undefined") return null;
  if (activeRefreshPromise) return activeRefreshPromise;

  activeRefreshPromise = (async () => {
    try {
      const storedRefresh = getStoredRefreshToken();
      const res = await fetch(`${API_BASE}/api/v1/auth/refresh`, {
        method: "POST",
        headers: {
          Accept: "application/json",
          "Content-Type": "application/json",
        },
        credentials: "include",
        body: JSON.stringify(
          storedRefresh ? { refresh_token: storedRefresh } : {}
        ),
      });
      if (!res.ok) {
        return null;
      }
      const data = (await res.json().catch(() => ({}))) as {
        access_token?: string;
        refresh_token?: string;
      };
      if (!data.access_token) return null;
      setStoredToken(data.access_token);
      if (data.refresh_token) {
        setStoredRefreshToken(data.refresh_token);
      }
      return data.access_token;
    } catch {
      return null;
    } finally {
      activeRefreshPromise = null;
    }
  })();

  return activeRefreshPromise;
}

function redirectToLoginOnExpired(): void {
  if (typeof window === "undefined") return;
  const path = window.location.pathname || "";
  if (
    path.startsWith("/login") ||
    path.startsWith("/register") ||
    path.startsWith("/reset-password")
  ) {
    return;
  }
  window.location.replace("/login?expired=1");
}

export async function apiRequest<T>(
  path: string,
  options: {
    method?: string;
    body?: unknown;
    token?: string | null;
    skipAuth?: boolean;
    _retriedAfterRefresh?: boolean;
  } = {}
): Promise<T> {
  const {
    method = "GET",
    body,
    token,
    skipAuth = false,
    _retriedAfterRefresh = false,
  } = options;
  const headers: Record<string, string> = {
    Accept: "application/json",
  };
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  if (!skipAuth) {
    const activeToken = token ?? getStoredToken();
    if (activeToken) {
      headers["Authorization"] = `Bearer ${activeToken}`;
    }
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      credentials: "include",
    });
  } catch {
    throw new ApiError(
      0,
      "NETWORK_ERROR",
      "Unable to connect to the server. Please check your connection and try again."
    );
  }

  const contentType = response.headers.get("content-type") || "";
  const data = contentType.includes("application/json")
    ? await response.json().catch(() => ({}))
    : {};

  if (!response.ok) {
    const errObj = data?.error || {};
    const errCode = (errObj.code as string) || "REQUEST_FAILED";

    // Transparently refresh and retry once on expired/missing access token
    if (
      !skipAuth &&
      !_retriedAfterRefresh &&
      response.status === 401 &&
      path !== "/api/v1/auth/logout" &&
      path !== "/api/v1/auth/refresh" &&
      (errCode === "TOKEN_EXPIRED" ||
        errCode === "AUTH_REQUIRED" ||
        errCode === "INVALID_TOKEN")
    ) {
      const freshToken = await refreshAccessToken();
      if (freshToken) {
        return apiRequest<T>(path, {
          method,
          body,
          token: freshToken,
          skipAuth,
          _retriedAfterRefresh: true,
        });
      }
      clearAllAuthStorage();
      redirectToLoginOnExpired();
    }

    const details = Array.isArray(errObj.details)
      ? (errObj.details as Array<{ field: string; message: string }>)
      : undefined;
    let message: string =
      errObj.message || `Request failed with status ${response.status}`;
    if (
      details &&
      details.length > 0 &&
      message === "Request payload validation failed."
    ) {
      message = details
        .map((d) => (d.field ? `${d.field}: ${d.message}` : d.message))
        .join("; ");
    }
    throw new ApiError(response.status, errCode, message, details);
  }

  return data as T;
}
