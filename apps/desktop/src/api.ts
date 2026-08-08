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

export type CoursePackageRecord = {
  id: string;
  package_key: string;
  package_version: string;
  title: string;
  description: string;
  lifecycle_status: "Imported" | "Validated" | "Trusted" | "Executable" | "Active" | "Rejected";
  content_hash: string;
  lock_hash: string;
  file_count: number;
  warnings: string[];
  created_at: string;
  trust_record?: {
    trusted_at: string;
    content_hash: string;
    lock_hash: string;
  };
  execution_audit?: {
    policy_version: string;
    runtime_network: "none";
    environment_digests: string[];
  };
};

export type Enrollment = {
  id: string;
  course_id: string;
  role: "primary" | "exploration";
  status: "trial" | "active" | "paused" | "completed" | "withdrawn" | "trial_abandoned";
  version: number;
  package_version?: string | null;
  content_hash?: string | null;
  lock_hash?: string | null;
  grader_version?: string | null;
  environment_digests_json?: string | null;
};

export type LearningTask = {
  id: string;
  course_id: string;
  kind: string;
  title: string;
  reason: string;
  estimated_minutes: number;
  status: string;
  target_definition_id?: string | null;
  definition_hash?: string | null;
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

export type RecoveryStatus = {
  required: boolean;
  causes: string[];
  next_action: string;
  due_review_count: number;
  pending_task_count: number;
  task_debt_created: false;
  explanation: string;
};

export type RecoveryCause = "schedule" | "environment" | "knowledge" | "health" | "unknown";
export type RecoveryAction = "resume_session" | "review_first" | "reduce_load" | "fix_environment";

export type RecoveryCase = {
  id: string;
  enrollment_id: string | null;
  session_id: string | null;
  status: "open" | "cause_recorded" | "diagnosed" | "applied";
  cause: RecoveryCause | null;
  cause_note: string | null;
  diagnostic: {
    signals: {
      interrupted_session: boolean;
      primary_paused: boolean;
      due_review_count: number;
    };
    recommended_actions: RecoveryAction[];
    task_debt_created: false;
    explanation: string;
  } | null;
  applied_action: RecoveryAction | null;
  created_at: string;
  updated_at: string;
};

export type LearningSession = {
  id: string;
  task_id: string;
  status: "active" | "completed";
  current_stage:
    | "resume"
    | "retrieval"
    | "instruction"
    | "teaching"
    | "practice"
    | "lab"
    | "assessment"
    | "reflection"
    | "review";
  task_title: string;
  task_kind: string;
  task_reason: string;
  resume: Record<string, unknown>;
  delivery: {
    lesson_id: string;
    lesson_key: string;
    title: string;
    definition_hash: string;
    stages: Array<{
      key: string;
      estimated_minutes: number;
      status: "completed" | "current" | "locked";
    }>;
    current: {
      key: string;
      estimated_minutes: number;
      resources: Array<{
        id: string;
        resource_key: string;
        resource_type: "markdown" | "prompt" | "external_link";
        title: string;
        content_text: string | null;
        external_url: string | null;
      }>;
      assessment_group: {
        id: string;
        title: string;
        required: boolean;
        items: Array<{
          id: string;
          item_key: string;
          type: "single_choice" | "multiple_choice" | "true_false" | "short_text" | "structured_text";
          prompt: string;
          config: {
            options?: Array<{ id: string; label: string }>;
            minimum_characters?: number;
          };
          latest_outcome: "correct" | "incorrect" | "submitted" | "rejected" | null;
          latest_feedback: { message: string; retry_allowed: boolean } | null;
        }>;
      } | null;
      lab_definition_id: string | null;
      is_final: boolean;
    };
  } | null;
};

export type AssessmentAttempt = {
  id: string;
  session_id: string;
  assessment_item_id: string;
  outcome: "correct" | "incorrect" | "submitted" | "rejected";
  feedback: { message: string; retry_allowed: boolean };
  created_at: string;
};

export type QuickNote = {
  id: string;
  session_id: string | null;
  body: string;
  created_at: string;
};

export type UserDocument = {
  id: string;
  course_id: string | null;
  course_title: string | null;
  title: string;
  source_name: string;
  mime_type: "application/pdf" | "text/markdown" | "text/plain";
  status: "ready" | "text_unavailable";
  page_count: number | null;
  locator_count: number;
  sha256: string;
  size_bytes: number;
  created_at: string;
  updated_at: string;
};

export type DocumentLocator = {
  id: string;
  document_id: string;
  locator_type: "page" | "section" | "line_range";
  label: string;
  position_start: number;
  position_end: number;
  content_text: string;
  content_hash: string;
  sort_order: number;
  created_at: string;
};

export type LearningNote = {
  id: string;
  title: string;
  body_markdown: string;
  course_id: string | null;
  course_title: string | null;
  unit_key: string | null;
  objective_key: string | null;
  session_id: string | null;
  workspace_id: string | null;
  version: number;
  created_at: string;
  updated_at: string;
};

export type LearningNoteInput = {
  title: string;
  body_markdown: string;
  course_id?: string | null;
  unit_key?: string | null;
  objective_key?: string | null;
  session_id?: string | null;
  workspace_id?: string | null;
};

export type ReviewTask = {
  id: string;
  course_id: string;
  prompt: string;
  status: "pending" | "completed";
  due_at: string;
};

export type LabDefinition = {
  id: string;
  course_id: string;
  title: string;
  summary: string;
  runner_type: "python_project" | "notebook";
  source_kind?: "built_in" | "course_package";
  learning_task_id?: string | null;
  workspace_id: string | null;
  workspace_status: "ready" | "running" | "needs_attention" | null;
};

export type LabWorkspace = {
  id: string;
  lab_definition_id: string;
  status: "ready" | "running" | "needs_attention";
  lab_title: string;
  lab_summary: string;
  runner_type: "python_project" | "notebook";
  source_kind?: "built_in" | "course_package";
  learning_task_id?: string | null;
  editable_files: string[];
  snapshot_files?: string[];
  created_at: string;
  updated_at: string;
};

export type WorkspaceSnapshot = {
  id: string;
  workspace_id: string;
  manifest_hash: string;
  file_count: number;
  total_bytes: number;
  created_at: string;
};

export type TestRun = {
  id: string;
  workspace_id: string;
  snapshot_id: string;
  job_id: string;
  kind: "run" | "test";
  status: string;
  score: number | null;
  max_score: number | null;
  runner_image_digest?: string | null;
  summary: { message?: string; passed?: boolean };
  error_code: string | null;
  events_path: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
};

export type TestRunCase = {
  public_id: string;
  visibility: "public" | "hidden";
  status: "passed" | "failed" | "error";
  points: number;
  max_points: number;
  message: string;
};

export type NotebookOutput = {
  schema_version: 1;
  cells: Array<{
    index: number;
    cell_type: "markdown" | "code";
    execution_count: number | null;
    outputs: Array<{ mime_type: "text/plain"; text: string }>;
  }>;
  blocked_mime_types: string[];
  output_truncated: boolean;
};

export type LearningReport = {
  id: string;
  report_type: "progress" | "recovery";
  snapshot_hash: string;
  content: {
    generated_at: string;
    metrics: Record<string, number>;
    latest_recovery: {
      status: string;
      cause: string | null;
      applied_action: string | null;
    } | null;
    privacy: Record<string, false>;
  };
  created_at: string;
  markdown_path: string;
};

export type TransferPreview = {
  id: string;
  purpose: string;
  provider: string;
  model: string;
  manifest_hash: string;
  status: "draft" | "approved" | "consumed" | "invalidated" | "expired";
  expires_at: string;
  excluded_categories: string[];
  manifest: {
    items: Array<{
      name: string;
      category: string;
      content_hash: string;
      size_bytes: number;
    }>;
  };
};

export type TutorResponse = {
  response_type: "knowledge_recall" | "diagnostic_questions" | "structured_decomposition";
  related_concepts: Array<{ objective_id: string; reason: string }>;
  questions: string[];
  material_refs: string[];
  next_user_action: string;
  policy_summary: string;
};

export type TutorRequest = {
  id: string;
  status: "completed";
  provider: string;
  model: string;
  validation_status: "safe_fallback" | "passed";
  response: TutorResponse;
};

export type Backup = {
  id: string;
  created_at: string;
  app_version: string;
  database_schema_version: string;
  complete: boolean;
  file_count: number;
  total_bytes: number;
  exclusions: Array<{ category: string; path: string; reason: string }>;
};

export type DataInventory = {
  storage: "local_only";
  counts: Record<string, number>;
  backup_count: number;
  external_not_backed_up: string[];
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

async function requestText(path: string): Promise<string> {
  const headers = new Headers({ Accept: "text/markdown" });
  const runtime = await runtimeConfig();
  if (runtime.uiToken) headers.set("Authorization", `Bearer ${runtime.uiToken}`);
  const response = await fetch(`${runtime.apiBaseUrl}${path}`, { headers });
  if (!response.ok) {
    const body = await response.json().catch(() => undefined);
    throw new Error(body?.error?.message ?? `请求失败（${response.status}）`);
  }
  return response.text();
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

export function getRecoveryStatus(): Promise<RecoveryStatus> {
  return request<RecoveryStatus>("/api/v1/recovery/status");
}

export function createRecoveryCase(): Promise<RecoveryCase> {
  return request<RecoveryCase>("/api/v1/recovery-cases", { method: "POST" });
}

export function recordRecoveryCause(
  caseId: string,
  cause: RecoveryCause,
  note?: string,
): Promise<RecoveryCase> {
  return request<RecoveryCase>(`/api/v1/recovery-cases/${caseId}/cause`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ cause, note: note?.trim() || null }),
  });
}

