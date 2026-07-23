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

export type Profile = {
  timezone: string;
  locale: string;
  configured: boolean;
};

export type Course = {
  id: string;
  title: string;
  summary: string;
  source_kind: string;
  enrollment_id: string | null;
  role: "primary" | "exploration" | null;
  enrollment_status: "trial" | "active" | "paused" | null;
  version: number | null;
};

export type Enrollment = {
  id: string;
  course_id: string;
  role: "primary" | "exploration";
  status: "trial" | "active" | "paused" | "completed" | "withdrawn" | "trial_abandoned";
  version: number;
};

export type LearningTask = {
  id: string;
  course_id: string;
  kind: string;
  title: string;
  reason: string;
  estimated_minutes: number;
  status: string;
};

export type TodayPlan = {
  mode: "normal" | "recovery" | "remedial" | "retest";
  enrollment: Enrollment | null;
  active_session: { id: string; task_id: string; current_stage: string; task_title: string } | null;
  next_task: LearningTask | null;
  review_count: number;
  estimated_minutes: number;
  reason: string;
};

export type LearningSession = {
  id: string;
  task_id: string;
  status: "active" | "completed";
  current_stage: "teaching" | "practice" | "reflection";
  task_title: string;
  task_kind: string;
  task_reason: string;
  resume: Record<string, unknown>;
};

export type QuickNote = {
  id: string;
  session_id: string | null;
  body: string;
  created_at: string;
};

export type ReviewTask = {
  id: string;
  course_id: string;
  prompt: string;
  status: "pending" | "completed";
  due_at: string;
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

export function getProfile(): Promise<Profile> {
  return request<Profile>("/api/v1/settings");
}

export function updateProfile(timezone: string, locale = "zh-CN"): Promise<Profile> {
  return request<Profile>("/api/v1/settings", {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ timezone, locale }),
  });
}

export function getCourses(): Promise<{ items: Course[] }> {
  return request<{ items: Course[] }>("/api/v1/course-packages");
}

export async function enrollCourse(courseId: string, role: "primary" | "exploration"): Promise<Enrollment> {
  const trial = await request<Enrollment>("/api/v1/enrollment-trials", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ package_record_id: courseId, role }),
  });
  return request<Enrollment>(`/api/v1/enrollments/${trial.id}/activate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ expected_version: trial.version }),
  });
}

export function updateEnrollment(
  enrollmentId: string,
  action: "pause" | "resume" | "complete" | "withdraw",
  expectedVersion: number,
): Promise<Enrollment> {
  return request<Enrollment>(`/api/v1/enrollments/${enrollmentId}/${action}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ expected_version: expectedVersion }),
  });
}

export function getToday(): Promise<TodayPlan> {
  return request<TodayPlan>("/api/v1/today/brief");
}

export function startSession(taskId: string): Promise<{ session: LearningSession; resumed: boolean }> {
  return request("/api/v1/study-sessions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ task_id: taskId }),
  });
}

export function getSession(id: string): Promise<LearningSession> {
  return request<LearningSession>(`/api/v1/study-sessions/${id}`);
}

export function saveSession(
  id: string,
  stage: LearningSession["current_stage"],
  resume: Record<string, unknown>,
): Promise<LearningSession> {
  return request<LearningSession>(`/api/v1/study-sessions/${id}/stages/${stage}/start`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ stage, resume }),
  });
}

export function completeSession(id: string, reflection: string): Promise<LearningSession> {
  return request<LearningSession>(`/api/v1/study-sessions/${id}/complete`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reflection }),
  });
}

export function getNotes(): Promise<{ items: QuickNote[] }> {
  return request<{ items: QuickNote[] }>("/api/v1/quick-notes");
}

export function createNote(body: string, sessionId?: string): Promise<QuickNote> {
  return request<QuickNote>("/api/v1/quick-notes", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ body, session_id: sessionId ?? null }),
  });
}

export function getReviews(): Promise<{ items: ReviewTask[] }> {
  return request<{ items: ReviewTask[] }>("/api/v1/reviews/today");
}

export function completeReview(id: string, answer: string): Promise<ReviewTask> {
  return request<ReviewTask>(`/api/v1/reviews/${id}/complete`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ answer }),
  });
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

export function getAutostart(): Promise<boolean> {
  return invoke<boolean>("get_autostart");
}

export function setAutostart(enabled: boolean): Promise<boolean> {
  return invoke<boolean>("set_autostart", { enabled });
}

export function showNotification(intentId: "today-brief" | "resume-session"): Promise<void> {
  return invoke<void>("show_notification", { notificationIntentId: intentId });
}
