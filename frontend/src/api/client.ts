import { DEMO_ATIVO, dispatchMock } from "./mock";

const TOKEN_KEY = "esocial.token";
const PREFEITURA_KEY = "esocial.prefeitura_id";

export function getPrefeituraId(): string | null {
  return localStorage.getItem(PREFEITURA_KEY);
}

export function setPrefeituraId(id: string | null): void {
  if (id) localStorage.setItem(PREFEITURA_KEY, id);
  else localStorage.removeItem(PREFEITURA_KEY);
}

export class ApiError extends Error {
  status: number;
  detail: string;
  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
    this.detail = detail;
  }
}

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string | null): void {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

type FetchOpts = Omit<RequestInit, "body"> & { body?: unknown; raw?: boolean };

async function pedir(path: string, opts: FetchOpts = {}): Promise<Response> {
  const headers = new Headers(opts.headers || {});
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);

  let body: BodyInit | undefined;
  if (opts.body instanceof FormData) {
    body = opts.body;
  } else if (opts.body !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(opts.body);
  }

  // Injetar prefeitura_id em todas as chamadas (ignorado por endpoints que nao usam)
  const prefeituraId = getPrefeituraId();
  let fullPath = path;
  if (prefeituraId && !path.includes("prefeitura_id=")) {
    const sep = path.includes("?") ? "&" : "?";
    fullPath = `${path}${sep}prefeitura_id=${prefeituraId}`;
  }

  const resp = DEMO_ATIVO
    ? await dispatchMock(fullPath, { ...opts, headers, body })
    : await fetch(fullPath, { ...opts, headers, body });
  if (resp.status === 401) {
    setToken(null);
    if (!path.endsWith("/auth/login")) {
      window.location.href = "/login";
    }
  }
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const data = await resp.json();
      detail = data?.detail ? String(data.detail) : detail;
    } catch {
      /* ignora */
    }
    throw new ApiError(resp.status, detail);
  }
  return resp;
}

export async function apiGet<T>(path: string): Promise<T> {
  const r = await pedir(path, { method: "GET" });
  if (r.status === 204) return undefined as T;
  return r.json();
}

export async function apiPost<T>(path: string, body?: unknown): Promise<T> {
  const r = await pedir(path, { method: "POST", body });
  if (r.status === 204) return undefined as T;
  return r.json();
}

export async function apiPut<T>(path: string, body?: unknown): Promise<T> {
  const r = await pedir(path, { method: "PUT", body });
  if (r.status === 204) return undefined as T;
  return r.json();
}

export async function apiDelete(path: string): Promise<void> {
  await pedir(path, { method: "DELETE" });
}

export async function apiUpload<T>(path: string, formData: FormData): Promise<T> {
  const r = await pedir(path, { method: "POST", body: formData });
  if (r.status === 204) return undefined as T;
  return r.json();
}

export async function apiDownload(path: string): Promise<Blob> {
  const r = await pedir(path, { method: "GET" });
  return r.blob();
}
