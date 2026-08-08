import { useCallback, useEffect, useState } from "react";
import {
  authorizeCoursePackage,
  applyRecoveryCase,
  cancelJob,
  approveTransferPreview,
  completeReview,
  completeSession,
  completeSessionStage,
  createBackup,
  createLearningNote,
  createRecoveryCase,
  createLabWorkspace,
  createNote,
  createProbeJob,
  createTutorPreview,
  createWorkspaceSnapshot,
  deleteProviderSecret,
  diagnoseRecoveryCase,
  enrollCourse,
  getCourses,
  getAutostart,
  getBackups,
  getDataInventory,
  getDocumentLocators,
  getHealth,
  getJob,
  getLabDefinitions,
  getLabWorkspace,
  getLearningReportMarkdown,
  getLearningNotes,
  getNotebookOutput,
  getNotes,
  getProfile,
  getRecoveryStatus,
  getReviews,
  getSession,
  getSystemStatus,
  getTestRun,
  getTestRunCases,
  getToday,
  getUserDocuments,
  getWorkspaceSnapshots,
  importCoursePackage,
  importUserDocument,
  generateLearningReport,
  openWorkspaceEditor,
  pickCoursePackage,
  pickUserDocument,
  prepareProviderLease,
  recordRecoveryCause,
  requestTutorHint,
  saveSession,
  setAutostart,
  showNotification,
  startLabRun,
  startSession,
  storeProviderSecret,
  submitAssessmentAttempt,
  trustCoursePackage,
  updateEnrollment,
  updateLearningNote,
  updateProfile,
  validateBackup,
  type Backup,
  type Course,
  type CoursePackageRecord,
  type DataInventory,
  type DocumentLocator,
  type Health,
  type Job,
  type LabDefinition,
  type LabWorkspace,
  type LearningNote,
  type LearningReport,
  type LearningSession,
  type NotebookOutput,
  type OpaqueFileHandle,
  type Profile,
  type QuickNote,
  type RecoveryStatus,
  type RecoveryAction,
  type RecoveryCase,
  type RecoveryCause,
  type ReviewTask,
  type SystemStatus,
  type TestRun,
  type TestRunCase,
  type TodayPlan,
  type TransferPreview,
  type TutorRequest,
  type UserDocument,
  type WorkspaceSnapshot,
} from "./api";
import "./styles.css";

const TERMINAL_JOB_STATUSES = new Set([
  "completed",
  "cancelled",
  "cancelled_with_force",
  "failed",
  "interrupted",
  "cleanup_required",
]);

const REPORT_METRIC_LABELS: Record<string, string> = {
  completed_sessions: "已完成会话",
  completed_tasks: "已完成任务",
  pending_tasks: "待完成任务",
  completed_reviews: "已完成复测",
  pending_reviews: "待完成复测",
  mastery_evidence: "掌握证据",
  completed_lab_runs: "已完成实验",
};

const RECOVERY_ACTION_LABELS: Record<RecoveryAction, string> = {
  resume_session: "恢复原会话",
  review_first: "先完成复测",
  reduce_load: "降低负荷",
  fix_environment: "先修复环境",
};

const STAGE_LABELS: Record<string, string> = {
  resume: "恢复",
  retrieval: "旧知识提取",
  instruction: "定向教学",
  teaching: "学习",
  practice: "即时练习",
  lab: "实验",
  assessment: "评价",
  reflection: "复盘",
  review: "复测",
};

const TABS = [
  ["today", "今日学习"],
  ["courses", "课程"],
  ["labs", "实验"],
  ["reviews", "复习"],
  ["records", "记录"],
  ["reports", "报告"],
  ["settings", "设置"],
  ["diagnostics", "诊断"],
] as const;

type Tab = (typeof TABS)[number][0] | "session";

function StatusDot({ state }: { state: string }) {
  return <span className={`status-dot status-${state}`} aria-hidden="true" />;
}

function EmptyState({ title, body }: { title: string; body: string }) {
  return (
    <div className="empty-state">
      <p className="eyebrow">NEXT ACTION</p>
      <h2>{title}</h2>
      <p>{body}</p>
    </div>
  );
}

function assessmentSatisfied(item: { type: string; latest_outcome: string | null }) {
  if (item.type === "short_text" || item.type === "structured_text") {
    return item.latest_outcome === "submitted" || item.latest_outcome === "correct";
  }
  return item.latest_outcome === "correct";
}

