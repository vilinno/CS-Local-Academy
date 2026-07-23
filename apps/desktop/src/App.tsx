import { useCallback, useEffect, useState } from "react";
import {
  cancelJob,
  completeReview,
  completeSession,
  createNote,
  createProbeJob,
  deleteProviderSecret,
  enrollCourse,
  getCourses,
  getAutostart,
  getHealth,
  getJob,
  getNotes,
  getProfile,
  getReviews,
  getSession,
  getSystemStatus,
  getToday,
  openWorkspaceEditor,
  pickCoursePackage,
  pickUserDocument,
  prepareProviderLease,
  saveSession,
  setAutostart,
  showNotification,
  startSession,
  storeProviderSecret,
  updateEnrollment,
  updateProfile,
  type Course,
  type Health,
  type Job,
  type LearningSession,
  type OpaqueFileHandle,
  type Profile,
  type QuickNote,
  type ReviewTask,
  type SystemStatus,
  type TodayPlan,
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

const TABS = [
  ["today", "今日学习"],
  ["courses", "课程"],
  ["reviews", "复习"],
  ["records", "记录"],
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

export default function App() {
  const [tab, setTab] = useState<Tab>("today");
  const [health, setHealth] = useState<Health | null>(null);
  const [system, setSystem] = useState<SystemStatus | null>(null);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [today, setToday] = useState<TodayPlan | null>(null);
  const [courses, setCourses] = useState<Course[]>([]);
  const [notes, setNotes] = useState<QuickNote[]>([]);
  const [reviews, setReviews] = useState<ReviewTask[]>([]);
  const [session, setSession] = useState<LearningSession | null>(null);
  const [sessionDraft, setSessionDraft] = useState("");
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
    const [nextProfile, nextToday, courseResult, noteResult, reviewResult, autostartEnabled] = await Promise.all([
      getProfile(),
      getToday(),
      getCourses(),
      getNotes(),
      getReviews(),
      getAutostart().catch(() => false),
    ]);
    setProfile(nextProfile);
    setTimezone(nextProfile.timezone);
    setToday(nextToday);
    setCourses(courseResult.items);
    setNotes(noteResult.items);
    setReviews(reviewResult.items);
    setAutostartState(autostartEnabled);
  }, []);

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
    await runAction(async () => {
      const nextSession = active
        ? await getSession(active.id)
        : (await startSession(task!.id)).session;
      setSession(nextSession);
      setSessionDraft(String(nextSession.resume.draft ?? nextSession.resume.reflection ?? ""));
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

  async function submitQuickNote() {
    if (!quickNote.trim()) return;
    await runAction(async () => {
      await createNote(quickNote, session?.id);
      setQuickNote("");
      setNotes((await getNotes()).items);
      setMessage("问题已记录到本机");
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
                {today?.active_session ? "继续上次学习" : today?.next_task ? "开始今日学习" : "前往课程"}
              </button>
            </article>
            <article className="side-card">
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
            </article>
          </section>
        ) : null}

        {tab === "session" && session ? (
          <section className="session-layout">
            <article className="focus-card">
              <p className="eyebrow">{session.task_kind}</p>
              <h2>{session.task_title}</h2>
              <p>{session.task_reason}</p>
              <div className="stage-row" aria-label="学习阶段">
                {(["teaching", "practice", "reflection"] as const).map((stage) => (
                  <button
                    className={session.current_stage === stage ? "active" : ""}
                    key={stage}
                    onClick={() => void changeStage(stage)}
                  >
                    {stage === "teaching" ? "学习" : stage === "practice" ? "练习" : "复盘"}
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
            </article>
          </section>
        ) : null}

        {tab === "courses" ? (
          <section className="card-list">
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
          <section className="card-list">
            {notes.length === 0 ? (
              <EmptyState title="还没有学习记录" body="在今日页或学习会话中记录第一个问题。" />
            ) : notes.map((note) => (
              <article className="note-card" key={note.id}>
                <p>{note.body}</p>
                <time>{new Date(note.created_at).toLocaleString()}</time>
              </article>
            ))}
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
