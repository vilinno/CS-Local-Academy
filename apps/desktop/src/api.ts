export type Health = {
  status: "starting" | "ready" | "unhealthy";
  api_version: string;
};

export type SystemStatus = {
  status: string;
  api_version: string;
  app_version: string;
  sqlite: {
    version: string;
    journal_mode: string;
    wal_supported: boolean;
  };
  docker: { status: string };
  interrupted_jobs: string[];
};

export type Job = {
  id: string;
  job_type: string;
  request_hash: string;
  status: string;
  progress: number;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  error_code: string | null;
  retry_available: boolean;
};

declare global {
  interface Window {
    __ACADEMY_RUNTIME__?: {
      apiBaseUrl: string;
      uiToken: string;
    };
  }
}

function runtimeConfig() {
  return (
    window.__ACADEMY_RUNTIME__ ?? {
      apiBaseUrl: import.meta.env.VITE_ACADEMY_API_URL ?? "http://127.0.0.1:0",
      uiToken: import.meta.env.VITE_ACADEMY_UI_TOKEN ?? "",
    }
  );
}

function apiBaseUrl() {
  return runtimeConfig().apiBaseUrl;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  const runtime = runtimeConfig();
  if (runtime.uiToken) headers.set("Authorization", `Bearer ${runtime.uiToken}`);
  const response = await fetch(`${apiBaseUrl()}${path}`, { ...init, headers });
  if (!response.ok) {
    const body = await response.json().catch(() => undefined);
    throw new Error(body?.error?.message ?? `请求失败（${response.status}）`);
  }
  return response.json() as Promise<T>;
}

export function getHealth(): Promise<Health> {
  return fetch(`${apiBaseUrl().replace(/\/$/, "")}/healthz`).then(async (response) => {
    if (!response.ok) throw new Error(`健康检查失败（${response.status}）`);
    return response.json() as Promise<Health>;
  });
}

export function getSystemStatus(): Promise<SystemStatus> {
  return request<SystemStatus>("/api/v1/system/status");
}

export function createProbeJob(): Promise<{ job_id: string; status: string; events_path: string }> {
  return request("/api/v1/jobs", {
    method: "POST",
    headers: { "Content-Type": "application/json", "Idempotency-Key": crypto.randomUUID() },
    body: JSON.stringify({ job_type: "m0_probe", steps: 5 }),
  });
}

export function getJob(id: string): Promise<Job> {
  return request<Job>(`/api/v1/jobs/${id}`);
}

export function cancelJob(id: string): Promise<Job> {
  return request<Job>(`/api/v1/jobs/${id}/cancel`, { method: "POST" });
}
