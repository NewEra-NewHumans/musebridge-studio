const KEY_STORAGE = "musebridge_admin_key";

export function getAdminKey(): string {
  return sessionStorage.getItem(KEY_STORAGE) || "";
}
export function setAdminKey(key: string) {
  if (key) sessionStorage.setItem(KEY_STORAGE, key);
  else sessionStorage.removeItem(KEY_STORAGE);
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export async function api<T = any>(path: string, options: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string> | undefined),
  };
  const key = getAdminKey();
  if (key) headers.Authorization = `Bearer ${key}`;
  const resp = await fetch(path, { ...options, headers });
  const text = await resp.text();
  let data: any = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = { detail: text };
  }
  if (!resp.ok) {
    throw new ApiError(resp.status, data?.detail || data?.error?.message || `HTTP ${resp.status}`);
  }
  return data as T;
}

export async function apiBlob(path: string): Promise<Blob> {
  const resp = await fetch(path, {
    headers: { Authorization: `Bearer ${getAdminKey()}` },
  });
  if (!resp.ok) throw new ApiError(resp.status, `HTTP ${resp.status}`);
  return resp.blob();
}
