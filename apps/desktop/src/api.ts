import { invoke } from "@tauri-apps/api/core";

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

export type OpaqueFileHandle = {
  file_handle_id: string;
  expires_in_seconds: number;
};

type AcademyRuntime = {
  apiBaseUrl: string;
  uiToken: string;
};

declare global {
  interface Window {
    __ACADEMY_RUNTIME__?: AcademyRuntime;
  }
}

function fallbackRuntime(): AcademyRuntime {
  return {
    apiBaseUrl: import.meta.env.VITE_ACADEMY_API_URL ?? "http://127.0.0.1:0",
    uiToken: import.meta.env.VITE_ACADEMY_UI_TOKEN ?? "",
  };
}

async function runtimeConfig(): Promise<AcademyRuntime> {
  if (window.__ACADEMY_RUNTIME__) return window.__ACADEMY_RUNTIME__;
  try {
    const runtime = await invoke<AcademyRuntime>("get_runtime_config");
    window.__ACADEMY_RUNTIME__ = runtime;
    return runtime;
  } catch {
    return fallbackRuntime();
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  const runtime = await runtimeConfig();
  if (runtime.uiToken) headers.set("Authorization", `Bearer ${runtime.uiToken}`);
  const response = await fetch(`${runtime.apiBaseUrl}${path}`, { ...init, headers });
  if (!response.ok) {
    const body = await response.json().catch(() => undefined);
    throw new Error(body?.error?.message ?? `请求失败（${response.status}）`);
  }
  return response.json() as Promise<T>;
}

export async function getHealth(): Promise<Health> {
  const runtime = await runtimeConfig();
  try {
    const response = await fetch(`${runtime.apiBaseUrl.replace(/\/$/, "")}/healthz`);
    if (!response.ok) throw new Error(`健康检查失败（${response.status}）`);
    return response.json() as Promise<Health>;
  } catch (error) {
    if (error instanceof Error && error.message.startsWith("健康检查失败")) throw error;
    throw new Error(`教学核心连接失败：${runtime.apiBaseUrl}`);
  }
}

export function getSystemStatus(): Promise<SystemStatus> {
  return request<SystemStatus>("/api/v1/system/status");
}

export function createProbeJob(): Promise<{ job_id: string; status: string; events_path: string }> {
  return request("/api/v1/jobs", {
    method: "POST",
    headers: { "Content-Type": "application/json", "Idempotency-Key": crypto.randomUUID() },
    body: JSON.stringify({ job_type: "m0_ui_cancel_probe", steps: 20 }),
  });
}

export function getJob(id: string): Promise<Job> {
  return request<Job>(`/api/v1/jobs/${id}`);
}

export function cancelJob(id: string): Promise<Job> {
  return request<Job>(`/api/v1/jobs/${id}/cancel`, { method: "POST" });
}

export function pickCoursePackage(): Promise<OpaqueFileHandle> {
  return invoke<OpaqueFileHandle>("pick_course_package");
}

export function pickUserDocument(): Promise<OpaqueFileHandle> {
  return invoke<OpaqueFileHandle>("pick_user_document");
}

export function storeProviderSecret(providerId: string, secret: string): Promise<string> {
  return invoke<string>("store_provider_secret", { providerId, secret });
}

export function deleteProviderSecret(providerId: string): Promise<void> {
  return invoke<void>("delete_provider_secret", { providerId });
}

export function prepareProviderLease(providerId: string, jobId: string): Promise<string> {
  return invoke<string>("prepare_provider_lease", { providerId, jobId });
}

export function openWorkspaceEditor(workspaceId: string): Promise<string> {
  return invoke<string>("open_workspace_editor", { workspaceId });
}