export function diagnoseRecoveryCase(caseId: string): Promise<RecoveryCase> {
  return request<RecoveryCase>(`/api/v1/recovery-cases/${caseId}/diagnostic-jobs`, {
    method: "POST",
  });
}

export function applyRecoveryCase(
  caseId: string,
  action: RecoveryAction,
): Promise<RecoveryCase> {
  return request<RecoveryCase>(`/api/v1/recovery-cases/${caseId}/apply`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action }),
  });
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

export function getCourses(): Promise<{ items: Course[]; package_records: CoursePackageRecord[] }> {
  return request<{ items: Course[]; package_records: CoursePackageRecord[] }>("/api/v1/course-packages");
}

export function importCoursePackage(
  fileHandleId: string,
): Promise<{ status: string; package_record: CoursePackageRecord }> {
  return request("/api/v1/course-packages/import-jobs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ file_handle_id: fileHandleId }),
  });
}

export function trustCoursePackage(packageRecordId: string): Promise<CoursePackageRecord> {
  return request(`/api/v1/course-packages/${packageRecordId}/trust-decisions`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      source_reviewed: true,
      licenses_reviewed: true,
      dockerfile_reviewed: true,
      remote_inputs_reviewed: true,
      reason: "本机项目所有者已在课程页显式确认信任清单",
    }),
  });
}

