import { useCallback, useEffect, useState } from "react";
import { cancelJob, createProbeJob, getHealth, getJob, getSystemStatus, type Health, type Job, type SystemStatus } from "./api";
import "./styles.css";

function StatusDot({ state }: { state: string }) {
  return <span className={`status-dot status-${state}`} aria-hidden="true" />;
}

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [system, setSystem] = useState<SystemStatus | null>(null);
  const [job, setJob] = useState<Job | null>(null);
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
    if (!job || ["completed", "cancelled", "failed", "interrupted"].includes(job.status)) return;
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
          <div className="card-label">SAFE PROBE</div>
          <h2>运行一个无副作用的 Sidecar 任务</h2>
          <p>验证任务状态、进度、取消与恢复链路，不执行课程代码，也不启动 Docker。</p>
        </div>
        <div className="probe-actions">
          <button className="button secondary" onClick={() => void refresh()}>刷新状态</button>
          {job && !["completed", "cancelled", "failed", "interrupted"].includes(job.status) ? (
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
