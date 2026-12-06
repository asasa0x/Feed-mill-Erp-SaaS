export const API_BASE =
  (process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:5000").replace(
    /\/+$/,
    ""
  );

const TOKEN_STORAGE_KEY = "fm_erp_access_token";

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
  return window.sessionStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setStoredToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) {
    window.sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
    // Lightweight non-sensitive cookie indicator for Next.js middleware route gating
    document.cookie = "fm_erp_logged_in=1; Path=/; SameSite=Lax";
  } else {
    window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
    document.cookie =
      "fm_erp_logged_in=; Path=/; Expires=Thu, 01 Jan 1970 00:00:00 GMT; SameSite=Lax";
  }
}

export async function apiRequest<T>(
  path: string,
  options: {
    method?: string;
    body?: unknown;
    token?: string | null;
    skipAuth?: boolean;
  } = {}
): Promise<T> {
  const { method = "GET", body, token, skipAuth = false } = options;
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
      "Unable to reach the ERP API server. Please verify the backend is running."
    );
  }

  const contentType = response.headers.get("content-type") || "";
  const data = contentType.includes("application/json")
    ? await response.json().catch(() => ({}))
    : {};

  if (!response.ok) {
    const errObj = data?.error || {};
    throw new ApiError(
      response.status,
      errObj.code || "REQUEST_FAILED",
      errObj.message || `Request failed with status ${response.status}`,
      errObj.details
    );
  }

  return data as T;
}