export function authorizeCoursePackage(packageRecordId: string): Promise<CoursePackageRecord> {
  return request(`/api/v1/course-packages/${packageRecordId}/execution-authorizations`, {
    method: "POST",
  });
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

export function completeSessionStage(
  id: string,
  stage: LearningSession["current_stage"],
  response: Record<string, unknown>,
): Promise<LearningSession> {
  return request<LearningSession>(`/api/v1/study-sessions/${id}/stages/${stage}/complete`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ response }),
  });
}

export function submitAssessmentAttempt(
  sessionId: string,
  assessmentItemId: string,
  answer: string | string[] | boolean,
): Promise<AssessmentAttempt> {
  return request<AssessmentAttempt>(`/api/v1/assessment-items/${assessmentItemId}/attempts`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId, answer }),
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

export function getUserDocuments(query = ""): Promise<{ items: UserDocument[] }> {
  const params = new URLSearchParams();
  if (query.trim()) params.set("query", query.trim());
  const suffix = params.size ? `?${params.toString()}` : "";
  return request<{ items: UserDocument[] }>(`/api/v1/user-documents${suffix}`);
}

export function importUserDocument(
  fileHandleId: string,
  courseId?: string | null,
): Promise<{ status: string; document: UserDocument }> {
  return request("/api/v1/user-documents/import-jobs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      file_handle_id: fileHandleId,
      course_id: courseId || null,
    }),
  });
}

export function getDocumentLocators(
  documentId: string,
  query = "",
  offset = 0,
  limit = 100,
): Promise<{ items: DocumentLocator[] }> {
  const params = new URLSearchParams();
  if (query.trim()) params.set("query", query.trim());
  if (offset) params.set("offset", String(offset));
  params.set("limit", String(limit));
  const suffix = params.size ? `?${params.toString()}` : "";
  return request<{ items: DocumentLocator[] }>(
    `/api/v1/user-documents/${documentId}/locators${suffix}`,
  );
}

export function getLearningNotes(): Promise<{ items: LearningNote[] }> {
  return request<{ items: LearningNote[] }>("/api/v1/learning-notes");
}