export default function App() {
  const [tab, setTab] = useState<Tab>("today");
  const [health, setHealth] = useState<Health | null>(null);
  const [system, setSystem] = useState<SystemStatus | null>(null);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [today, setToday] = useState<TodayPlan | null>(null);
  const [recoveryStatus, setRecoveryStatus] = useState<RecoveryStatus | null>(null);
  const [recoveryCase, setRecoveryCase] = useState<RecoveryCase | null>(null);
  const [recoveryCause, setRecoveryCause] = useState<RecoveryCause>("knowledge");
  const [recoveryNote, setRecoveryNote] = useState("");
  const [courses, setCourses] = useState<Course[]>([]);
  const [packageRecords, setPackageRecords] = useState<CoursePackageRecord[]>([]);
  const [notes, setNotes] = useState<QuickNote[]>([]);
  const [documents, setDocuments] = useState<UserDocument[]>([]);
  const [documentSearch, setDocumentSearch] = useState("");
  const [documentQuery, setDocumentQuery] = useState("");
  const [materialCourseId, setMaterialCourseId] = useState("");
  const [selectedDocumentId, setSelectedDocumentId] = useState("");
  const [documentLocators, setDocumentLocators] = useState<DocumentLocator[]>([]);
  const [learningNotes, setLearningNotes] = useState<LearningNote[]>([]);
  const [editingLearningNoteId, setEditingLearningNoteId] = useState<string | null>(null);
  const [learningNoteDraft, setLearningNoteDraft] = useState({
    title: "",
    body_markdown: "",
    course_id: "",
  });
  const [reviews, setReviews] = useState<ReviewTask[]>([]);
  const [backups, setBackups] = useState<Backup[]>([]);
  const [dataInventory, setDataInventory] = useState<DataInventory | null>(null);
  const [labDefinitions, setLabDefinitions] = useState<LabDefinition[]>([]);
  const [selectedLabDefinitionId, setSelectedLabDefinitionId] = useState("");
  const [labWorkspace, setLabWorkspace] = useState<LabWorkspace | null>(null);
  const [snapshots, setSnapshots] = useState<WorkspaceSnapshot[]>([]);
  const [selectedSnapshotId, setSelectedSnapshotId] = useState("");
  const [labReflection, setLabReflection] = useState("");
  const [testRun, setTestRun] = useState<TestRun | null>(null);
  const [testCases, setTestCases] = useState<TestRunCase[]>([]);
  const [notebookOutput, setNotebookOutput] = useState<NotebookOutput | null>(null);
  const [learningReport, setLearningReport] = useState<LearningReport | null>(null);
  const [learningReportMarkdown, setLearningReportMarkdown] = useState("");
  const [tutorAnalysis, setTutorAnalysis] = useState({
    expected: "",
    actual: "",
    attempted: "",
    error_hypothesis: "",
  });
  const [tutorPreview, setTutorPreview] = useState<TransferPreview | null>(null);
  const [tutorRequest, setTutorRequest] = useState<TutorRequest | null>(null);
  const [session, setSession] = useState<LearningSession | null>(null);
  const [sessionDraft, setSessionDraft] = useState("");
  const [assessmentAnswers, setAssessmentAnswers] = useState<Record<string, string | string[]>>({});
  const [quickNote, setQuickNote] = useState("");
  const [reviewAnswer, setReviewAnswer] = useState("");
  const [timezone, setTimezone] = useState("Asia/Shanghai");
  const [autostart, setAutostartState] = useState(false);
  const [job, setJob] = useState<Job | null>(null);
  const [selectedHandle, setSelectedHandle] = useState<OpaqueFileHandle | null>(null);
  const [credentialProbe, setCredentialProbe] = useState("");
  const [message, setMessage] = useState("正在连接教学核心…");
  const [busy, setBusy] = useState(false);

  const refreshProduct = useCallback(async () => {
    const [nextProfile, nextToday, nextRecovery, courseResult, noteResult, documentResult, learningNoteResult, reviewResult, labResult, backupResult, inventory, autostartEnabled] = await Promise.all([
      getProfile(),
      getToday(),
      getRecoveryStatus(),
      getCourses(),
      getNotes(),
      getUserDocuments(documentQuery),
      getLearningNotes(),
      getReviews(),
      getLabDefinitions(),
      getBackups(),
      getDataInventory(),
      getAutostart().catch(() => false),
    ]);
    setProfile(nextProfile);
    setTimezone(nextProfile.timezone);
    setToday(nextToday);
    setRecoveryStatus(nextRecovery);
    setCourses(courseResult.items);
    setPackageRecords(courseResult.package_records);
    setNotes(noteResult.items);
    setDocuments(documentResult.items);
    setSelectedDocumentId((current) => (
      documentResult.items.some((item) => item.id === current)
        ? current
        : documentResult.items[0]?.id ?? ""
    ));
    setLearningNotes(learningNoteResult.items);
    setReviews(reviewResult.items);
    setLabDefinitions(labResult.items);
    setSelectedLabDefinitionId((current) => current || labResult.items[0]?.id || "");
    setBackups(backupResult.items);
    setDataInventory(inventory);
    setAutostartState(autostartEnabled);
  }, [documentQuery]);

  const refresh = useCallback(async () => {
    try {
      const nextHealth = await getHealth();
      setHealth(nextHealth);
      if (nextHealth.status !== "ready") {
        setMessage("教学核心正在启动");
        return;
      }
      const [nextSystem] = await Promise.all([getSystemStatus(), refreshProduct()]);
      setSystem(nextSystem);
      setMessage("本地学习数据已就绪");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "无法连接教学核心");
    }
  }, [refreshProduct]);

  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => void refresh(), 15000);
    return () => window.clearInterval(timer);
  }, [refresh]);

  useEffect(() => {
    if (!job || TERMINAL_JOB_STATUSES.has(job.status)) return;
    const timer = window.setInterval(async () => {
      try {
        setJob(await getJob(job.id));
      } catch {
        // 保留当前状态，下一次轮询继续尝试。
      }
    }, 250);
    return () => window.clearInterval(timer);
  }, [job]);

  useEffect(() => {
    if (!selectedDocumentId) {
      setDocumentLocators([]);
      return;
    }
    let active = true;
    void getDocumentLocators(selectedDocumentId, documentQuery)
      .then((result) => {
        if (active) setDocumentLocators(result.items);
      })
      .catch((error) => {
        if (active) {
          setMessage(error instanceof Error ? error.message : "教材定位片段加载失败");
        }
      });
    return () => {
      active = false;
    };
  }, [documentQuery, selectedDocumentId]);

  useEffect(() => {
    const definition = labDefinitions.find((item) => item.id === selectedLabDefinitionId);
    const workspaceId = definition?.workspace_id;
    if (!workspaceId) {
      setLabWorkspace(null);
      setSnapshots([]);
      setSelectedSnapshotId("");
      return;
    }
    if (labWorkspace?.id === workspaceId) return;
    void Promise.all([getLabWorkspace(workspaceId), getWorkspaceSnapshots(workspaceId)])
      .then(([workspace, snapshotResult]) => {
        setLabWorkspace(workspace);
        setSnapshots(snapshotResult.items);
        setSelectedSnapshotId((current) => current || snapshotResult.items[0]?.id || "");
      })
      .catch((error) => {
        setMessage(error instanceof Error ? error.message : "实验工作区加载失败");
      });
  }, [labDefinitions, labWorkspace?.id, selectedLabDefinitionId]);

  useEffect(() => {
    if (!testRun || TERMINAL_JOB_STATUSES.has(testRun.status)) return;
    const timer = window.setInterval(async () => {
      try {
        const nextRun = await getTestRun(testRun.id);
        setTestRun(nextRun);
        if (TERMINAL_JOB_STATUSES.has(nextRun.status)) {
          setTestCases((await getTestRunCases(nextRun.id)).items);
          if (nextRun.status === "completed") {
            if (labWorkspace?.runner_type === "notebook") {
              setNotebookOutput(await getNotebookOutput(nextRun.id));
            }
            setMessage(nextRun.summary.message ?? "实验运行已完成");
            await refreshProduct();
          }
        }
      } catch {
        // 保留现场，下一次轮询继续尝试。
      }
    }, 300);
    return () => window.clearInterval(timer);
  }, [labWorkspace?.runner_type, refreshProduct, testRun?.id, testRun?.status]);

  async function runAction(action: () => Promise<void>) {
    setBusy(true);
    try {
      await action();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "操作失败");
    } finally {
      setBusy(false);
    }
  }

  async function beginOrResume() {
    const active = today?.active_session;
    const task = today?.next_task;
    if (!active && !task) {
      setTab("courses");
      return;
    }
    if (!active && task?.kind === "lab") {
      if (task.target_definition_id) {
        setSelectedLabDefinitionId(task.target_definition_id);
      }
      setTab("labs");
      setMessage("进入课程实验后，先阅读要求并创建工作区，再为本次提交创建不可变快照");
      return;
    }
    await runAction(async () => {
      const nextSession = active
        ? await getSession(active.id)
        : (await startSession(task!.id)).session;
      setSession(nextSession);
      setSessionDraft(String(nextSession.resume.draft ?? nextSession.resume.reflection ?? ""));
      setAssessmentAnswers({});
      setTab("session");
      setMessage(active ? "已恢复到上次学习阶段" : "学习会话已开始");
      await refreshProduct();
    });
  }

  async function changeStage(stage: LearningSession["current_stage"]) {
    if (!session) return;
    await runAction(async () => {
      const updated = await saveSession(session.id, stage, { draft: sessionDraft });
      setSession(updated);
      setMessage("学习现场已保存");
    });
  }

  async function finishSession() {
    if (!session) return;
    await runAction(async () => {
      const completed = await completeSession(session.id, sessionDraft);
      setSession(completed);
      setMessage("本次学习已完成，并已安排复测");
      await refreshProduct();
      setTab("today");
    });
  }

  async function advanceSessionStage() {
    if (!session?.delivery) return;
    await runAction(async () => {
      const current = session.delivery!.current;
      const updated = await completeSessionStage(
        session.id,
        session.current_stage,
        current.assessment_group ? {} : { text: sessionDraft },
      );
      setSession(updated);
      setSessionDraft(String(updated.resume.draft ?? ""));
      setAssessmentAnswers({});
      setMessage("阶段证据已记录，已进入下一阶段");
      await refreshProduct();
    });
  }

  async function submitSessionAssessment(
    itemId: string,
    itemType: string,
  ) {
    if (!session) return;
    const answer = assessmentAnswers[itemId];
    if (
      answer === undefined
      || (typeof answer === "string" && !answer.trim())
      || (Array.isArray(answer) && answer.length === 0)
    ) return;
    await runAction(async () => {
      const attempt = await submitAssessmentAttempt(
        session.id,
        itemId,
        itemType === "true_false" ? answer === "true" : answer,
      );
      const updated = await getSession(session.id);
      setSession(updated);
      setMessage(attempt.feedback.message);
    });
  }

  async function submitQuickNote() {
    if (!quickNote.trim()) return;
    await runAction(async () => {
      await createNote(quickNote, session?.id);
      setQuickNote("");
      setNotes((await getNotes()).items);
      setMessage("问题已记录到本机");
    });
  }

  async function importMaterial() {
    await runAction(async () => {
      const handle = await pickUserDocument();
      setSelectedHandle(handle);
      const result = await importUserDocument(
        handle.file_handle_id,
        materialCourseId || null,
      );
      const [documentResult, inventory] = await Promise.all([
        getUserDocuments(documentQuery),
        getDataInventory(),
      ]);
      setDocuments(documentResult.items);
      setSelectedDocumentId(result.document.id);
      setDocumentLocators(
        (await getDocumentLocators(result.document.id, documentQuery)).items,
      );
      setDataInventory(inventory);
      setMessage(
        result.document.status === "ready"
          ? `教材“${result.document.title}”已复制到本机、建立哈希并完成定位索引`
          : `教材“${result.document.title}”已安全保存；当前 PDF 没有可提取文本`,
      );
    });
  }

  function searchMaterials() {
    setDocumentQuery(documentSearch.trim());
    setMessage(
      documentSearch.trim()
        ? "正在本机教材标题和定位片段中检索"
        : "已显示全部本地教材",
    );
  }

  function editLearningNote(note: LearningNote | null) {
    setEditingLearningNoteId(note?.id ?? null);
    setLearningNoteDraft({
      title: note?.title ?? "",
      body_markdown: note?.body_markdown ?? "",
      course_id: note?.course_id ?? "",
    });
  }

  async function loadMoreDocumentLocators() {
    if (!selectedDocumentId || documentQuery) return;
    await runAction(async () => {
      const result = await getDocumentLocators(
        selectedDocumentId,
        "",
        documentLocators.length,
      );
      setDocumentLocators((current) => [...current, ...result.items]);
      setMessage(`已加载 ${documentLocators.length + result.items.length} 个教材定位片段`);
    });
  }

  async function saveLearningNote() {
    if (!learningNoteDraft.title.trim() || !learningNoteDraft.body_markdown.trim()) return;
    await runAction(async () => {
      const payload = {
        title: learningNoteDraft.title.trim(),
        body_markdown: learningNoteDraft.body_markdown.trim(),
        course_id: learningNoteDraft.course_id || null,
      };
      if (editingLearningNoteId) {
        const current = learningNotes.find((note) => note.id === editingLearningNoteId);
        if (!current) throw new Error("学习笔记已变化，请刷新后重试");
        await updateLearningNote(current.id, current.version, payload);
      } else {
        await createLearningNote(payload);
      }
      const [noteResult, inventory] = await Promise.all([
        getLearningNotes(),
        getDataInventory(),
      ]);
      setLearningNotes(noteResult.items);
      editLearningNote(null);
      setDataInventory(inventory);
      setMessage(editingLearningNoteId ? "学习笔记已更新并保存在本机" : "学习笔记已保存在本机");
    });
  }

  async function startRecoveryDiagnosis() {
    await runAction(async () => {
      const next = await createRecoveryCase();
      setRecoveryCase(next);
      setMessage("恢复案例已建立；请记录最接近的中断原因");
    });
  }

  async function saveRecoveryCause() {
    if (!recoveryCase) return;
    await runAction(async () => {
      const next = await recordRecoveryCause(
        recoveryCase.id,
        recoveryCause,
        recoveryNote,
      );
      setRecoveryCase(next);
      setMessage("中断原因已保存在本机；现在可以运行确定性诊断");
    });
  }

  async function diagnoseRecovery() {
    if (!recoveryCase) return;
    await runAction(async () => {
      const next = await diagnoseRecoveryCase(recoveryCase.id);
      setRecoveryCase(next);
      setMessage("恢复诊断已完成；不会生成机械任务债务");
    });
  }

  async function applyRecovery(action: RecoveryAction) {
    if (!recoveryCase) return;
    await runAction(async () => {
      const next = await applyRecoveryCase(recoveryCase.id, action);
      setRecoveryCase(next);
      await refreshProduct();
      setMessage("恢复动作已应用，原学习证据和会话现场保持不变");
    });
  }

  async function createLocalReport(reportType: "progress" | "recovery") {
    await runAction(async () => {
      const report = await generateLearningReport(reportType);
      const markdown = await getLearningReportMarkdown(report);
      setLearningReport(report);
      setLearningReportMarkdown(markdown);
      setMessage("本地学习报告已生成；未包含作答、笔记、代码或路径正文");
    });
  }

  async function activateCourse(course: Course) {
    await runAction(async () => {
      await enrollCourse(course.id, "primary");
      await refreshProduct();
      setTab("today");
      setMessage("主线课程已启用");
    });
  }

  async function importPackage() {
    await runAction(async () => {
      const handle = await pickCoursePackage();
      setSelectedHandle(handle);
      const result = await importCoursePackage(handle.file_handle_id);
      await refreshProduct();
      setMessage(
        `课程包 ${result.package_record.title} 已导入并完成结构验证；尚未授予信任和执行权限`,
      );
    });
  }

  async function trustPackage(record: CoursePackageRecord) {
    const accepted = window.confirm(
      `仅信任你已核对的课程包。\n\n${record.title}\n\n请确认你已检查来源、许可、Dockerfile 和远程输入。信任不会自动授予执行权限。`,
    );
    if (!accepted) return;
    await runAction(async () => {
      await trustCoursePackage(record.id);
      await refreshProduct();
      setMessage(`课程包 ${record.title} 已记录显式信任；仍需独立执行审计`);
    });
  }

  async function authorizePackage(record: CoursePackageRecord) {
    await runAction(async () => {
      await authorizeCoursePackage(record.id);
      await refreshProduct();
      setMessage(`课程包 ${record.title} 已通过本地执行策略审计，可进入试学`);
    });
  }

  async function toggleEnrollment(course: Course) {
    if (!course.enrollment_id || !course.version || !course.enrollment_status) return;
    await runAction(async () => {
      await updateEnrollment(
        course.enrollment_id!,
        course.enrollment_status === "active" ? "pause" : "resume",
        course.version!,
      );
      await refreshProduct();
      setMessage(course.enrollment_status === "active" ? "主线已暂停，名额仍保留" : "主线已恢复");
    });
  }

  async function submitReview(review: ReviewTask) {
    await runAction(async () => {
      await completeReview(review.id, reviewAnswer);
      setReviewAnswer("");
      setReviews((await getReviews()).items);
      setMessage("复测证据已保存在本机");
    });
  }

  async function prepareLabWorkspace() {
    const definition = labDefinitions.find((item) => item.id === selectedLabDefinitionId);
    if (!definition) return;
    await runAction(async () => {
      const workspace = await createLabWorkspace(definition.id);
      const snapshotResult = await getWorkspaceSnapshots(workspace.id);
      setLabWorkspace(workspace);
      setSnapshots(snapshotResult.items);
      setSelectedSnapshotId(snapshotResult.items[0]?.id ?? "");
      setNotebookOutput(null);
      setMessage("实验工作区已创建，绝对路径只由桌面核心持有");
      await refreshProduct();
    });
  }

  async function snapshotWorkspace() {
    if (!labWorkspace) return;
    await runAction(async () => {
      const snapshot = await createWorkspaceSnapshot(labWorkspace.id);
      const snapshotResult = await getWorkspaceSnapshots(labWorkspace.id);
      setSnapshots(snapshotResult.items);
      setSelectedSnapshotId(snapshot.id);
      setMessage("已创建不可变快照，后续编辑不会改变本次评分输入");
    });
  }

  async function runLab(kind: "run" | "test") {
    if (!labWorkspace || !selectedSnapshotId) return;
    await runAction(async () => {
      const run = await startLabRun(
        labWorkspace.id,
        selectedSnapshotId,
        kind,
        labReflection.trim(),
      );
      setTestRun(run);
      setTestCases([]);
      setNotebookOutput(null);
      setTutorPreview(null);
      setTutorRequest(null);
      setMessage(kind === "test" ? "正式测试已在受限容器中启动" : "公开测试已在受限容器中启动");
    });
  }

  async function cancelLab() {
    if (!testRun) return;
    await runAction(async () => {
      await cancelJob(testRun.job_id);
      const next = await getTestRun(testRun.id);
      setTestRun(next);
      setMessage("实验运行已取消，工作区保留");
    });
  }

  async function previewTutorContext() {
    if (!labWorkspace || !testRun) return;
    await runAction(async () => {
      const preview = await createTutorPreview(
        labWorkspace.id,
        testRun.id,
        tutorAnalysis,
      );
      setTutorPreview(preview);
      setTutorRequest(null);
      setMessage("发送清单已冻结；批准只绑定当前哈希和一次消费");
    });
  }

  async function approveTutorContext() {
    if (!tutorPreview) return;
    await runAction(async () => {
      const approved = await approveTransferPreview(tutorPreview.id);
      setTutorPreview((current) => current ? { ...current, ...approved } : approved);
      setMessage("已批准当前不可变发送清单；源代码变化后请求会失效");
    });
  }

  async function askTutor() {
    if (!tutorPreview) return;
    await runAction(async () => {
      const request = await requestTutorHint(
        tutorPreview.id,
        tutorPreview.manifest_hash,
      );
      setTutorRequest(request);
      setTutorPreview((current) => current ? { ...current, status: "consumed" } : current);
      setMessage("本地安全私教已生成诊断问题，未调用云端 Provider");
    });
  }

  async function saveProfile() {
    await runAction(async () => {
      const next = await updateProfile(timezone);
      setProfile(next);
      setMessage("设置已保存");
    });
  }

  async function toggleAutostart() {
    await runAction(async () => {
      const next = await setAutostart(!autostart);
      setAutostartState(next);
      setMessage(next ? "已启用开机启动" : "已关闭开机启动");
    });
  }

  async function backupCoreData() {
    await runAction(async () => {
      await createBackup();
      const [backupResult, inventory] = await Promise.all([getBackups(), getDataInventory()]);
      setBackups(backupResult.items);
      setDataInventory(inventory);
      setMessage("核心备份已完成；可编辑工作区按清单明确排除");
    });
  }

  async function validateLatestBackup() {
    const latest = backups[0];
    if (!latest) return;
    await runAction(async () => {
      const result = await validateBackup(latest.id);
      setMessage(
        `隔离恢复验证通过：${result.file_count} 个文件，${result.snapshot_reference_count} 个评分快照`,
      );
    });
  }

  async function startProbe() {
    await runAction(async () => {
      const created = await createProbeJob();
      setJob(await getJob(created.job_id));
      setMessage("诊断任务已创建");
    });
  }

  async function stopProbe() {
    if (!job) return;
    await runAction(async () => {
      setJob(await cancelJob(job.id));
      setMessage("已请求取消诊断任务");
    });
  }

  async function pickFile(kind: "course" | "document") {
    try {
      const handle = kind === "course" ? await pickCoursePackage() : await pickUserDocument();
      setSelectedHandle(handle);
      setMessage("文件已登记为一次性句柄，页面未接收绝对路径");
    } catch (error) {
      if (error instanceof Error && error.message.includes("cancelled")) return;
      setMessage(error instanceof Error ? error.message : "文件选择失败");
    }
  }

  async function verifyCredentialLease() {
    const providerId = "diagnostics.release-probe";
    if (!credentialProbe) {
      setMessage("请输入仅用于本次诊断的临时测试值");
      return;
    }
    await runAction(async () => {
      try {
        await storeProviderSecret(providerId, credentialProbe);
        const created = await createProbeJob();
        await prepareProviderLease(providerId, created.job_id);
        setJob(await getJob(created.job_id));
        setMessage("Credential Manager 单任务租约验证完成");
      } finally {
        await deleteProviderSecret(providerId).catch(() => undefined);
        setCredentialProbe("");
      }
    });
  }

  const pendingReviews = reviews.filter((review) => review.status === "pending");
  const coreState = health?.status ?? "unknown";
  const selectedDocument = documents.find(
    (document) => document.id === selectedDocumentId,
  ) ?? null;
  const selectedLabDefinition = labDefinitions.find(
    (definition) => definition.id === selectedLabDefinitionId,
  ) ?? null;

  return (
    <div className="product-shell">
      <aside className="sidebar">
        <div className="brand-mark" aria-label="CS Academy Local">
          <span className="brand-glyph">CS</span>
          <span>Academy Local</span>
        </div>
        <nav aria-label="主导航">
          {TABS.map(([id, label]) => (
            <button
              className={`nav-item ${tab === id ? "active" : ""}`}
              key={id}
              onClick={() => setTab(id)}
            >
              {label}
              {id === "reviews" && pendingReviews.length > 0 ? <span>{pendingReviews.length}</span> : null}
            </button>
          ))}
        </nav>
        <div className="sidebar-status">
          <StatusDot state={coreState} />
          <span>{health?.status === "ready" ? "本地核心已就绪" : "正在启动"}</span>
        </div>
      </aside>

      <main className="workspace">
        <header className="workspace-header">
          <div>
            <p className="eyebrow">LOCAL FIRST · SINGLE USER</p>
            <h1>{tab === "session" ? "学习会话" : TABS.find(([id]) => id === tab)?.[1]}</h1>
          </div>
          <div className="message" role="status">{message}</div>
        </header>

        {tab === "today" ? (
          <section className="page-grid">
            <article className="focus-card">
              <p className="eyebrow">{today?.mode === "recovery" ? "恢复模式" : "今日下一步"}</p>
              <h2>{today?.active_session?.task_title ?? today?.next_task?.title ?? "先选择一门主线课程"}</h2>
              <p>{today?.reason ?? "正在生成今日计划…"}</p>
              <div className="metric-row">
                <span>预计 {today?.estimated_minutes ?? 0} 分钟</span>
                <span>{today?.review_count ?? 0} 项复习</span>
              </div>
              <button className="button primary" disabled={busy} onClick={() => void beginOrResume()}>
                {today?.active_session
                  ? "继续上次学习"
                  : today?.next_task?.kind === "lab"
                    ? "进入实验"
                    : today?.next_task
                      ? "开始今日学习"
                      : "前往课程"}
              </button>
            </article>
            <article className="side-card">
              {recoveryStatus?.required ? (
                <>
                  <p className="eyebrow">RECOVERY DIAGNOSIS</p>
                  <h2>先恢复上下文，不累积任务债务</h2>
                  <p>{recoveryStatus.explanation}</p>
                  <div className="metric-row">
                    <span>{recoveryStatus.causes.join(" · ")}</span>
                    <span>{recoveryStatus.due_review_count} 项到期复测</span>
                  </div>
                  {!recoveryCase ? (
                    <button
                      className="button secondary"
                      disabled={busy}
                      onClick={() => void startRecoveryDiagnosis()}
                    >
                      开始恢复诊断
                    </button>
                  ) : recoveryCase.status === "open" ? (
                    <>
                      <label>
                        最接近的中断原因
                        <select
                          value={recoveryCause}
                          onChange={(event) => setRecoveryCause(event.target.value as RecoveryCause)}
                        >
                          <option value="knowledge">知识连接不稳</option>
                          <option value="schedule">时间安排变化</option>
                          <option value="environment">开发环境问题</option>
                          <option value="health">健康或精力</option>
                          <option value="unknown">暂时不确定</option>
                        </select>
                      </label>
                      <textarea
                        value={recoveryNote}
                        onChange={(event) => setRecoveryNote(event.target.value)}
                        placeholder="可选：只记录事实，不做自我评价"
                      />
                      <button className="button secondary" disabled={busy} onClick={() => void saveRecoveryCause()}>
                        保存原因
                      </button>
                    </>
                  ) : recoveryCase.status === "cause_recorded" ? (
                    <button className="button secondary" disabled={busy} onClick={() => void diagnoseRecovery()}>
                      运行本地诊断
                    </button>
                  ) : recoveryCase.status === "diagnosed" ? (
                    <>
                      <p>{recoveryCase.diagnostic?.explanation}</p>
                      <div className="action-row">
                        {recoveryCase.diagnostic?.recommended_actions.map((action) => (
                          <button
                            className="button secondary"
                            disabled={busy}
                            key={action}
                            onClick={() => void applyRecovery(action)}
                          >
                            {RECOVERY_ACTION_LABELS[action]}
                          </button>
                        ))}
                      </div>
                    </>
                  ) : (
                    <span className="state-pill">已应用：{recoveryCase.applied_action}</span>
                  )}
                </>
              ) : (
                <>
                  <p className="eyebrow">QUICK NOTE</p>
                  <h2>快速记录问题</h2>
                  <textarea
                    value={quickNote}
                    onChange={(event) => setQuickNote(event.target.value)}
                    placeholder="只记录你的问题、假设或待验证点"
                  />
                  <button className="button secondary" disabled={busy || !quickNote.trim()} onClick={() => void submitQuickNote()}>
                    保存到本机
                  </button>
                </>
              )}
            </article>
          </section>
        ) : null}

        {tab === "session" && session ? (
          <section className="session-layout">
            <article className="focus-card">
              <p className="eyebrow">{session.task_kind}</p>
              <h2>{session.task_title}</h2>
              <p>{session.task_reason}</p>
              {session.delivery ? (
                <>
                  <div className="stage-row" aria-label="课程包学习阶段">
                    {session.delivery.stages.map((stage) => (
                      <span
                        className={`stage-chip stage-${stage.status}`}
                        key={stage.key}
                      >
                        {STAGE_LABELS[stage.key] ?? stage.key}
                        <small>{stage.estimated_minutes} 分钟</small>
                      </span>
                    ))}
                  </div>

                  <section className="lesson-stage">
                    <div className="lesson-stage-heading">
                      <div>
                        <p className="eyebrow">CURRENT STAGE</p>
                        <h3>{STAGE_LABELS[session.delivery.current.key] ?? session.delivery.current.key}</h3>
                      </div>
                      <span className="state-pill">
                        {session.delivery.current.estimated_minutes} 分钟
                      </span>
                    </div>
                    {session.delivery.current.resources.map((resource) => (
                      <article className="course-resource" key={resource.id}>
                        <h4>{resource.title}</h4>
                        {resource.content_text ? (
                          <pre className="markdown-source">{resource.content_text}</pre>
                        ) : null}
                        {resource.external_url ? (
                          <p className="external-reference">
                            外部参考仅登记链接，不包含在课程包中：
                            <code>{resource.external_url}</code>
                          </p>
                        ) : null}
                      </article>
                    ))}

                    {session.delivery.current.assessment_group ? (
                      <section className="assessment-group">
                        <h4>{session.delivery.current.assessment_group.title}</h4>
                        <p>判断题必须正确；开放题只检查是否留下足够的独立解释，不把长度冒充正确性。</p>
                        {session.delivery.current.assessment_group.items.map((item) => (
                          <article className="assessment-item" key={item.id}>
                            <div className="assessment-heading">
                              <strong>{item.prompt}</strong>
                              {item.latest_outcome ? (
                                <span className={`case-status case-${item.latest_outcome === "correct" || item.latest_outcome === "submitted" ? "passed" : "failed"}`}>
                                  {item.latest_outcome === "correct"
                                    ? "正确"
                                    : item.latest_outcome === "submitted"
                                      ? "已记录"
                                      : "需修正"}
                                </span>
                              ) : null}
                            </div>
                            {item.config.options ? (
                              <div className="assessment-options">
                                {item.config.options.map((option) => {
                                  const multiple = item.type === "multiple_choice";
                                  const current = assessmentAnswers[item.id];
                                  const checked = multiple
                                    ? Array.isArray(current) && current.includes(option.id)
                                    : current === option.id;
                                  return (
                                    <label key={option.id}>
                                      <input
                                        checked={checked}
                                        name={item.id}
                                        type={multiple ? "checkbox" : "radio"}
                                        onChange={(event) => {
                                          if (multiple) {
                                            const values = Array.isArray(current) ? current : [];
                                            setAssessmentAnswers((answers) => ({
                                              ...answers,
                                              [item.id]: event.target.checked
                                                ? [...values, option.id]
                                                : values.filter((value) => value !== option.id),
                                            }));
                                          } else {
                                            setAssessmentAnswers((answers) => ({
                                              ...answers,
                                              [item.id]: option.id,
                                            }));
                                          }
                                        }}
                                      />
                                      <span>{option.label}</span>
                                    </label>
                                  );
                                })}
                              </div>
                            ) : (
                              <textarea
                                value={typeof assessmentAnswers[item.id] === "string" ? assessmentAnswers[item.id] as string : ""}
                                onChange={(event) => setAssessmentAnswers((answers) => ({
                                  ...answers,
                                  [item.id]: event.target.value,
                                }))}
                                placeholder={`用自己的话作答，至少 ${item.config.minimum_characters ?? 1} 个字符。`}
                              />
                            )}
                            {item.latest_feedback ? <p>{item.latest_feedback.message}</p> : null}
                            <button
                              className="button secondary"
                              disabled={busy || assessmentAnswers[item.id] === undefined}
                              onClick={() => void submitSessionAssessment(item.id, item.type)}
                            >
                              提交本题
                            </button>
                          </article>
                        ))}
                      </section>
                    ) : (
                      <textarea
                        className="session-editor"
                        value={sessionDraft}
                        onChange={(event) => setSessionDraft(event.target.value)}
                        placeholder={
                          session.delivery.current.key === "reflection"
                            ? "比较学习前判断、练习证据和下一步；不要把“看完了”写成掌握。"
                            : "先独立写下判断和依据；这份证据会用于恢复与后续复盘。"
                        }
                      />
                    )}
                  </section>

                  <div className="action-row">
                    {!session.delivery.current.assessment_group ? (
                      <button
                        className="button secondary"
                        disabled={busy}
                        onClick={() => void changeStage(session.current_stage)}
                      >
                        保存当前现场
                      </button>
                    ) : null}
                    {session.delivery.current.key === "reflection" ? (
                      <button
                        className="button primary"
                        disabled={busy || sessionDraft.trim().length < 40}
                        onClick={() => void finishSession()}
                      >
                        提交复盘并安排两天后复测
                      </button>
                    ) : (
                      <button
                        className="button primary"
                        disabled={
                          busy
                          || (!session.delivery.current.assessment_group && sessionDraft.trim().length < 20)
                          || (
                            session.delivery.current.assessment_group?.required
                            && !session.delivery.current.assessment_group.items.every(
                              assessmentSatisfied,
                            )
                          )
                        }
                        onClick={() => void advanceSessionStage()}
                      >
                        提交阶段证据并继续
                      </button>
                    )}
                  </div>
                </>
              ) : (
                <>
                  <div className="stage-row" aria-label="学习阶段">
                    {(["teaching", "practice", "reflection"] as const).map((stage) => (
                      <button
                        className={session.current_stage === stage ? "active" : ""}
                        key={stage}
                        onClick={() => void changeStage(stage)}
                      >
                        {STAGE_LABELS[stage]}
                      </button>
                    ))}
                  </div>
                  <textarea
                    className="session-editor"
                    value={sessionDraft}
                    onChange={(event) => setSessionDraft(event.target.value)}
                    placeholder="写下你的目标、尝试、反例和复盘。系统不会替你作答。"
                  />
                  <div className="action-row">
                    <button className="button secondary" disabled={busy} onClick={() => void changeStage(session.current_stage)}>保存现场</button>
                    <button className="button primary" disabled={busy || sessionDraft.trim().length < 3} onClick={() => void finishSession()}>完成并安排复测</button>
                  </div>
                </>
              )}
            </article>
          </section>
        ) : null}

        {tab === "courses" ? (
          <section className="card-list">
            <article className="list-card">
              <div>
                <p className="eyebrow">COURSE PACKAGE</p>
                <h2>导入本地课程包</h2>
                <p>导入会校验 ZIP 安全、Schema、内容哈希和 package.lock，只登记为 Validated。</p>
              </div>
              <div className="course-action">
                <button className="button secondary" disabled={busy} onClick={() => void importPackage()}>
                  选择并导入
                </button>
              </div>
            </article>
            {packageRecords.map((record) => (
              <article className="list-card" key={record.id}>
                <div>
                  <p className="eyebrow">{record.package_key} · {record.package_version}</p>
                  <h2>{record.title}</h2>
                  <p>{record.description}</p>
                </div>
                <div className="course-action">
                  <span className="state-pill">{record.lifecycle_status}</span>
                  {record.lifecycle_status === "Validated" ? (
                    <button
                      className="button secondary"
                      disabled={busy}
                      onClick={() => void trustPackage(record)}
                    >
                      核对并信任
                    </button>
                  ) : null}
                  {record.lifecycle_status === "Trusted" ? (
                    <button
                      className="button secondary"
                      disabled={busy}
                      onClick={() => void authorizePackage(record)}
                    >
                      执行策略审计
                    </button>
                  ) : null}
                </div>
              </article>
            ))}
            {courses.map((course) => (
              <article className="list-card" key={course.id}>
                <div>
                  <p className="eyebrow">{course.role ?? "可选课程"}</p>
                  <h2>{course.title}</h2>
                  <p>{course.summary}</p>
                </div>
                <div className="course-action">
                  {course.enrollment_status ? (
                    <>
                      <span className="state-pill">{course.enrollment_status}</span>
                      <button className="button secondary" disabled={busy} onClick={() => void toggleEnrollment(course)}>
                        {course.enrollment_status === "active" ? "暂停主线" : "恢复主线"}
                      </button>
                    </>
                  ) : (
                    <button className="button primary" disabled={busy} onClick={() => void activateCourse(course)}>设为主线</button>
                  )}
                </div>
              </article>
            ))}
          </section>
        ) : null}

        {tab === "labs" ? (
          <section className="lab-layout">
            {labDefinitions.length === 0 ? (
              <EmptyState title="暂无可执行实验" body="只有已验证、已信任并可执行的课程内容才会出现在这里。" />
            ) : (
              <>
                <article className="lab-brief">
                  <p className="eyebrow">
                    {selectedLabDefinition?.runner_type === "notebook"
                      ? "NOTEBOOK · RESTRICTED RUNNER"
                      : "PYTHON PROJECT · RESTRICTED RUNNER"}
                  </p>
                  <label>
                    实验
                    <select
                      value={selectedLabDefinitionId}
                      onChange={(event) => {
                        setSelectedLabDefinitionId(event.target.value);
                        setLabWorkspace(null);
                        setTestRun(null);
                        setTestCases([]);
                        setNotebookOutput(null);
                      }}
                    >
                      {labDefinitions.map((definition) => (
                        <option key={definition.id} value={definition.id}>
                          {definition.title}
                        </option>
                      ))}
                    </select>
                  </label>
                  <h2>{selectedLabDefinition?.title}</h2>
                  <p>{selectedLabDefinition?.summary}</p>
                  <ol>
                    <li>
                      创建核心托管工作区，并在 VS Code 中完成
                      {selectedLabDefinition?.runner_type === "notebook"
                        ? " analysis.ipynb。"
                        : labWorkspace?.editable_files.length
                          ? ` ${labWorkspace.editable_files.join("、")}。`
                          : "课程包登记的可编辑文件。"}
                    </li>
                    <li>每次评分前创建不可变快照；评分只读取该快照的副本。</li>
                    <li>
                      {selectedLabDefinition?.runner_type === "notebook"
                        ? "旧输出会被清除；全新 kernel 从第一格执行，主动内容不会进入页面。"
                        : "先运行公开用例，再写下判断并提交包含隐藏用例的正式测试。"}
                    </li>
                  </ol>
                  {!labWorkspace ? (
                    <button className="button primary" disabled={busy} onClick={() => void prepareLabWorkspace()}>
                      创建实验工作区
                    </button>
                  ) : (
                    <div className="action-row">
                      <button
                        className="button secondary"
                        disabled={busy}
                        onClick={() => void openWorkspaceEditor(labWorkspace.id).then(
                          () => setMessage("已在 VS Code 中打开登记工作区"),
                          (error) => setMessage(error instanceof Error ? error.message : "VS Code 打开失败"),
                        )}
                      >
                        在 VS Code 中编辑
                      </button>
                      <button className="button primary" disabled={busy} onClick={() => void snapshotWorkspace()}>
                        创建不可变快照
                      </button>
                    </div>
                  )}
                </article>

                {labWorkspace ? (
                  <article className="lab-console">
                    <div className="lab-console-header">
                      <div>
                        <p className="eyebrow">SCORING INPUT</p>
                        <h2>测试与评分</h2>
                      </div>
                      <span className="state-pill">{labWorkspace.status}</span>
                    </div>
                    <label>
                      评分快照
                      <select
                        value={selectedSnapshotId}
                        onChange={(event) => setSelectedSnapshotId(event.target.value)}
                      >
                        <option value="">请先创建快照</option>
                        {snapshots.map((snapshot) => (
                          <option key={snapshot.id} value={snapshot.id}>
                            {new Date(snapshot.created_at).toLocaleString()} · {snapshot.manifest_hash.slice(0, 10)}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label>
                      提交前复盘
                      <textarea
                        value={labReflection}
                        onChange={(event) => setLabReflection(event.target.value)}
                        placeholder="写下你本次修改的假设、验证方法或仍不确定的边界。"
                      />
                    </label>
                    <div className="action-row">
                      <button
                        className="button secondary"
                        disabled={busy || !selectedSnapshotId || Boolean(testRun && !TERMINAL_JOB_STATUSES.has(testRun.status))}
                        onClick={() => void runLab("run")}
                      >
                        运行公开用例
                      </button>
                      <button
                        className="button primary"
                        disabled={busy || !selectedSnapshotId || labReflection.trim().length < 3 || Boolean(testRun && !TERMINAL_JOB_STATUSES.has(testRun.status))}
                        onClick={() => void runLab("test")}
                      >
                        提交正式测试
                      </button>
                      {testRun && !TERMINAL_JOB_STATUSES.has(testRun.status) ? (
                        <button className="button danger" onClick={() => void cancelLab()}>
                          取消运行
                        </button>
                      ) : null}
                    </div>
                    {testRun ? (
                      <div className="test-result" aria-live="polite">
                        <div className="test-score">
                          <span>{testRun.kind === "test" ? "正式测试" : "公开运行"}</span>
                          <strong>
                            {testRun.score ?? "—"} / {testRun.max_score ?? "—"}
                          </strong>
                          <span>{testRun.status}</span>
                        </div>
                        {testCases.length > 0 ? (
                          <ul className="case-list">
                            {testCases.map((testCase) => (
                              <li key={`${testCase.visibility}-${testCase.public_id}`}>
                                <span className={`case-status case-${testCase.status}`}>
                                  {testCase.status === "passed" ? "通过" : testCase.status === "failed" ? "未通过" : "错误"}
                                </span>
                                <div>
                                  <strong>{testCase.visibility === "hidden" ? "隐藏边界用例" : testCase.public_id}</strong>
                                  <p>{testCase.message}</p>
                                </div>
                                <span>{testCase.points}/{testCase.max_points}</span>
                              </li>
                            ))}
                          </ul>
                        ) : null}
                      </div>
                    ) : null}
                    {notebookOutput ? (
                      <section className="tutor-response">
                        <p className="eyebrow">SANITIZED NOTEBOOK OUTPUT</p>
                        <h2>Notebook 纯文本输出</h2>
                        {notebookOutput.cells.flatMap((cell) => cell.outputs).map((output, index) => (
                          <pre key={`${output.text}-${index}`}>{output.text}</pre>
                        ))}
                        <p>
                          已阻断：
                          {notebookOutput.blocked_mime_types.length > 0
                            ? notebookOutput.blocked_mime_types.join("、")
                            : "无"}
                        </p>
                      </section>
                    ) : null}
                    {testRun?.status === "completed"
                      && testRun.score !== null
                      && testRun.max_score !== null
                      && testRun.score < testRun.max_score ? (
                      <section className="tutor-panel">
                        <div>
                          <p className="eyebrow">STRICT TUTOR · LOCAL SAFE FALLBACK</p>
                          <h2>先分析，再请求提示</h2>
                          <p>私教只提出概念和诊断问题，不提供代码、伪代码或逐行修改。</p>
                        </div>
                        <div className="tutor-analysis-grid">
                          {([
                            ["expected", "你的预期"],
                            ["actual", "实际结果"],
                            ["attempted", "已经尝试"],
                            ["error_hypothesis", "错误假设"],
                          ] as const).map(([field, label]) => (
                            <label key={field}>
                              {label}
                              <textarea
                                value={tutorAnalysis[field]}
                                onChange={(event) => setTutorAnalysis((current) => ({
                                  ...current,
                                  [field]: event.target.value,
                                }))}
                              />
                            </label>
                          ))}
                        </div>
                        {!tutorPreview ? (
                          <button
                            className="button secondary"
                            disabled={busy || !Object.values(tutorAnalysis).every((value) => value.trim().length >= 3)}
                            onClick={() => void previewTutorContext()}
                          >
                            生成不可变发送清单
                          </button>
                        ) : (
                          <div className="transfer-preview">
                            <div className="transfer-heading">
                              <strong>待发送清单</strong>
                              <span className="state-pill">{tutorPreview.status}</span>
                            </div>
                            <ul>
                              {tutorPreview.manifest.items.map((item) => (
                                <li key={`${item.name}-${item.content_hash}`}>
                                  <span>{item.name}</span>
                                  <span>{item.size_bytes} B</span>
                                  <code>{item.content_hash.slice(0, 12)}</code>
                                </li>
                              ))}
                            </ul>
                            <p>明确排除：{tutorPreview.excluded_categories?.join("、")}</p>
                            {tutorPreview.status === "draft" ? (
                              <button className="button secondary" disabled={busy} onClick={() => void approveTutorContext()}>
                                批准一次发送
                              </button>
                            ) : tutorPreview.status === "approved" ? (
                              <button className="button primary" disabled={busy} onClick={() => void askTutor()}>
                                获取诊断问题
                              </button>
                            ) : null}
                          </div>
                        )}
                        {tutorRequest ? (
                          <div className="tutor-response">
                            <p className="eyebrow">{tutorRequest.response.response_type}</p>
                            <ul>
                              {tutorRequest.response.questions.map((question) => (
                                <li key={question}>{question}</li>
                              ))}
                            </ul>
                            <strong>{tutorRequest.response.next_user_action}</strong>
                            <p>{tutorRequest.response.policy_summary}</p>
                          </div>
                        ) : null}
                      </section>
                    ) : null}
                    <p className="privacy-copy">
                      隐藏输入、期望输出、教师文件、绝对路径和容器内部错误不会进入此页面。
                    </p>
                  </article>
                ) : null}
              </>
            )}
          </section>
        ) : null}

        {tab === "reviews" ? (
          <section className="card-list">
            {pendingReviews.length === 0 ? (
              <EmptyState title="今天没有待复测内容" body="完成学习会话后，系统会生成延迟复测任务。" />
            ) : pendingReviews.map((review) => (
              <article className="list-card review-card" key={review.id}>
                <div>
                  <p className="eyebrow">DELAYED RETEST</p>
                  <h2>{review.prompt}</h2>
                </div>
                <textarea value={reviewAnswer} onChange={(event) => setReviewAnswer(event.target.value)} placeholder="不看笔记，先独立回答" />
                <button className="button primary" disabled={busy || reviewAnswer.trim().length < 3} onClick={() => void submitReview(review)}>提交复测证据</button>
              </article>
            ))}
          </section>
        ) : null}

        {tab === "records" ? (
          <section className="records-layout">
            <article className="materials-panel">
              <div className="records-heading">
                <div>
                  <p className="eyebrow">LOCAL MATERIALS</p>
                  <h2>本地教材与定位检索</h2>
                  <p>支持 PDF、Markdown 和 UTF-8 纯文本。原文件、哈希和定位片段只保存在本机。</p>
                </div>
                <div className="material-import">
                  <label>
                    关联课程
                    <select
                      value={materialCourseId}
                      onChange={(event) => setMaterialCourseId(event.target.value)}
                    >
                      <option value="">暂不关联</option>
                      {courses.map((course) => (
                        <option key={course.id} value={course.id}>{course.title}</option>
                      ))}
                    </select>
                  </label>
                  <button className="button primary" disabled={busy} onClick={() => void importMaterial()}>
                    导入本地教材
                  </button>
                </div>
              </div>
              <div className="material-search">
                <label>
                  本机检索
                  <input
                    value={documentSearch}
                    onChange={(event) => setDocumentSearch(event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter") searchMaterials();
                    }}
                    placeholder="搜索标题或教材正文片段"
                  />
                </label>
                <button className="button secondary" onClick={searchMaterials}>检索</button>
                {documentQuery ? (
                  <button
                    className="button secondary"
                    onClick={() => {
                      setDocumentSearch("");
                      setDocumentQuery("");
                    }}
                  >
                    清除
                  </button>
                ) : null}
              </div>
              <div className="materials-split">
                <div className="document-list" aria-label="本地教材列表">
                  {documents.length === 0 ? (
                    <p className="empty-copy">
                      {documentQuery ? "没有匹配的本地教材。" : "还没有导入本地教材。"}
                    </p>
                  ) : documents.map((document) => (
                    <button
                      key={document.id}
                      className={`document-item ${document.id === selectedDocumentId ? "active" : ""}`}
                      aria-pressed={document.id === selectedDocumentId}
                      onClick={() => setSelectedDocumentId(document.id)}
                    >
                      <strong>{document.title}</strong>
                      <span>{document.course_title ?? "未关联课程"}</span>
                      <small>
                        {document.page_count
                          ? `${document.page_count} 页`
                          : `${document.locator_count} 个定位片段`}
                        {" · "}
                        {(document.size_bytes / 1024).toFixed(1)} KB
                      </small>
                    </button>
                  ))}
                </div>
                <div className="document-reader">
                  {selectedDocument ? (
                    <>
                      <div className="document-reader-heading">
                        <div>
                          <p className="eyebrow">{selectedDocument.mime_type}</p>
                          <h3>{selectedDocument.title}</h3>
                          <span>{selectedDocument.source_name} · SHA-256 {selectedDocument.sha256.slice(0, 12)}…</span>
                        </div>
                        <span className="state-pill">
                          {selectedDocument.status === "ready" ? "可检索" : "无可提取文本"}
                        </span>
                      </div>
                      {documentLocators.length === 0 ? (
                        <p className="empty-copy">
                          {documentQuery
                            ? "当前教材没有匹配的定位片段。"
                            : "该文件已安全保存，但没有可显示的文本定位片段。"}
                        </p>
                      ) : (
                        <div className="locator-list">
                          {documentLocators.map((locator) => (
                            <section className="locator-card" key={locator.id}>
                              <div>
                                <strong>{locator.label}</strong>
                                <span>{locator.locator_type} · {locator.content_hash.slice(0, 10)}…</span>
                              </div>
                              <pre>{locator.content_text || "此页没有可提取文本。"}</pre>
                            </section>
                          ))}
                          {!documentQuery && documentLocators.length < selectedDocument.locator_count ? (
                            <button
                              className="button secondary"
                              disabled={busy}
                              onClick={() => void loadMoreDocumentLocators()}
                            >
                              加载更多定位片段
                            </button>
                          ) : null}
                        </div>
                      )}
                    </>
                  ) : (
                    <p className="empty-copy">选择一份教材查看它的本地定位片段。</p>
                  )}
                </div>
              </div>
            </article>

            <article className="learning-note-panel">
              <div>
                <p className="eyebrow">LEARNING NOTES</p>
                <h2>{editingLearningNoteId ? "编辑学习笔记" : "新建学习笔记"}</h2>
                <p>正文按 Markdown 原文保存；不会自动发送给 AI，也不会执行其中的 HTML 或脚本。</p>
              </div>
              <div className="learning-note-editor">
                <label>
                  标题
                  <input
                    value={learningNoteDraft.title}
                    onChange={(event) => setLearningNoteDraft((current) => ({
                      ...current,
                      title: event.target.value,
                    }))}
                    placeholder="这份笔记要解决什么问题？"
                  />
                </label>
                <label>
                  关联课程
                  <select
                    value={learningNoteDraft.course_id}
                    onChange={(event) => setLearningNoteDraft((current) => ({
                      ...current,
                      course_id: event.target.value,
                    }))}
                  >
                    <option value="">暂不关联</option>
                    {courses.map((course) => (
                      <option key={course.id} value={course.id}>{course.title}</option>
                    ))}
                  </select>
                </label>
                <label className="note-body-field">
                  Markdown 正文
                  <textarea
                    value={learningNoteDraft.body_markdown}
                    onChange={(event) => setLearningNoteDraft((current) => ({
                      ...current,
                      body_markdown: event.target.value,
                    }))}
                    placeholder={"## 当前理解\n\n写下自己的解释、反例和仍需验证的问题。"}
                  />
                </label>
                <div className="action-row">
                  <button
                    className="button primary"
                    disabled={
                      busy
                      || !learningNoteDraft.title.trim()
                      || !learningNoteDraft.body_markdown.trim()
                    }
                    onClick={() => void saveLearningNote()}
                  >
                    {editingLearningNoteId ? "保存更新" : "保存笔记"}
                  </button>
                  {editingLearningNoteId ? (
                    <button className="button secondary" onClick={() => editLearningNote(null)}>
                      取消编辑
                    </button>
                  ) : null}
                </div>
              </div>
              <div className="learning-note-list">
                {learningNotes.length === 0 ? (
                  <p className="empty-copy">还没有学习笔记。</p>
                ) : learningNotes.map((note) => (
                  <button
                    className={`learning-note-item ${note.id === editingLearningNoteId ? "active" : ""}`}
                    key={note.id}
                    onClick={() => editLearningNote(note)}
                  >
                    <strong>{note.title}</strong>
                    <span>{note.course_title ?? "未关联课程"} · 版本 {note.version}</span>
                    <p>{note.body_markdown.slice(0, 150)}</p>
                    <time>{new Date(note.updated_at).toLocaleString()}</time>
                  </button>
                ))}
              </div>
            </article>

            <article className="quick-note-history">
              <div>
                <p className="eyebrow">QUICK NOTES</p>
                <h2>快速问题记录</h2>
              </div>
              {notes.length === 0 ? (
                <p className="empty-copy">在今日页或学习会话中记录第一个问题。</p>
              ) : notes.map((note) => (
                <div className="note-card" key={note.id}>
                  <p>{note.body}</p>
                  <time>{new Date(note.created_at).toLocaleString()}</time>
                </div>
              ))}
            </article>
          </section>
        ) : null}

        {tab === "reports" ? (
          <section className="card-list">
            <article className="list-card">
              <div>
                <p className="eyebrow">LOCAL REPORT</p>
                <h2>生成本地学习报告</h2>
                <p>报告只聚合证据计数，不包含作答、笔记、代码、路径或隐藏测试正文。</p>
              </div>
              <div className="course-action">
                <button
                  className="button secondary"
                  disabled={busy}
                  onClick={() => void createLocalReport("progress")}
                >
                  生成进度报告
                </button>
                <button
                  className="button secondary"
                  disabled={busy}
                  onClick={() => void createLocalReport("recovery")}
                >
                  生成恢复报告
                </button>
              </div>
            </article>
            {learningReport ? (
              <article className="focus-card">
                <p className="eyebrow">
                  {learningReport.report_type} · {learningReport.snapshot_hash.slice(0, 12)}
                </p>
                <h2>不可变证据快照</h2>
                <div className="metric-row">
                  {Object.entries(learningReport.content.metrics).map(([key, value]) => (
                    <span key={key}>{REPORT_METRIC_LABELS[key] ?? key}：{value}</span>
                  ))}
                </div>
                <pre>{learningReportMarkdown}</pre>
              </article>
            ) : null}
          </section>
        ) : null}

        {tab === "settings" ? (
          <section className="settings-card">
            <p className="eyebrow">PROFILE</p>
            <h2>本地学习设置</h2>
            <label>
              时区
              <input value={timezone} onChange={(event) => setTimezone(event.target.value)} />
            </label>
            <label>
              界面语言
              <input value={profile?.locale ?? "zh-CN"} disabled />
            </label>
            <label className="check-row">
              <input
                type="checkbox"
                checked={autostart}
                onChange={() => void toggleAutostart()}
              />
              Windows 登录后自动启动
            </label>
            <button className="button primary" disabled={busy} onClick={() => void saveProfile()}>保存设置</button>
            <button
              className="button secondary"
              disabled={busy}
              onClick={() => void runAction(async () => {
                await showNotification("today-brief");
                setMessage("已发送本机测试提醒");
              })}
            >
              发送测试提醒
            </button>
            <p className="privacy-copy">学习记录、笔记、作答与复测证据默认只保存在本机。</p>
            <section className="backup-panel">
              <div>
                <p className="eyebrow">CORE BACKUP</p>
                <h2>备份与隔离验证</h2>
                <p>
                  当前本机保存 {Object.values(dataInventory?.counts ?? {}).reduce((sum, count) => sum + count, 0)} 条核心记录，
                  已有 {backups.length} 份完整标记备份。
                </p>
              </div>
              {backups[0] ? (
                <div className="backup-summary">
                  <strong>{new Date(backups[0].created_at).toLocaleString()}</strong>
                  <span>{backups[0].file_count} 个文件 · {(backups[0].total_bytes / 1024).toFixed(1)} KB</span>
                  <span>明确排除：{backups[0].exclusions.map((item) => item.path).join("、")}</span>
                </div>
              ) : null}
              <div className="action-row">
                <button className="button primary" disabled={busy} onClick={() => void backupCoreData()}>
                  创建核心备份
                </button>
                <button className="button secondary" disabled={busy || backups.length === 0} onClick={() => void validateLatestBackup()}>
                  隔离验证最新备份
                </button>
              </div>
              <p className="privacy-copy">
                验证只在隔离目录检查 manifest、逐文件哈希、SQLite 完整性、外键和快照引用，不会覆盖当前数据。
              </p>
            </section>
          </section>
        ) : null}

        {tab === "diagnostics" ? (
          <section className="diagnostics-grid">
            <article className="status-card">
              <div className="card-label">TEACHING CORE</div>
              <div className="card-value"><StatusDot state={coreState} />{health?.status ?? "unknown"}</div>
              <div className="card-meta">FastAPI Sidecar · {health?.api_version ?? "—"}</div>
            </article>
            <article className="status-card">
              <div className="card-label">SQLITE</div>
              <div className="card-value">{system?.sqlite.version ?? "—"}</div>
              <div className="card-meta">journal: {system?.sqlite.journal_mode ?? "—"}</div>
            </article>
            <article className="diagnostic-card">
              <h2>受控本机能力</h2>
              <div className="action-row">
                <button className="button secondary" onClick={() => void pickFile("course")}>选择课程包</button>
                <button className="button secondary" onClick={() => void pickFile("document")}>选择教材</button>
                <button className="button secondary" onClick={() => void openWorkspaceEditor("m0-fixed")}>打开登记工作区</button>
              </div>
              {selectedHandle ? <p>一次性句柄已生成，有效期 {selectedHandle.expires_in_seconds} 秒。</p> : null}
            </article>
            <article className="diagnostic-card">
              <h2>凭据租约</h2>
              <input
                aria-label="临时凭据测试值"
                className="secret-input"
                type="password"
                autoComplete="off"
                value={credentialProbe}
                onChange={(event) => setCredentialProbe(event.target.value)}
                placeholder="临时测试值"
              />
              <button className="button secondary" onClick={() => void verifyCredentialLease()}>验证后立即删除</button>
            </article>
            <article className="diagnostic-card">
              <h2>任务与取消</h2>
              {job && !TERMINAL_JOB_STATUSES.has(job.status) ? (
                <button className="button danger" onClick={() => void stopProbe()}>取消任务</button>
              ) : (
                <button className="button primary" onClick={() => void startProbe()}>开始诊断任务</button>
              )}
              {job ? <div className="job-row"><span>{job.status}</span><progress max="100" value={job.progress} /><span>{job.progress}%</span></div> : null}
            </article>
          </section>
        ) : null}
      </main>
    </div>
  );
}
