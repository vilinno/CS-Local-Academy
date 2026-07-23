import { useCallback, useEffect, useState } from "react";
import {
  cancelJob,
  createProbeJob,
  deleteProviderSecret,
  getHealth,
  getJob,
  getSystemStatus,
  openWorkspaceEditor,
  pickCoursePackage,
  pickUserDocument,
  prepareProviderLease,
  storeProviderSecret,
  type Health,
  type Job,
  type OpaqueFileHandle,
  type SystemStatus,
} from "./api";
import "./styles.css";

const TERMINAL_JOB_STATUSES = [
  "completed",
  "cancelled",
  "cancelled_with_force",
  "failed",
  "interrupted",
  "cleanup_required",
];

function StatusDot({ state }: { state: string }) {
  return <span className={`status-dot status-${state}`} aria-hidden="true" />;
}

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [system, setSystem] = useState<SystemStatus | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [selectedHandle, setSelectedHandle] = useState<OpaqueFileHandle | null>(null);
  const [credentialProbe, setCredentialProbe] = useState("");
  const [message, setMessage] = useState("正在连接教学核心…");

  const refresh = useCallback(async () => {
    try {
      const nextHealth = await getHealth();
      setHealth(nextHealth);
      if (nextHealth.status === "ready") {
        setSystem(await getSystemStatus());
        setMessage("教学核心已就绪");
      } else {
        setMessage("教学核心正在启动");
      }
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "无法连接教学核心");
    }
  }, []);

  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => void refresh(), 5000);
    return () => window.clearInterval(timer);
  }, [refresh]);

  useEffect(() => {
    if (!job || TERMINAL_JOB_STATUSES.includes(job.status)) return;
    const timer = window.setInterval(async () => {
      try {
        setJob(await getJob(job.id));
      } catch {
        // 保留当前状态，下一次轮询继续尝试。
      }
    }, 250);
    return () => window.clearInterval(timer);
  }, [job]);

  async function startProbe() {
    try {
      const created = await createProbeJob();
      setJob(await getJob(created.job_id));
      setMessage("M0 技术验证任务已创建");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "任务创建失败");
    }
  }

  async function stopProbe() {
    if (!job) return;
    try {
      setJob(await cancelJob(job.id));
      setMessage("已请求取消技术验证任务");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "取消失败");
    }
  }

  async function pickFile(kind: "course" | "document") {
    try {
      const handle = kind === "course" ? await pickCoursePackage() : await pickUserDocument();
      setSelectedHandle(handle);
      setMessage("文件已登记为一次性句柄，界面未接收绝对路径");
    } catch (error) {
      if (error instanceof Error && error.message.includes("cancelled")) return;
      setMessage(error instanceof Error ? error.message : "文件选择失败");
    }
  }

  async function verifyCredentialLease() {
    const providerId = "m0.release-probe";
    if (!credentialProbe) {
      setMessage("请输入仅用于本次验证的临时测试值");
      return;
    }
    try {
      await storeProviderSecret(providerId, credentialProbe);
      const created = await createProbeJob();
      await prepareProviderLease(providerId, created.job_id);
      await deleteProviderSecret(providerId);
      setCredentialProbe("");
      setJob(await getJob(created.job_id));
      setMessage("Credential Manager 写入、读取、单任务租约和删除已完成");
    } catch (error) {
      await deleteProviderSecret(providerId).catch(() => undefined);
      setCredentialProbe("");
      setMessage(error instanceof Error ? error.message : "凭据租约验证失败");
    }
  }

  async function openM0Workspace() {
    try {
      await openWorkspaceEditor("m0-fixed");
      setMessage("已通过固定 allowlist 打开登记工作区");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "VS Code 打开失败");
    }
  }

  const coreState = health?.status ?? "unknown";
  const dockerState = system?.docker.status === "ready" ? "ready" : "blocked";

  return (
    <main className="app-shell">
      <header className="topbar">
        <div className="brand-mark" aria-label="CS Academy Local">
          <span className="brand-glyph">CS</span>
          <span>Academy Local</span>
        </div>
        <span className="stage-label">M0 技术验证</span>
      </header>

      <section className="hero-section">
        <div>
          <p className="eyebrow">LOCAL LEARNING CORE</p>
          <h1>先把学习环境<br />变成可靠的基础设施。</h1>
          <p className="hero-copy">这里是技术验证入口。完整的今日学习、课程和实验体验将在 M0 通过后逐步进入。</p>
        </div>
        <div className="hero-status">
          <StatusDot state={coreState} />
          <span>{message}</span>
        </div>
      </section>

      <section className="status-grid" aria-label="M0 状态">
        <article className="status-card">
          <div className="card-label">TEACHING CORE</div>
          <div className="card-value"><StatusDot state={coreState} />{health?.status ?? "unknown"}</div>
          <div className="card-meta">FastAPI Sidecar · {health?.api_version ?? "—"}</div>
        </article>
        <article className="status-card">
          <div className="card-label">SQLITE GATE</div>
          <div className="card-value"><StatusDot state={system?.sqlite.wal_supported ? "ready" : "blocked"} />{system?.sqlite.version ?? "—"}</div>
          <div className="card-meta">journal: {system?.sqlite.journal_mode ?? "—"}</div>
        </article>
        <article className="status-card">
          <div className="card-label">DOCKER RUNTIME</div>
          <div className="card-value"><StatusDot state={dockerState} />{system?.docker.status ?? "未检查"}</div>
          <div className="card-meta">M0 默认断网 · 非特权</div>
        </article>
      </section>

      <section className="probe-panel">
        <div>
          <div className="card-label">NATIVE FILE HANDLE</div>
          <h2>选择一个本地输入</h2>
          <p>文件选择在 Windows 原生对话框中完成；WebView 只拿到一次性句柄，不接收绝对路径。</p>
        </div>
        <div className="probe-actions">
          <button className="button secondary" onClick={() => void pickFile("course")}>选择课程包</button>
          <button className="button secondary" onClick={() => void pickFile("document")}>选择教材</button>
        </div>
        {selectedHandle && (
          <div className="job-row" role="status">
            <span>句柄已生成</span>
            <span>{selectedHandle.expires_in_seconds} 秒内一次性可用</span>
          </div>
        )}
      </section>

      <section className="probe-panel">
        <div>
          <div className="card-label">PRIVILEGED COMMAND PROBE</div>
          <h2>验证凭据与受控编辑器</h2>
          <p>临时测试值只进入 Windows Credential Manager，并通过单任务租约读取后立即删除；编辑器只能打开登记的 M0 工作区。</p>
        </div>
        <div className="probe-actions probe-actions-stacked">
          <input
            aria-label="临时凭据测试值"
            className="secret-input"
            type="password"
            autoComplete="off"
            value={credentialProbe}
            onChange={(event) => setCredentialProbe(event.target.value)}
            placeholder="临时测试值"
          />
          <button className="button secondary" onClick={() => void verifyCredentialLease()}>验证凭据租约</button>
          <button className="button secondary" onClick={() => void openM0Workspace()}>打开登记工作区</button>
        </div>
      </section>

      <section className="probe-panel">
        <div>
          <div className="card-label">SAFE PROBE</div>
          <h2>运行一个无副作用的 Sidecar 任务</h2>
          <p>验证任务状态、进度、取消与恢复链路，不执行课程代码，也不启动 Docker。</p>
        </div>
        <div className="probe-actions">
          <button className="button secondary" onClick={() => void refresh()}>刷新状态</button>
          {job && !TERMINAL_JOB_STATUSES.includes(job.status) ? (
            <button className="button danger" onClick={() => void stopProbe()}>取消任务</button>
          ) : (
            <button className="button primary" onClick={() => void startProbe()}>开始验证</button>
          )}
        </div>
        {job && <div className="job-row"><span>{job.status}</span><progress max="100" value={job.progress} /> <span>{job.progress}%</span></div>}
      </section>
    </main>
  );
}