export function createLearningNote(payload: LearningNoteInput): Promise<LearningNote> {
  return request<LearningNote>("/api/v1/learning-notes", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function updateLearningNote(
  noteId: string,
  expectedVersion: number,
  payload: LearningNoteInput,
): Promise<LearningNote> {
  return request<LearningNote>(`/api/v1/learning-notes/${noteId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...payload, expected_version: expectedVersion }),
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

export function getLabDefinitions(): Promise<{ items: LabDefinition[] }> {
  return request<{ items: LabDefinition[] }>("/api/v1/lab-definitions");
}

export function createLabWorkspace(labDefinitionId: string): Promise<LabWorkspace> {
  return request<LabWorkspace>(`/api/v1/lab-definitions/${labDefinitionId}/workspaces`, {
    method: "POST",
  });
}

export function getLabWorkspace(workspaceId: string): Promise<LabWorkspace> {
  return request<LabWorkspace>(`/api/v1/lab-workspaces/${workspaceId}`);
}

export function createWorkspaceSnapshot(workspaceId: string): Promise<WorkspaceSnapshot> {
  return request<WorkspaceSnapshot>(`/api/v1/lab-workspaces/${workspaceId}/snapshots`, {
    method: "POST",
  });
}

export function getWorkspaceSnapshots(workspaceId: string): Promise<{ items: WorkspaceSnapshot[] }> {
  return request<{ items: WorkspaceSnapshot[] }>(`/api/v1/lab-workspaces/${workspaceId}/snapshots`);
}

export function startLabRun(
  workspaceId: string,
  snapshotId: string,
  kind: "run" | "test",
  reflection: string,
): Promise<TestRun> {
  return request<TestRun>(`/api/v1/lab-workspaces/${workspaceId}/${kind === "test" ? "test-run-jobs" : "run-jobs"}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Idempotency-Key": crypto.randomUUID(),
    },
    body: JSON.stringify({ snapshot_id: snapshotId, reflection: reflection || null }),
  });
}

export function getTestRun(testRunId: string): Promise<TestRun> {
  return request<TestRun>(`/api/v1/test-runs/${testRunId}`);
}

export function getTestRunCases(testRunId: string): Promise<{ items: TestRunCase[] }> {
  return request<{ items: TestRunCase[] }>(`/api/v1/test-runs/${testRunId}/cases`);
}

export function getNotebookOutput(testRunId: string): Promise<NotebookOutput> {
  return request<NotebookOutput>(`/api/v1/test-runs/${testRunId}/notebook-output`);
}

export function createTutorPreview(
  workspaceId: string,
  testRunId: string,
  analysis: {
    expected: string;
    actual: string;
    attempted: string;
    error_hypothesis: string;
  },
): Promise<TransferPreview> {
  return request<TransferPreview>(`/api/v1/lab-workspaces/${workspaceId}/tutor-previews`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ test_run_id: testRunId, ...analysis }),
  });
}

export function approveTransferPreview(previewId: string): Promise<TransferPreview> {
  return request<TransferPreview>(`/api/v1/transfer-previews/${previewId}/approve`, {
    method: "POST",
  });
}

export function requestTutorHint(
  previewId: string,
  manifestHash: string,
  hintLevel: TutorResponse["response_type"] = "diagnostic_questions",
): Promise<TutorRequest> {
  return request<TutorRequest>("/api/v1/tutor-request-jobs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      preview_id: previewId,
      manifest_hash: manifestHash,
      hint_level: hintLevel,
    }),
  });
}

export function getBackups(): Promise<{ items: Backup[] }> {
  return request<{ items: Backup[] }>("/api/v1/backups");
}

export function createBackup(): Promise<Backup> {
  return request<Backup>("/api/v1/backup-jobs", { method: "POST" });
}

export function validateBackup(backupId: string): Promise<{
  backup_id: string;
  status: "valid";
  database_integrity: "ok";
  foreign_key_issues: number;
  snapshot_reference_count: number;
  document_reference_count: number;
  file_count: number;
}> {
  return request("/api/v1/restore-validation-jobs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ backup_id: backupId }),
  });
}

export function getDataInventory(): Promise<DataInventory> {
  return request<DataInventory>("/api/v1/privacy/data-inventory");
}

export function generateLearningReport(
  reportType: "progress" | "recovery" = "progress",
): Promise<LearningReport> {
  return request<LearningReport>("/api/v1/report-generation-jobs", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Idempotency-Key": crypto.randomUUID(),
    },
    body: JSON.stringify({ report_type: reportType }),
  });
}

export function getLearningReportMarkdown(report: LearningReport): Promise<string> {
  return requestText(report.markdown_path);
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
