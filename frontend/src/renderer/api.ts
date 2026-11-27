export const API_BASE = "http://127.0.0.1:8765";

let cachedToken: string | null = null;

async function getToken(): Promise<string> {
  if (cachedToken !== null) return cachedToken;
  const injected = (window as any).__NEX_TOKEN__ || localStorage.getItem("nex_api_token");
  if (injected) {
    cachedToken = String(injected);
    return cachedToken;
  }
  try {
    const res = await fetch(`${API_BASE}/api/v1/auth/token`);
    if (res.ok) {
      const data = await res.json();
      if (data.token) {
        cachedToken = data.token as string;
        return cachedToken;
      }
    }
  } catch {
    // backend no disponible: seguimos sin token
  }
  cachedToken = "";
  return "";
}

async function request<T>(path: string, init: RequestInit = {}, retry = true): Promise<T | null> {
  const token = await getToken();
  const headers: Record<string, string> = { ...(init.headers as Record<string, string> || {}) };
  if (token) headers["X-Nex-Token"] = token;
  try {
    const res = await fetch(`${API_BASE}${path}`, { ...init, headers });
    if (res.status === 401 && retry && token) {
      cachedToken = null;
      localStorage.removeItem("nex_api_token");
      return request<T>(path, init, false);
    }
    if (!res.ok) return null;
    return await res.json();
  } catch {
    return null;
  }
}

export async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const token = await getToken();
  const headers: Record<string, string> = { ...(init.headers as Record<string, string> || {}) };
  if (token) headers["X-Nex-Token"] = token;
  return fetch(`${API_BASE}${path}`, { ...init, headers });
}

export async function apiGet<T>(path: string): Promise<T | null> {
  return request<T>(path);
}

export async function apiDelete<T>(path: string): Promise<T | null> {
  return request<T>(path, { method: "DELETE" });
}

export async function apiPost<T>(path: string, body?: unknown): Promise<T | null> {
  return request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
}
