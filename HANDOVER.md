# CS Academy Local 项目交接

> 快照日期：2026-08-01
> 当前阶段：M7 课程包真实学习证据链审计已完成，等待项目所有者真实试学
> 当前结论：文档包已批准、M0 Gate 已通过；已形成可安装的本地学习闭环开发版，并完成 U0 `0.2.0` 真实学习纵向切片、Notebook、恢复诊断、本地报告、本机教材定位检索、Markdown 学习笔记、课程包真实学习证据链审计及 `0005 → 0006 → 0007 → 0008` 升级验证；项目所有者 U0 真实试学、正式 U0—U9、真实云 Provider、四周真实使用和 Candidate Gate 尚未完成
> 维护规则：每个有实质影响的开发或文档批次结束后更新本文件

> 阅读口径：第 1—15 节保留各批次当时的历史事实；当前状态和后续任务以第 16—25 节为准。

## 1. 一分钟了解项目

CS Academy Local 是面向单个用户的本地常驻计算机科学学习系统。它把公开大学课程整理为每日教学、练习、实验、评分、复习和中断恢复流程，并通过严格的苏格拉底式 AI 私教提供方向性帮助。

产品实行“一主一副”：一门完整推进的主线课程和一门低负担探索课程。系统可以约束课程切换、暂停探索内容、延迟提示或安排复测，以解决用户兴趣过广、课程难以坚持、遇到困难缺少指导和知识难以迁移的问题。

V1 的工程目标是形成可运行的 Windows 桌面闭环；产品有效性目标是用户最终完成一门主线课程并能独立完成核心实验和延迟复测。二者不能混为一谈。

## 2. 当前仓库状态

### 2.1 已有内容

当前仓库已包含 M0 技术验证、M1—M3 本地学习闭环、M4 Python 实验、M5 严格私教安全降级、M6 Notebook/恢复/报告/核心备份、M7 课程包信任门与 U0 `0.2.0` 真实学习纵向切片，以及 M8 Windows 工程发布链的可行纵向切片。项目所有者 U0 真实试学、正式 CS106A U0—U9、真实云 Provider、当前数据目录原子恢复切换、四周真实使用和 Candidate Gate 仍未完成。

```text
AGENTS.md                     仓库级长期约束
HANDOVER.md                   当前交接快照
README.md                     开发入口和 M0 检查说明
package.json                 Node workspace 与检查脚本
pyproject.toml               Python 依赖和测试配置
apps/desktop/                Tauri + React/Vite M0 桌面骨架
services/academy-core/      FastAPI Sidecar、迁移和安全模块
packages/                    contracts、课程包 Schema、Runner 说明
scripts/                     合约生成、课程 CLI、M0 Windows 检查脚本
tests/                       Python 单元、集成和 M0 环境测试
docs/
├── README.md                 正式开发前文档目录与状态
├── 00-设计治理与ADR规范.md
├── 01-CS_Academy_Local_PRD_V1.1.md
├── 02-评审意见修订追踪表.md
├── 03-开发前文档评审记录.md
├── adr/                      ADR-0001 至 ADR-0011
└── specs/                    TECH-001 至 UX-001，共 12 份规范
reviews/
└── 2026-07-16-现有设计文档评审.md
```

根目录 Git 已初始化并建立首个基线提交；没有覆盖或伪造历史。

### 2.2 文档状态（历史快照；当前见第 16 节）

- 文档包版本：`0.4.0-review`；
- 当前状态：`conditionally_approved`；
- 第一轮内部评审未通过，发现 6 个契约问题；
- 6 个问题已修复，第二轮一致性、范围、安全和可测试性评审通过；
- 尚未记录项目所有者的正式批准时间，因此不得把文档改写为 `approved`；
- 文档通过只允许进入 M0，不代表 V1 Candidate 或 V1 Validated。

权威评审记录见 `docs/03-开发前文档评审记录.md`。

## 3. 已完成的文档工作

### 3.1 治理与产品基线

- 建立文档层级、冲突处理、版本、ADR 和变更评审规则；
- 冻结单用户、本地优先、一主一副、主线暂停不释放名额等产品制度；
- 分离 V1 工程验收与完整课程产品验证；
- 明确 V1 不做多用户、社交、课程市场、自由聊天、自动抓课、macOS、云同步等功能。

### 3.2 架构与安全

- 选择 Tauri 2 + React/TypeScript + Python FastAPI Sidecar；
- 普通业务走受认证 loopback HTTP，高权限桌面能力走窄化 Tauri Command；
- 引入 UI/Core 双 Token、fetch-stream SSE、凭据租约和文件 handle；
- 明确富内容不可信、课程包信任生命周期和 Docker 默认隔离；
- 云端发送采用不可变快照、逐次预览、一次性批准；
- 活动课程固定课程包、锁文件、评分器和环境摘要。

### 3.3 可实现契约

- 完成课程包 Schema、数据库、API、AI 私教和实验运行器安全规范；
- 完成 CS106A 资源适配策略，采用 `link-only` / `user-supplied`，避免重新分发许可不明材料；
- 完成最小课程包制作手册、测试用例、需求追踪矩阵和桌面关键交互；
- 完成 M0—M8 开发顺序，但当前只允许领取 M0。

### 3.4 最近修复的评审问题

第一轮评审发现并已关闭：

1. 缺少前端路由和关键交互契约：新增 UX-001；
2. 可视化 capability 未冻结：固定 V1 最小 capability 集；
3. 试学放弃缺少终态和 API：增加 `trial_abandoned` 与 `abandon-trial`；
4. AI 等待凭据时状态不明确：增加 `awaiting_credential` 和超时；
5. 一次性云端批准与失败重试冲突：首次发送前消费，重试必须重新预览；
6. 部分 ADR 元数据不完整：补齐决策追踪信息。

本次新增根目录 `AGENTS.md` 和 `HANDOVER.md`，分别承载长期执行约束和当前交接事实；未改变产品需求、架构或已有规范。

## 4. 已冻结的关键决策

| 主题 | 当前决策 |
|---|---|
| 平台 | V1 只开发和验收 Windows；核心尽量保持 Linux 兼容；不支持 macOS |
| 课程 | 同时一门主线和一门探索课程；主线暂停不释放名额 |
| 桌面架构 | Tauri 2 + React/TypeScript/Vite |
| 教学核心 | Python 3.12 + FastAPI Sidecar |
| 本地通信 | loopback HTTP；UI/Core 双 Token；长任务使用 fetch-stream SSE |
| 数据库 | SQLite + SQLAlchemy 2.x + Alembic；单一协调写入者 |
| 实验 | 本地工作区 + VS Code +受限 Docker Worker；Python 和 Notebook 运行器 |
| 课程包 | YAML/文件约定 + JSON Schema 2020-12；显式信任与执行门 |
| AI | 只做知识唤醒、诊断提问和结构化分解；禁止完整答案或实现 |
| 隐私 | 本地优先；逐次发送预览；不可变快照；API Key 存 Credential Manager |
| 首门课程 | 完整适配 CS106A 类型课程；其他四类课程各一个示范单元 |

详细理由见 `docs/adr/` 与对应领域规范，不应仅凭本表修改实现。

## 5. 下一位智能体的阅读顺序

1. `AGENTS.md`：了解不可突破的边界；
2. 本文件：确认当前事实和下一步；
3. `docs/README.md`：获取文档清单和批准状态；
4. `docs/03-开发前文档评审记录.md`：了解已评审问题和结论；
5. `docs/specs/08-V1任务分解与开发顺序_V1.0.md`：了解开发门和 M0 范围；
6. `docs/specs/10-测试与验收用例_MVP.md`：了解 M0 Gate；
7. `docs/specs/11-需求设计追踪矩阵_MVP.md`：确认需求到测试的映射；
8. 当前任务涉及的领域规范和 ADR。

若要开始 M0，优先阅读：

- `docs/specs/01-技术预研与选型报告_V1.1.md`；
- `docs/specs/03-数据库设计与迁移方案_V1.1.md`；
- `docs/specs/04-本地API接口规范_V1.1.md`；
- ADR-0001、0002、0003、0010、0011。

## 6. 下一步：完成 M0 实机验证后再进入 M1

### 6.1 前置动作

1. 保持当前 `0.4.0-review` 文档包的 `conditionally_approved` 事实状态，不将本批实现描述为文档已正式批准；
2. Git 已初始化并建立首个基线提交；
3. Rust/Tauri、Node、Python 3.12、WebView2 和 VS Code 已检测可用；Docker CLI 可用但 daemon 当前未运行；
4. Docker daemon 启动后运行 `scripts/windows_m0.ps1`，补齐真实 Docker 与 Tauri 生命周期证据。

### 6.2 首个开发迭代（已实现，待实机收口）

本批次已按以下范围实现：

1. 创建 M0 最小骨架；
2. 实现 Tauri Sidecar 启动、ready、退出和 Core/UI 身份边界；
3. 实现 `/healthz`、最小业务 Job/SSE、凭据租约和文件 handle 桥接；
4. 建立 OpenAPI → TypeScript 可重复生成；
5. 增加 SQLite 版本门、首个 Alembic migration 和运行时恢复账本；
6. 实现富内容清洗、课程包信任门、Docker 参数策略和不可变 transfer preview；
7. 编写 Python 自动化、课程包 CLI 和 Windows M0 检查脚本。

仍未在该迭代实现完整首页、课程状态机、整套数据库、完整课程包或 AI 产品功能。

### 6.3 M0 必须验证的风险

- Sidecar 的启动、ready、退出、崩溃和残留进程清理；
- UI/Core Token 隔离以及令牌不落盘；
- Tauri 文件 handle、Credential lease 和受限 VS Code 打开命令；
- CSP 以及恶意 Markdown、Notebook、SVG 清洗；
- fetch-stream SSE 的重连、取消和事件幂等；
- SQLite 版本门、迁移、备份与恢复；
- 不可信课程包从导入到执行的门控；
- Docker 资源限制、断网、取消和残留清理；
- 云端发送预览与不可变快照的一致性。

M0 的退出条件不是“原型能启动”，而是 TECH-001 指定的 M0 Gate 有可重复证据且没有架构级阻塞。

## 7. 非阻塞待测项

以下问题应通过 M0 或真实使用数据决定，不应现在扩展为新系统：

- 冷启动目标和稳定空闲内存的最终阈值；
- 每日计划算法的具体权重；
- VS Code 活动时间的 idle 阈值；
- 首个云端模型 Provider 的适配细节；
- CS106A U3—U9 的最终课程制作工作量；
- 更丰富的视觉样式。

若某项在实现中变成阻塞，应记录证据、影响和最小候选方案，再决定修订规范或 ADR。

## 8. 已知风险与注意事项

- 已完成 Tauri release 应用启动/退出生命周期烟测和本地浏览器技术壳交互；Credential Manager 实际命令、WebView2 release 画面、Docker 和 Windows 文件系统安全场景仍待专项验证；
- SQLite WAL 是否启用必须由运行时版本门决定，不能仅检查主版本号；
- 课程内容与 Notebook 输出属于攻击面，不能因为“本地单用户”而跳过清洗；
- 隐藏材料即使加密，也不能进入学生工作区或 AI 上下文；
- AI 输出边界不能只依赖提示词，应配合结构化输出、泄漏检测和安全降级；
- 课程资料许可不明确时只保存链接、时间戳、用户笔记和用户自行取得的文件；
- 项目最容易失败的方式是同时建设平台、完整课程内容和大量未来能力，必须坚持 M0 和纵向切片顺序。

## 9. 交接更新模板

后续每次更新本文件时，至少记录：

```text
日期：
当前里程碑与状态：
本次修改：
已执行验证与结果：
尚未验证：
阻塞项：
非阻塞待办：
下一步最小任务：
涉及的 ADR/规范/迁移/API 变化：
```

必须使用事实状态：

- **已完成并验证**：有自动化结果或可重复实机证据；
- **已完成但未验证**：代码或文档存在，但没有足够证据；
- **待决定**：需要项目所有者或 ADR 决策；
- **明确不做**：当前版本范围排除。

禁止把“计划实现”“接口草稿”或“内部评审通过”写成已经发布、已经批准或已经达到 V1 Candidate。

## 10. 2026-07-18 M0 实现批次

### 已完成并验证

- 初始化 Git 并提交文档与仓库基线：`1ccd832 chore: establish project baseline`；
- 建立 Tauri 2、React、TypeScript、Vite 和 FastAPI Sidecar 最小骨架；
- 实现 UI/Core 双 Token、`/healthz`、业务 API/内部桥认证、ready 消息和 OpenAPI 安全契约；
- 实现 SQLite 实际版本门、首个 Alembic migration、M0 运行时任务账本和重启对账；
- 实现 Job 状态、fetch-stream SSE、事件序号、取消、重试和幂等键最小验证；
- 实现固定 `m0-fixed` 工作区登记、Core Token 编辑器意图校验和固定路径 VS Code 启动命令；
- 实现 Markdown/Notebook/SVG/Mermaid 清洗、课程包路径安全与信任生命周期、Docker 参数策略和不可变 transfer preview；
- 实现课程包 `validate/inspect/lock/pack` CLI 和最小探索课程 fixture；
- `python -m pytest -q`：24 个测试通过，包含 CORS 预检和固定工作区登记回归用例；
- `python scripts/generate_contracts.py`：生成 16 个 API 路径和 7 个 Schema；
- React/Vite `typecheck` 与 production build 通过；
- Tauri `cargo fmt -- --check`、`cargo check` 和 release executable 构建通过；
- Windows 生命周期烟测观察到 Tauri 子进程启动 Python Sidecar，退出后父子进程均已结束，且 SQLite 文件已创建；
- 本地浏览器技术壳已验证“首屏加载 → 刷新状态 → 创建安全探针任务 → 任务完成”，浏览器错误/警告日志为空；
- 严格 M0 脚本已修正为：仅 Docker daemon 缺失时返回专用退出码 2，非严格模式保留可诊断通过。

### 已完成但未验证

- Tauri 主窗口、WebView2、Credential Manager 实际命令调用尚未完成人工交互验证；
- release 应用的 ready 注入、WebView2 内前端按钮和 Credential Manager 实际命令尚未单独采集证据；开发服务器中的前端交互已完成浏览器验证；
- Docker 断网、非特权、资源限制、取消和残留清理尚未在真实 daemon 上执行；
- 备份恢复目前完成数据库门和代码路径验证，尚未完成断电/进程中断实机演练。

### 阻塞项

- Docker Desktop daemon 当前未运行：`docker info` 无法连接 `dockerDesktopLinuxEngine`；
- 因此 M0-11 和依赖 Docker 的 Candidate 条件不能标记为通过。

### 下一步最小任务

1. 启动 Docker Desktop daemon；
2. 运行 `scripts/windows_m0.ps1`；
3. 记录 Docker 与 Tauri 实机证据；
4. 只有 M0-01 至 M0-12 全部有可重复证据后，才评审是否进入 M1。

### 明确不做

本批次未实现完整首页、课程状态机、完整数据库、CS106A 完整课程、AI Provider、完整 Notebook 产品能力或 M1—M8 功能；文档状态仍为 `conditionally_approved`，本批次不代表 V1 Candidate 或 V1 Validated。

## 11. 2026-07-19 M0 代码人工复审批次

### 已完成并验证

- 建立中文代码知识图谱：95 个扫描文件、215 个节点、316 条边、7 个架构层和 8 步阅读导览；最终结构校验无错误；
- 新增 `reviews/2026-07-19-M0代码人工复审导航.md`，区分已实现能力、M0 harness、尚未实现范围、执行链和建议阅读顺序；
- 复跑 `python -m pytest -q`：24 个测试通过；
- 复跑前端 `typecheck` 与 production build：通过；
- 复跑 `cargo fmt -- --check` 与 `cargo check`：通过；
- 复查 Docker daemon：仍无法连接 `dockerDesktopLinuxEngine`。

### 已完成但未验证

- 本批次未重新执行 Tauri release/WebView2、Credential Manager、文件选择、VS Code 和完整进程树实机交互；
- 未执行真实 Docker 断网、非特权、资源限制、取消和残留清理；
- 知识图谱含工具自身配置/空 stderr 文件和二进制图标误分类等 4 个扫描污染节点，已记录为导航质量警告，不影响业务代码结论。

### 阻塞项

- Docker Desktop daemon 未运行，M0-11 仍不能通过；
- 复审发现 3 个 P1 契约缺口：不同请求复用同一幂等键未返回 409、SQLite 外键 PRAGMA 未覆盖新连接、陈旧 `package.lock` 仍可打包；在修复并补回归测试前，不得声明 M0 通过或进入 M1。

### 下一步最小任务

1. 修复并测试复审项 R-001—R-003；
2. 启动 Docker Desktop 并执行严格 M0 脚本；
3. 完成 release WebView2 与 Tauri 高权限命令实机验证；
4. 按 M0-01—M0-12 汇总代码、自动化和实机证据后，再评审是否进入 M1。

### 明确不做

本批次只做代码分析、验证和复审文档，没有修改产品代码、API、Schema、migration 或安全制度，也没有实现 M1—M8 功能。

## 12. 2026-07-23 M0 人工复审问题修复批次

### 已完成并验证

- 修复 R-001：Job 创建现在校验幂等键绑定的请求哈希；同键同内容返回原任务，同键不同内容返回 `409 IDEMPOTENCY_KEY_REUSED`；
- 修复 R-002：通过 SQLAlchemy `connect` 事件为每个 SQLite 连接设置 `foreign_keys=ON`、`busy_timeout=5000` 和 `synchronous=FULL`，并用两个并发连接完成回归验证；
- 修复 R-003：课程包严格校验与打包现在重新计算内容哈希、逐文件哈希/大小和 `lock_hash`；内容修改、文件新增、文件删除和锁哈希篡改均会被拒绝；
- `python -m pytest -q`：31 个测试通过；
- `python scripts/generate_contracts.py`：生成 16 个 API 路径和 7 个 Schema，生成结果无契约漂移；
- React/TypeScript `typecheck`、Vite production build、Tauri `cargo fmt -- --check` 和 `cargo check --locked` 均通过；
- Windows release 生命周期烟测通过：Tauri 启动 Python Sidecar，主进程退出后 Sidecar 无残留；
- `git diff --check` 通过；本批次没有新增依赖、migration、权限或产品范围。

### 已完成但未验证

- release WebView2 内前端交互、Credential Manager、文件选择和 VS Code 实际命令仍未完成独立人工交互验证；
- Docker harness 代码和静态参数已有测试覆盖，但真实 daemon 上的断网、非特权、资源限制、取消和残留清理仍未执行；
- 备份恢复仍未完成断电或进程中断实机演练。

### 阻塞项

- Docker Desktop daemon 仍未运行，`docker info` 无法连接 `dockerDesktopLinuxEngine`；
- 因 M0-11 仍缺少真实 Docker 证据，M0 不得标记为通过，也不得进入 M1；
- 当前文档状态仍为 `conditionally_approved`。

### 下一步最小任务

1. 启动 Docker Desktop daemon；
2. 执行 `scripts/windows_m0.ps1` 并记录 Docker 与 Windows 实机证据；
3. 完成 release WebView2 和 Tauri 高权限命令人工交互验证；
4. 按 M0-01—M0-12 汇总可重复证据，再由项目所有者决定是否通过 M0。

### 明确不做

本批次未修改产品制度、安全边界或 V1 范围，未实现完整课程 UI、完整业务数据库、AI Provider 或任何 M1—M8 功能。

## 13. 2026-07-23 M0 严格验证与证据收口批次

### 已完成并验证

- 人工复审项 R-001—R-003 已在提交 `c0afb9d fix: close M0 review contract gaps` 中关闭；
- 新增真实 Docker M0 harness，并接入 `scripts/m0_verify.py --strict` 与 `scripts/windows_m0.ps1`；
- Docker 29.4.2 实机验证通过，探针镜像固定为 `python@sha256:423ed6ab25b1921a477529254bfeeabf5855151dc2c3141699a1bfc852199fbf`；
- 实机确认容器 `network=none`、非 root、非特权、只读根文件系统、`cap-drop=ALL`、`no-new-privileges`、无 Docker socket，并应用 CPU、内存、PID 和 tmpfs 限制；
- 容器优雅停止后自动删除，按 `academy.job_id` 枚举并强制清理残留容器通过，验证结束后无 `academy-m0-*` 容器残留；
- 修复 Runner 的无效 `--mount ... ,rw` 参数，工作区现在以 Docker 支持的读写 bind mount 语法挂载；
- Tauri Core 文件句柄命令改为通过 Core Token 向 Sidecar 注册，不再维护与 Sidecar 脱节的本地句柄；句柄不返回路径、会过期且只能消费一次；
- Windows Rust 实机测试通过：Credential Manager 写入、读取、删除和删除后不可读；Tauri Core → Sidecar 文件句柄注册与重复消费拒绝；
- 凭据租约在目标 Job 结束后失效并清除内存中的 secret，终态 Job 不能新建租约；
- SSE `Last-Event-ID` 续传、Job 取消终态和重启后 `interrupted` 对账已有自动回归；
- SQLite 实际 WAL/rollback 门、每连接 PRAGMA、迁移失败前快照、失败恢复、完整性检查和失败不输出 ready 已自动验证；
- transfer preview 消费前重新校验 staging 的逐项大小和哈希，staging 内容变化或缺失均使批准失效；
- 课程包严格校验覆盖内容修改、文件增删和 `lock_hash` 篡改；Zip Unicode 冲突、成员大小和高压缩比限制已有回归；
- Tauri 配置的严格 CSP 与最小 `core:default` capability 已加入契约测试；
- `python -m pytest -q`：45 个测试通过；
- `python scripts/generate_contracts.py`：生成 17 个 API 路径和 7 个 Schema；
- `scripts/windows_m0.ps1` 完整通过：严格 Python/Docker 验证、前端 typecheck/build、`cargo fmt`、`cargo check --locked`、`cargo test --locked`、release Tauri/Sidecar 生命周期烟测全部成功。

### 已完成但未验证

- `pick_course_package` 与 `pick_user_document` 已验证句柄边界，但当前仍是 M0 受控句柄探针，尚未接入真实 Windows 文件选择对话框；
- 固定登记工作区和 VS Code allowlist 已有代码与接口测试，尚未在本批次实际拉起 VS Code；
- release WebView2 的 ready 注入和前端按钮未在本批次执行人工点击；此前只完成开发服务器浏览器交互与 release 生命周期烟测；
- Job API 的取消/重启对账和 Docker 容器取消/清理分别通过，但独立 Worker → 容器 → Job 状态的完整联动尚未形成一个端到端探针；
- M0 仅验证迁移前 SQLite 安全快照；包含不可重建学习文件和 manifest 的完整备份恢复仍属于后续数据库实现，不得把本批次描述为完整备份功能。

### 待决定与阻塞项

- 当前正式文档仍为 `conditionally_approved`，`approved_at` 仍待项目所有者确认；
- 在真实 Windows 文件选择、release WebView2/Tauri Command 人工交互、VS Code 实际启动和 Worker/容器/Job 联动证据补齐前，不声明 M0-01—M0-12 全部通过，也不进入 M1；
- Docker Desktop 本次由验证操作者启动；产品代码仍遵守 RUNNER-001，不自动安装、启动或修改 Docker。

### 下一步最小任务

1. 由项目所有者确认文档包是否正式批准；
2. 接入并人工验证 Windows 文件选择对话框，确认 WebView 始终只得到一次性句柄；
3. 在 release WebView2 中执行文件句柄、Credential Manager、受控 VS Code 和任务取消交互；
4. 建立一个独立 Worker 启动受限容器、取消、强制终止、状态回写和重启对账的端到端 M0 探针；
5. 按 M0-01—M0-12 更新最终证据矩阵，再决定是否通过 M0。

### 明确不做

本批次仍未建设完整首页、完整课程导入产品流、完整业务数据库、课程内容、评分系统、AI Provider 或 M1—M8 功能。

## 14. 2026-07-23 M0 运行时补齐与最新实机证据

### 已完成并验证

- 接入 `tauri-plugin-dialog` 的 Windows 原生文件选择器。课程包使用 ZIP 过滤器，教材使用受限的文档过滤器；Tauri Command 在本地校验绝对路径和文件存在性后，只通过 Core Token 向 Sidecar 登记；WebView 只收到 opaque handle、类别、显示名和过期时间，不收到绝对路径。
- 最新 release 实机启动后显示教学核心 `ready`、SQLite `3.45.3` 和 `journal: delete`；通过界面打开“选择课程包”，在 Windows 原生对话框中选择 `minimal.zip`，返回应用后显示“句柄已生成 / 300 秒内一次性可用”，页面文本未出现绝对路径。
- `get_runtime_config` 返回实际 Sidecar 端口和 camelCase UI Token；`http://tauri.localhost` 已加入固定 CORS 白名单；Sidecar、Tauri 文件句柄和固定工作区统一使用 `%LOCALAPPDATA%\CS Academy Local\data` 默认数据根，避免 release 当前目录变化造成路径分叉。
- 新增 Worker→Docker→Job M0 探针：容器使用确定性 `academy.job_id` 标签，支持启动、优雅取消、强制清理和重启对账；真实 Docker harness 输出 `job_to_container_label=passed`、`graceful_cancel=cancelled`、`restart_reconciliation=passed`，结束后按标签检查无残留容器。
- `python -m pytest -q`：47 个测试通过；`python scripts/generate_contracts.py`：生成 17 个 API 路径和 7 个 Schema；前端 typecheck/build、Tauri `cargo fmt`、`cargo check --locked`、`cargo test --locked`（2 个 Rust 测试）和最新 release 构建均通过。
- `scripts/windows_m0.ps1` 严格执行成功，包含 Python、真实 Docker 安全 harness、Worker harness、前端构建、Rust 检查和 release 生命周期烟测；脚本退出码为 0。脚本生命周期检查曾输出瞬时 Python 进程提示，随后独立 Windows 进程检查未发现残留 `python.exe`；`academy.job_id` 标签检查为空。

### 已完成但未验证

- 课程包原生选择已完成最新 release 人工验证；教材选择按钮、Credential Manager 的 release UI 调用和受控 VS Code 实际启动仍未分别完成人工验证。Credential Manager 的 Rust 往返测试已通过。
- Worker、容器和 Job 的联动已有真实 harness 与单元覆盖，但还不是完整课程实验产品流；完整备份恢复、包含学习文件和 manifest 的恢复演练尚未实现。

### 待决定与阻塞项

- 正式文档状态仍为 `conditionally_approved`，`approved_at` 仍待项目所有者确认；本批次不改变批准状态。
- M0 自动化和已覆盖的实机风险已收口，但 M0-01—M0-12 的完整证据矩阵仍缺少上述人工交互及后续数据恢复证据，因此不声明 M0 全部通过，也不进入 M1。
- Docker Desktop 由验证操作者启动；产品代码不自动安装、启动或修改 Docker，继续遵守 RUNNER-001。

### 新依赖说明

- `tauri-plugin-dialog` 的用途仅是提供 Windows 原生文件选择对话框。替代方案是直接编写 Win32 picker，但会增加 Windows 专用代码和维护面；当前依赖保持 Tauri 官方插件边界。它不向 WebView 授予文件系统 capability，选择结果仍经过窄化 Command 和 Core/Sidecar 句柄边界，绝对路径不返回页面。移除成本为删除 Cargo 依赖、插件初始化和两个 picker Command 调用，并恢复等价的原生选择实现。

### 下一步最小任务

1. 完成教材选择、Credential Manager、受控 VS Code 和任务取消的 release 人工交互记录；
2. 补齐 M0-01—M0-12 证据矩阵及备份恢复范围说明；
3. 由项目所有者确认正式批准，并单独决定是否通过 M0；
4. 在 M0 通过前继续不建设 M1—M8。

### 明确不做

本批次未建设完整首页、课程内容、评分系统、AI Provider、完整备份产品或任何 M1—M8 功能，未修改产品制度、安全边界和 V1 范围。

## 15. 2026-07-24 M0 代码人工复审续审

### 已完成并验证

- 复审基线为 `2eef69e feat: complete M0 native handles and worker probe`；上次 R-001（幂等键冲突）、R-002（应用 SQLAlchemy 连接的 SQLite PRAGMA）和 R-003（陈旧 `package.lock`）已由当前实现和回归测试关闭。
- `python -m pytest -q` 通过，47 个测试通过；契约生成通过并生成 17 个 API 路径、7 个 Schema；前端 typecheck/build、`cargo fmt -- --check`、`cargo check --locked` 和 `cargo test --locked`（2 个 Rust 测试）通过。
- Docker daemon 当前可用（29.4.2）；`python scripts/m0_verify.py --strict` 通过，真实 Docker 安全 harness 和 Worker harness 均通过；探针镜像为 `python@sha256:423ed6ab25b1921a477529254bfeeabf5855151dc2c3141699a1bfc852199fbf`。
- `scripts/windows_m0.ps1` 本批次严格执行通过，包含 Python/Docker、前端、Rust 和 release 生命周期烟测；该烟测证明简单 Python Sidecar 退出后无残留进程，不等于进程树/Worker/容器退出协议已经完整。
- 新增续审报告：`reviews/2026-07-24-M0代码人工复审续审.md`。

### 本次复审确认的未闭合问题与新增发现

- R-006：`sidecar.rs::stop` 仍直接 `Child::kill()`，没有协作退出、等待和进程树回收；M0 生命周期和 Worker 清理证据仍不完整。
- R-007：`main.py` 未在 lifespan dispose Runtime engine，且模块级 `app = create_app()` 与 `run()` 再次 `create_app()` 造成 Sidecar 重复初始化。Windows 临时目录诊断在退出删除 `academy.db` 时复现 `WinError 32`。
- R-008：过期凭据租约只有在后续消费请求到达时才清零 secret；未消费到期的密钥仍留在 Sidecar 内存。
- R-009：transfer staging 在成功消费、过期或失效后未清理；持久化 public preview 与内存 staging manager 在重启后分叉，异常状态也未同步回 runtime ledger。
- R-010：`RunnerLimits.timeout_seconds` 和 `output_bytes` 未进入 Docker/Worker 执行控制；当前 harness 未证明超时和输出截断。
- R-011：文件类型约束只在 dialog filter 层表达，Core bridge 可用 `user_document` 注册 `.exe`；教材过滤器还包含规范未列出的 HTML。
- R-012：Alembic migration 的独立 `engine_from_config` 未复用应用 SQLite connect listener。
- R-013：VS Code allowlist 漏掉常见 `%LOCALAPPDATA%\\Programs\\Microsoft VS Code\\Code.exe` 路径。
- R-014：React 轮询和按钮终态列表漏掉 `cancelled_with_force`。

### 当前阻断与未验证项

- R-006—R-010 属于 P1 或架构级生命周期/安全问题，修复并回归前不得声明 M0 全部通过，也不得进入 M1。
- 教材选择、Credential Manager release UI、受控 VS Code 实际启动、强制取消界面和完整备份恢复仍缺独立 Windows 实机证据。
- Worker→Docker→Job 已有真实 harness 和单元测试，但尚未接入正式课程实验 API；当前 `/api/v1/jobs` 仍是 DemoJobService 探针，不能把 harness 描述为正式课程实验 Worker。
- 文档状态继续保持 `conditionally_approved`；本批次不改变产品制度、安全边界、V1 范围或 M1—M8 计划。

### 下一步最小任务

1. 先处理 R-007 的单一 Runtime/engine 释放和 Windows 重启锁回归；
2. 处理 R-008—R-010 的 secret、staging、超时/输出和清理状态机；
3. 处理 R-006 及 Worker/容器进程树退出协议；
4. 补 R-011—R-014 回归测试和 release 人工记录；
5. 按 M0-01—M0-12 更新证据矩阵，由项目所有者单独决定是否通过 M0。

## 16. 2026-07-24 文档批准与 M0 Gate

### 已完成并验证

- 项目所有者通过“先将 M0 通过，然后完成后续任务”的实施指示批准 0.4.0 文档包；正式文档状态已更新为 `approved`，`approved_at` 为 2026-07-24。
- R-006—R-014 已关闭：Sidecar 使用 Core 认证的协作退出并保留进程树强制回收兜底；Runtime 单次初始化且在 lifespan 退出时释放 engine；凭据 secret 主动清除；transfer staging 可恢复并在终态清理；Runner 实际执行超时与输出限制；文件类型、Alembic PRAGMA、VS Code 每用户路径和前端终态均已修复。
- `python -m pytest -q`：54 个测试通过；契约生成得到 18 条 API 路径和 7 个 Schema。
- `scripts/windows_m0.ps1` 完整通过：真实 Docker 安全与 Job harness、前端 typecheck/build、Rust 检查与 3 个原生能力测试、release 生命周期 smoke 均成功。
- Docker Job harness 已实际得到 `RUNNER_TIMEOUT` 与 `RUNNER_OUTPUT_LIMIT`，结束后无 `academy.job_id` 容器残留。
- release 实机已验证教材原生过滤器、一次性文件 handle、Credential Manager 单任务租约、固定工作区 VS Code 启动，以及任务 `running → cancelling → cancelled`。
- 应用退出后使用 Windows 进程明细复查，`cs-academy-local.exe`、`python.exe` 和 `pythonw.exe` 均无残留。
- M0-01—M0-12 的证据矩阵已记录于 `reviews/2026-07-24-M0最终验收记录.md`。

### 当前状态

- M0 Gate：**通过**；
- 允许进入 M1；
- M0 通过只代表技术风险门关闭，不代表 M1—M8、`V1 Candidate` 或 `V1 Validated` 已完成。

### 待完成

- M1—M8 产品能力仍需按 PLAN-001 逐阶段实现和验收；
- Candidate Gate 仍需安装/升级/卸载证据、四周真实使用证据及完整 E2E/P0 验证；
- M6 的完整学习证据、关联文件与 manifest 备份恢复不同于 M0 的迁移前 SQLite 快照，仍需单独实现。

### 下一步

进入 M1，先实现托盘/单实例/开机启动/通知、React shell、settings/profile 和日志，再按纵向学习闭环逐步推进。

## 17. 2026-07-24 M1—M3 可行纵向切片

### 已完成并验证

- 新增 `0002_learning_loop` migration，建立课程索引、Enrollment、今日任务、学习会话、quick note、review task 和最小 mastery evidence；保持既有本地开发数据库迁移血缘。
- 新增教学核心业务服务，接口与 API-001 对齐：`/course-packages`、`/enrollment-trials`、Enrollment activate/pause/resume、`/today/brief`、`/study-sessions`、`/quick-notes`、`/reviews/today` 和 `/settings`。
- 主线使用数据库部分唯一索引占位；Trial、Active、Paused 均占主线名额，暂停后第二主线 Trial 返回冲突；状态写入使用 expected version。
- 学习会话支持开始、保存阶段和草稿、重启恢复、幂等完成、追加自我复盘证据、生成与完成复测。
- React shell 已替换 M0 首页，提供今日、课程、复习、记录、设置和诊断六个入口；诊断页保留 M0 原生能力与安全探针。
- Tauri 新增托盘菜单、单实例、开机启动和固定通知 intent；开机启动通过窄化的布尔 Tauri Command 管理。
- Windows release 实机完成：Trial → Activate → 今日任务 → 保存草稿 → 退出重启 → 恢复同一草稿 → 完成 → 生成复测 → 提交复测。第二次启动同一 exe 仍只有一个窗口。
- 自动化结果：56 个 Python 测试、37 条 OpenAPI 路径、15 个 Schema、前端 typecheck/build、Rust check 和 3 个测试均通过；`scripts/windows_m0.ps1` 回归通过。
- 详细证据：`reviews/2026-07-24-可行版本验收记录.md`。

### 新依赖说明

- `tauri-plugin-single-instance`：保证 Windows 单实例并聚焦现有窗口；替代方案是自写命名互斥体和进程间唤醒，维护与错误恢复成本更高；移除成本为删除插件注册。
- `tauri-plugin-autostart`：管理 Windows 登录启动项；只暴露布尔开关，不向 WebView 暴露任意注册表能力；移除成本为删除插件、两个窄化 Command 和设置项。
- `tauri-plugin-notification`：只发送已登记的 `today-brief`/`resume-session` intent，页面不能提供任意标题或正文；移除成本为删除插件和通知按钮。
- Tauri `tray-icon` feature：实现固定托盘菜单；不增加 Shell 或文件系统权限。

### 已完成但未通过完整里程碑

- 当前是 M1—M3 的真实纵向切片，不是三个里程碑的全部范围；
- M0 的 Runner、transfer preview 和容器安全仍是技术探针，尚未接入正式实验和 AI 产品流；
- 本地试学只含自有元数据和任务文案，不重新分发大学课程材料。

### 待完成

- M1 剩余：通知点击精确路由、结构化日志与诊断包、安装态开机启动验收；
- M2—M3 剩余：真实课程包产品流、探索课程、延期/恢复诊断、教材索引和完整学习笔记；
- M4—M8 全部正式退出条件；
- Candidate Gate 的四周真实使用、12 次会话、实验、复测、恢复和安装升级证据。

### 当前发布口径

可以称为“可行的本地学习闭环开发版”；不得称为 `V1 Candidate` 或 `V1 Validated`。

## 18. 2026-07-24 M4 Python 实验纵向切片

### 已完成并验证

- 新增 `0003_labs_jobs_idempotency` migration，建立 lab definition、核心托管 workspace、不可变 snapshot、test run 和脱敏 case 结果；
- 新增内置 U2 网格练习，只包含项目自有文案与代码；普通 API 不返回绝对路径、评分器正文、隐藏输入或期望输出；
- snapshot 只接受 allowlist 中的 `solution.py`，执行链接、Windows reparse point、越界、单文件和总大小检查，并用逐项 SHA-256 与 manifest hash 固定；
- 新增正式 `PythonProjectRunner` 产品流，沿用持久化 Job、SSE、取消和重启对账；Docker 使用本机 RepoDigest、断网、非特权、非 root、无 socket 和资源限制；
- 正式测试必须提交独立复盘；通过后追加 `lab_test` mastery evidence；异常结果包 fail closed；
- React 新增实验工作台，支持创建/恢复工作区、VS Code 编辑、快照、公开运行、正式测试、取消、分数与匿名 case 展示；
- Tauri 动态工作区打开只接受 opaque ID，通过 Core Token 取得路径后再次校验 `workspaces/{workspace_id}` 根边界；
- `python -m pytest -q`：60 个测试通过；
- `python scripts/generate_contracts.py`：生成 45 条 API 路径和 16 个 Schema；
- 前端 typecheck/build、Rust fmt/check 和 3 个 Rust 测试全部通过；
- Docker Desktop 29.4.2 上运行 `python scripts/docker_lab_m4_harness.py` 通过：starter 0/3、参考实现 3/3、快照后源文件变化不影响评分、隐藏 case 脱敏、任务取消为 `cancelled`。

详细证据：`reviews/2026-07-24-M4实验纵向切片验收记录.md`。

### 已完成但未通过完整里程碑

- 当前是 M4 的真实可行纵向切片，不是完整 M4 退出条件；
- 仍使用内置项目自有练习，不是正式 CS106A U2 课程包；
- protected bundle lease、完整 rubric、常见错误矩阵和 release 新界面人工点击验收仍未完成；
- NotebookRunner 属于 M6，尚未实现。

### 待完成

- 补齐 M1 的结构化日志/诊断包和安装态通知路由；
- 补齐 M2—M3 的真实课程包产品流、探索课程、恢复诊断、教材索引与完整学习笔记；
- 继续 M5 的 AI Provider、不可变发送预览和泄漏检查；
- 继续 M6 的 Notebook、备份恢复、报告与无悬空证据验证；
- M7—M8 的课程扩展、安装升级、真实使用与 Candidate Gate。

### 当前发布口径

可以称为“包含受限 Python 实验的本地学习闭环开发版”；不得称为完整 M4、`V1 Candidate` 或 `V1 Validated`。

## 19. 2026-07-24 M5—M6 可行纵向切片

### 已完成并验证

- M5 新增失败测试后的四项独立分析、不可变 tutor preview、逐项哈希清单、显式批准、一次性消费和源文件变化失效；
- 上下文只含公开 case、用户明确分析和所选 snapshot 代码，明确排除隐藏测试、教师材料、绝对路径、其他学习历史与凭据；
- 新增 `local-safe-fallback/policy-diagnostic-v1`，不联网、不读取凭据，只返回结构化知识唤醒和诊断问题；
- 新增本地泄漏检查，拒绝代码块、diff、可执行命令、逐行修改、完整代码和可枚举完整步骤；异常输出不直接展示；
- 新增 `0004_tutor_privacy`，只持久化公开响应与审计摘要；
- M6 新增核心备份、备份清单、数据 inventory 和隔离恢复验证；
- 核心备份包含 SQLite 一致性快照、不可变评分 snapshot、运行审计和有效 transfer staging；workspace/course package 明确标记 `external_not_backed_up`；
- 隔离验证覆盖 manifest 精确文件集、逐文件 SHA-256、SQLite integrity、foreign keys 和 snapshot 文件引用；
- 自动恢复演练已在新的隔离数据目录启动应用，quick note 与不可变 snapshot 均存在且无外键问题；篡改 snapshot 后验证被拒。
- 最终自动化：72 个 Python 测试通过；OpenAPI 生成 53 条路径和 19 个 Schema；前端 typecheck/build、Rust fmt/check/test（3 个测试）通过；
- `python scripts/m0_verify.py --strict` 回归通过，Docker Desktop 29.4.2 的安全与 Job harness 均通过；
- `python scripts/docker_lab_m4_harness.py` 再次通过；期间发现并修复 Windows 取消后 finalizer 晚于 lifespan 退出导致数据库文件短暂占用的竞态，shutdown 现在等待已登记 finalizer；
- `npm run tauri:build` 通过，release 位于 `apps/desktop/src-tauri/target/release/cs-academy-local.exe`；
- Windows release 人工烟测已查看今日、实验与设置页，创建托管工作区、核心备份和隔离验证均成功；关闭窗口后桌面进程与 Python Sidecar 无残留。

详细证据：`reviews/2026-07-24-M5-M6可行切片验收记录.md`。

### 已完成但未通过完整里程碑

- M5 当前只实现规范要求的网络/Provider 不可用安全降级，不是真实云 Provider 调用；
- Credential Manager 单 Job 租约已在 M0 通过，但尚未接入真实 Provider 的 `awaiting_credential → queued → send attempt`；
- M6 当前没有 NotebookRunner、完整恢复案例诊断/重排和报告；
- 恢复演练不覆盖运行中的当前数据目录；正式导入与原子切换必须在独立重启流程实现。

### 待完成与不可压缩验证

- M7：正式 CS106A U0—U9 课程包、四类示范单元和 capability 扩展；
- M8：安装/升级/卸载、性能、安全和真实使用 Gate；
- Candidate 要求的四周、12 次会话、3 个实验、1 个大型实验、3 次复测和 1 次恢复属于时间性证据，不能由一次自动化运行替代；
- 完整课程验证仍属于后续 `V1 Validated`。

### 当前发布口径

可以称为“含受限 Python 实验、严格本地私教安全降级和核心备份验证的本地学习闭环开发版”；不得称为完整 M5/M6、`V1 Candidate` 或 `V1 Validated`。

## 20. 2026-07-24 M7 CS106A 真实课程包起始样例

### 已完成并验证

- 新增 `courses/cs106a-local-sample`：`local.cs106a.u0-sample` v0.1.0，包含 U0 一个课时、三个学习目标、提取/导读/练习/复盘阶段、一个环境微实验、公开测试、量规、受限 Docker 环境和严格私教政策；
- Stanford CS106A 2025 秋季归档与 syllabus 只按 `link_only` 保存 URL、标题和访问日期；课程包不含 Stanford 网页正文、讲义、作业、starter、答案或学生代码；
- 新增中文协作指南 `docs/guides/CS106A课程包协作整理指南.md`，明确项目所有者、智能体和共同决策的职责，并提供 U0—U9 工作台与 U0 首轮输入表；
- 修复批准规范与机器 Schema 的既有漂移：顶层 `workload` 现在可以按 SCHEMA-001 校验；
- 课程 CLI 与教学核心共用跨文件语义验证：所有 YAML 必须可读，课程实体 ID 必须合法且同类型唯一，Canonical CourseRef 必须类型正确并能解析，路径字段必须符合 Windows 安全规则，来源清单和许可字段执行最小校验；
- `package.lock` 的 `grader_version` 改为绑定内容哈希，环境 digest 从课程文件中确定性提取；最小 exploration fixture 已补齐它引用的 environment 和 tutor-policy 实体；
- 桌面课程页新增“选择并导入”，Tauri 和教学核心接受 `.academy-course`/`.zip`；导入只消费一次性文件句柄，执行 ZIP 预检、Schema、语义、content hash 与 lock hash 校验，原子保存归档并在 `course_packages` 登记为 `Validated`，不会自动进入 `Trusted` 或 `Executable`；
- 样例严格校验结果：21 个内容文件、0 个 warning；content hash 为 `d0ecb9a97ddea5dd34071af559aef1773f97a06d57a38c055c96dcc796f8fe33`，lock hash 为 `b834fdfc462f5694e195b2033a352bb32c5fd02734e7d7df2cbe224d1e6fbaca`；
- 已产出本地归档 `dist/cs106a-u0-sample-0.1.0.academy-course`；`dist/` 按仓库规则忽略，不作为源文件提交；
- `python -m pytest -q`：77 个测试通过，包含 starter 失败、临时参考实现通过、缺失 CourseRef 拒绝、一次性句柄导入和 Validated 状态验证；
- `python scripts/generate_contracts.py`：生成 54 条 API 路径和 20 个 Schema；
- 前端 typecheck 与 production build 通过；Rust `cargo fmt -- --check`、`cargo check --locked`、`cargo test --locked` 通过，3 个原生能力测试通过；
- `git diff --check` 通过。本批没有新增第三方依赖、migration、任意 Shell 能力或课程专用核心硬编码。

### 已完成但未验证

- 桌面课程页导入代码、`.academy-course` 文件过滤器和后端集成测试已通过，但尚未在最新 release WebView2 中人工点击完成一次文件选择与导入；
- 当前导入只形成课程包只读归档和 `Validated` 记录，尚未建立正式课程内容索引、trust decision、execution authorization、Trial 学习任务或课程包实验执行；
- 详细 YAML 已有 ID/CourseRef/路径/来源语义验证，但完整 SCHEMA-001 所列 assessment、lab、rubric、条件 DSL、glob 和 capability 的独立 JSON Schema 文件仍待后续课程扩展逐步补齐；
- U0 样例尚未经过项目所有者真实试学，不能称为正式 U0 完成。

### 待决定

- 项目所有者需回答协作指南第 8 节的五个 U0 问题：当前 Python 3.12 状态、每周频率与单次时长、编辑器习惯、常见中断原因、是否加入 15—20 分钟 Python 基础小程序；
- 项目所有者需在样例试学后决定 U0 是否升级为正式包，以及 U1 是否保留 Bit/Karel 作为 link-only 同行材料；
- U0—U5 真实试学通过后才决定 U6—U9 的最终工作量，不能现在一次性冻结。

### 下一步最小任务

1. 由项目所有者阅读样例与协作指南并回答 U0 五个问题；
2. 根据答案把样例修订为正式 U0 v0.1 候选，不直接复制扩展 U1—U9；
3. 在 release 应用人工验证 `.academy-course` 选择、一次性句柄、Validated 列表和重复消费拒绝；
4. 补课程包 trust decision、execution authorization 与只读内容索引，完成正式 U0 Trial；
5. 完成 U0 真实试学记录后再领取 U1。

### 明确不做

本批次未批量生成 U1—U9，未复制或重新分发 Stanford 课程材料，未把 Validated 自动提升为 Trusted/Executable，未实现真实云 Provider、Notebook、四类示范单元、安装升级或 M8 四周真实使用 Gate；不得称为完整 M7、`V1 Candidate` 或 `V1 Validated`。

## 21. 2026-07-27 M7 信任门与 M8 Windows 工程发布链

### 已完成并验证

- 在既有真实 U0 样例上补齐持久化 `Validated → Trusted → Executable → Active` 纵向切片；导入仍严格停在 `Validated`，不会自动信任或执行；
- 新增四项显式信任确认，记录确认者、原因、content hash、lock hash 和时间；缺一项即拒绝；
- 新增独立执行策略审计：重新读取核心保存的只读归档，检查 lock、digest、构建/运行断网、非 root、只读根、远程输入固定、命令 allowlist 和预注册 capability；
- 执行审计通过后才建立课程索引和学习任务；只有 `Executable|Active` 包可创建 Trial；
- 新增 `0005_course_package_lifecycle`，Trial 固定 package version、content hash、lock hash、grader version 与 environment digest；Activate 后课程包进入 `Active`；
- 桌面课程页增加“核对并信任”和“执行策略审计”两个独立动作，信任前使用明确确认文案；
- 新增只读 `/recovery/status`：活动会话中断优先恢复同一上下文，暂停主线先记录原因，到期复测优先于新内容，并明确不创建机械任务债务；今日页已显示恢复诊断摘要；
- 新增 PyInstaller build extra 和 onedir Sidecar 构建链；Tauri release 优先启动安装目录内的 `academy-core.exe`，源码开发仍回退到系统 Python；
- Tauri bundle 已启用 current-user NSIS，目录式 Sidecar 作为资源随安装包发布；
- 新增 `scripts/windows_candidate.ps1`、`scripts/windows_installer_smoke.ps1`、`scripts/measure_sidecar.ps1` 和中文发布指南；
- 全量 Python 测试：79 个通过；OpenAPI：60 条路径、22 个 Schema；前端 typecheck/build 通过；Rust fmt/check/test 通过，3 个测试通过；
- 目录式 Sidecar 可独立 ready、响应 API 并优雅退出；两次热缓存采集为 ready 1.983—2.207 秒、工作集 96.2 MB、SQLite 3.45.3、journal delete。首次受 Windows 扫描影响的冷观测为 16.672 秒，保持单独记录，尚未冻结阈值；
- 已生成 `CS Academy Local_0.1.0_x64-setup.exe`；唯一临时目录的静默安装、同版本升级、安装后桌面启动、打包 Sidecar 子进程、桌面退出后无 Sidecar 残留和静默卸载全部通过；
- 发布脚本未触碰正式用户数据，也未执行关机命令。

### 已完成但仍有范围限制

- 当前执行授权是可重复的静态安全策略审计；U0 Dockerfile 无远程输入和构建命令。任意 Dockerfile 的受限试构建、课程包自定义 Runner 与 protected bundle lease 尚未完成；
- 课程包索引已能进入 Trial 并推进样例 lesson/lab 任务，但 U0 仍是单单元样例，未完成正式 U0—U9；
- PyInstaller 当前在本机构建环境中产物约 120 MB；后续应使用隔离构建环境削减被 SQLAlchemy/PyInstaller hook 带入的非项目模块，并做 SBOM/签名检查；
- Sidecar 热缓存启动和工作集已采集，桌面完整内存分项、托盘到今日页 P95 和普通 API P95 尚未形成稳定样本；
- 本次安装验证为同版本覆盖升级；跨 migration 的旧版本到新版本升级演练仍需在后续版本产物间执行。

### 明确待办与发布口径

- M6：NotebookRunner、恢复原因诊断/重排、报告和当前数据目录原子恢复切换；
- M7：正式 CS106A U0—U9、四类示范单元、通用 capability 扩展和真实试学；
- M8：安全专项、跨版本升级、完整性能样本、四周真实使用、12 次会话、3 个实验、1 个大型实验、3 次复测和 1 次恢复；
- 当前可以称为“具备真实课程包信任门和可安装 Windows 工程链的本地学习闭环开发版”；
- 不得称为完整 M6/M7/M8、`V1 Candidate` 或 `V1 Validated`。

## 22. 2026-07-27 M6 Notebook、恢复、报告与跨版本升级

### 已完成并验证

- 新增 `0006_notebook_recovery_reports`：Notebook runner type、实际 Runner image digest、清洗后的公开输出、恢复案例和本地学习报告进入正式迁移血缘；
- 新增平台自有 NotebookRunner，使用固定 Python base digest、完整版本锁、`nbformat`/`nbclient`/`ipykernel` 和全新 kernel；旧输出在 snapshot 前清除；
- Notebook 继续复用统一 Docker Worker，保持断网、非 root、只读根、无特权、资源/输出/总超时限制、取消和启动对账；
- Notebook 公开结果只保留纯文本，HTML、JavaScript、SVG、widget 和异常堆栈不进入普通 API；
- 正式 Notebook 测试追加独立 `notebook_execution` mastery evidence 和实际镜像摘要，不会错误完成 PythonProject 任务；
- 恢复案例支持绑定原会话、记录原因、确定性诊断和应用预注册动作；全过程不机械增加待办；
- 本地报告固定聚合证据 snapshot hash，支持幂等生成与 Markdown；不包含作答、笔记、代码、路径或隐藏测试正文；
- 桌面增加 Notebook 实验选择、恢复诊断和本地报告最小入口；
- 新增不同安装包 SHA-256 的跨版本升级脚本，并实际通过 `0005_course_package_lifecycle → 0006_notebook_recovery_reports` 覆盖迁移；
- 最终 Python 85 个测试通过；OpenAPI 70 条路径、25 个 Schema；前端 typecheck/build、Rust fmt/check/3 个测试通过；
- M0 strict、M4 Python Docker、M6 Notebook Docker、同版本安装和跨版本升级全部回归通过；
- Notebook 最终镜像摘要为 `cs-academy-notebook-runner@sha256:3420287f4010c618407e3dced5350de6c68edcc23e9273b7f2b35cef6a97f576`；
- 最终 NSIS SHA-256 为 `120DB7625A75C0FB65BECCA0A00D92C7864BD20426E8D07ACACD1B9D6488828E`，大小 44,734,233 bytes；
- Sidecar 三次最终采样 ready 中位数 2243 ms、最大 3865 ms、工作集峰值 97.2 MB。

详细证据：`reviews/2026-07-27-M6与跨版本升级验收记录.md`。

### 已完成但仍有限制

- Notebook 当前只公开纯文本，不支持图片、表格和文件 artifact；
- Notebook 镜像由开发/发布流程准备，安装包不内置镜像；运行时不会自动联网、拉取或构建；
- 恢复为确定性纵向切片，尚未实现完整计划重排算法；
- 报告尚未接入 transfer preview/send；
- 当前数据目录停机后的原子恢复导入与切换仍未实现；
- 课程包自定义 Runner、任意 Dockerfile 受限试构建、protected bundle lease 和完整 rubric 仍未完成。

### 当前待办与发布口径

- M7：正式 CS106A U0—U9、四类示范单元、通用 capability 扩展和真实试学；
- M8：完整安全专项、稳定性能样本、SBOM/签名和四周真实使用 Gate；
- 真实云 Provider 的 `awaiting_credential → lease → send attempt` 仍需实现；
- Candidate 要求的四周、12 次会话、3 个实验、1 个大型实验、3 次复测和 1 次真实恢复不能由自动化代替；
- 当前可以称为“含 Python/Notebook 受限实验、恢复诊断、本地报告、备份和可升级安装链的本地学习闭环开发版”；
- 仍不得称为完整 M6/M7/M8、`V1 Candidate` 或 `V1 Validated`。

## 23. 2026-07-31 U0 真实学习纵向切片

### 已完成并验证

- 新增 `0007_course_learning_delivery`，把课程包资源、课时、测验、阶段提交、作答尝试、实验定义和定义哈希纳入正式迁移血缘；
- 课程包激活后由包内定义实际驱动 `retrieval → instruction → practice → reflection`，阶段必须留下独立证据，必做选择题必须正确，开放题只记录提交，最终反思至少 40 字；
- 完成课时后写掌握证据并按包内声明安排两天后复测；
- 课程包实验只把 starter 复制到工作区，测试文件和命令保留在核心私有索引与 Runner staging；实际 Runner digest 必须与 package lock 一致；
- U0 更新为 `0.2.0` 可试学候选，包含原创中文导读、确定性单选/多选、开放解释、环境微实验和复盘；
- 已生成可直接导入的 `dist/cs106a-u0-sample-0.2.0.academy-course`，大小 14,886 bytes，SHA-256 为 `69FCB3B1AECC6F76C9A3AF28244F6BF931AAEF76FE244A5497585273F8235E51`；`dist/` 按仓库规则忽略；
- 严格课程包校验通过：21 个文件、0 warning，`content_hash=9af858ebdedeff889003b91661764f58d956687531417aee51768f4baa1afd15`，`lock_hash=cf9d350f27c6589253dc5cd0cfaf47597b951a5a9d8aa37c2bb1abb204b32812`；
- 完整 Python 自动化通过：85 passed；OpenAPI 生成 72 paths/27 schemas；前端 typecheck 和 desktop build 通过；
- `scripts/docker_course_u0_harness.py` 真实 Docker 通过：starter 0、参考实现 1、工作区不暴露测试、实际镜像 digest 与 lock 一致；
- 实际浏览器完成提取、教学、练习、反思、复测安排和课程包实验工作区流程，控制台无错误；
- 重新构建包含 `0007` 的 PyInstaller onedir Sidecar 和 current-user NSIS；全量工程门、同版本安装升级、打包 Sidecar 启停及卸载冒烟通过；
- `0006_notebook_recovery_reports → 0007_course_learning_delivery` 跨安装包迁移通过：数据库完整性、外键、profile 计数、外部数据标记和卸载保留均通过；
- 最新 NSIS 大小 44,757,897 bytes，SHA-256 为 `30480526D89DFEAC37CBF070CCC199D7CD58944E89A797418D62059C99CF37B8`；三次 Sidecar ready 中位数 2951 ms、最大 9429 ms、工作集峰值 97.5 MB，最大值继续按冷启动/扫描样本单独记录；
- 新增 `docs/guides/U0真实试学操作指南.md`，给出安装、固定镜像手动准备、导入/信任/授权、课时、实验、两天后复测和反馈记录步骤；不提供实验最终代码；
- Stanford 课程归档和 syllabus 于 2026-07-31 重新访问可用，仍只按 `link_only` 使用；
- 详细证据见 `reviews/2026-07-31-U0真实学习纵向切片验收记录.md`。

### 已完成但未验证

- 尚未由项目所有者本人完成 U0 试学；当前只能称“功能与自动化可试学候选”，不能声称教学效果通过；
- 当前公开测试适合 U0 环境微实验；需要保密材料的课程仍未完成 protected bundle lease。

### 待决定

- 项目所有者需要确认每周 4 次还是 5 次、单次 60 还是 75 分钟、当前 Python/编辑器经验和最常见中断原因；
- 项目所有者需要在试学后决定 U0 是否增加 15—20 分钟 Python 基础小程序，以及现有练习难度是否合适。

### 下一步最小任务

1. 项目所有者真实试学 U0，记录时长、卡点、误判、帮助层级和两天后复测体验；
2. 根据真实试学修订 U0，不绕过问题直接批量生成后续单元；
3. U0 闭合后按同一“提取—教学—练习—实验—反思—延迟复测”证据链制作并试学 U1；
4. 在需要隐藏评分材料前完成 protected bundle lease。

### 明确不做与发布口径

本批次未批量生成 U1—U9，未复制或重新分发 Stanford 课程材料，未实现任意课程脚本、任意 Dockerfile 试构建、真实云 Provider 或完整视觉系统。当前可以称为“U0 功能与自动化可试学的本地学习闭环开发版”，仍不得称为完整 M7/M8、`V1 Candidate`、`V1 Validated` 或“整门课程已经完成”。

## 24. 2026-08-01 M3 本地教材与学习笔记切片

### 已完成并验证

- 新增 Alembic `0008_local_materials_notes`，建立本地用户教材、定位片段和学习笔记的正式数据血缘；旧数据库可按迁移顺序升级，备份清单和恢复验证覆盖用户教材文件及其哈希引用；
- 本地教材导入接受 PDF、Markdown 和纯文本，源文件以用户文档句柄管理并复制到应用数据目录；导入前后检查大小与 SHA-256，PDF 拒绝加密、损坏、超页数和超文本量输入，Markdown/纯文本拒绝无效 UTF-8；
- PDF 以页定位，Markdown 以标题/行区间定位；检索使用参数化查询并返回内容哈希，不返回绝对路径；页面支持按定位片段继续加载；
- 学习笔记以 Markdown 原文保存，支持关联课程、单元、目标、会话和工作区；更新使用 `expected_version` 乐观锁，冲突不会覆盖已有正文；桌面端按纯文本展示，不执行笔记中的 HTML 或脚本；
- 生成 OpenAPI `78` 条路径、`30` 个 Schema；`tests/integration/test_materials.py` 覆盖 Unicode 文件名、导入句柄一次性消费、PDF 空文本页、检索、笔记冲突、隐私清单、备份哈希和篡改拒绝；全量 Python 测试 `87 passed`，前端 `npm run typecheck` 与构建通过；
- 浏览器实测“记录”页：导入/检索本机教材、查看定位片段、创建笔记、编辑笔记并通过版本号保存；最终回归无控制台错误；
- Windows Candidate 工程门通过；新增安装包为 `dist/CS Academy Local_0.1.0_0008_x64-setup.exe`，SHA-256 为 `7E732A793A2564BEC77CBFAC69C72561411DF622458CADFDF02B738680CE0B1D`；Sidecar 3 次 ready 样本中位数 `2741 ms`、峰值工作集 `119 MB`，SQLite `3.45.3`/`delete` journal；
- `0007_course_learning_delivery → 0008_local_materials_notes` 跨版本安装、迁移、SQLite 完整性、profile 计数、外部数据标记、进程生命周期和卸载保留全部通过；旧包 SHA-256 为 `30480526D89DFEAC37CBF070CCC199D7CD58944E89A797418D62059C99CF37B8`；
- 详细证据见 `reviews/2026-08-01-M3本地教材与学习笔记验收记录.md`。

### 已完成但未验证

- 本地教材与笔记的自动化和一次浏览器流程已验证，但尚未由项目所有者在自己的教材、自己的学习记录和恢复场景中完成真实试学；
- 当前 PDF 文本提取依赖 `pypdf`，复杂版式、扫描件 OCR 和富媒体内容仍明确不做；

### 待决定

- 项目所有者需先完成 U0 真实试学并反馈教材导入、定位检索、笔记记录是否真正帮助学习，再决定是否调整交互或领取 U1；
- 若未来需要扫描件 OCR、受保护教师材料或云端教材同步，必须先补充产品/安全 ADR 和密钥、信任、租约及恢复契约。

### 下一步最小任务

1. 项目所有者按 `docs/guides/U0真实试学操作指南.md` 完成 U0 真实课时，并记录教材定位、笔记和延迟复测体验；
2. 根据真实反馈修订 U0 与本地教材/笔记切片；
3. U0 闭合后再按同一真实学习证据链制作并试学 U1，逐单元扩展至 U9；
4. 在需要隐藏评分材料或云端发送前，先完成 protected bundle lease 与 Provider 的正式 ADR。

### 明确不做与发布口径

本批次不实现 OCR、任意网页抓取、富内容脚本执行、云端教材同步、真实云 Provider、受保护 bundle lease 或 U1—U9 批量课程生成。当前可以称为“包含本机教材定位检索和 Markdown 学习笔记的 U0 可试学本地学习闭环开发版”，仍不得称为完整课程、`V1 Candidate`、`V1 Validated` 或“所有单元已经完成”。

## 25. 2026-08-01 课程包真实学习证据链审计门

### 已完成并验证

- 新增 `scripts/course_learning_audit.py`，对 `completion.required_units` 中的每个单元检查目标引用、`retrieval → instruction → practice → reflection` 阶段顺序、每个必需阶段的非空教材/练习证据、必做确定性练习、反思材料、延迟复测和核心实验执行材料；
- 新增 `academy-course audit-learning <dir>`，并为 `pack` 增加可选 `--learning-gate`；生产课程包可以在归档前阻止缺少真实学习证据的内容，普通 Schema/lock 校验不再被误写成教学完成；
- 审计覆盖本地资源 UTF-8/非空、HTTPS 外链、练习选项与正确答案、实验 starter 可编辑面、可见测试、环境引用、argv runner 和 CPU/内存/PID/超时/输出限制；不读取或暴露隐藏答案；
- U0 `0.2.0` 审计通过：要求单元 `u00`、1 个课时、4 个学习阶段、3 个练习、4 个资源、1 个受限实验；`pack --learning-gate` 生成归档成功且内容哈希保持不变；
- 缺少阶段/延迟复测的模拟课时审计失败；指定 `u00`—`u09` 时当前包因缺少 `u01` 等单元失败；最小探索 fixture 因没有要求核心单元失败；
- `tests/unit/test_course_cli.py`：12 passed；详细验收见 `reviews/2026-08-01-M7课程包真实学习证据链审计记录.md`。

### 已完成但未验证

- 审计只能证明课程包具备可执行结构，不能证明学习目标、难度和教学负担适合项目所有者；U0 仍未由项目所有者真实试学；
- 当前课程包仍只有 U0，尚未有 U1—U9 内容可供审计或学习。

### 待决定

- 项目所有者完成 U0 真实试学后，需确认 U0 是否加入 15—20 分钟 Python 小程序、实验难度和复测负担；
- 在真实试学反馈前，不领取 U1，也不把审计通过解释为 U1—U9 已完成。

### 下一步最小任务

1. 项目所有者使用 U0 安装包和课程包完成真实 Trial，并记录阶段时长、卡点、实验失败原因和两天后复测；
2. 根据反馈修订 U0；
3. 批准后制作 U1，并强制通过 `audit-learning`、真实 Runner、浏览器和项目所有者试学；
4. 依次扩展 U2—U9，不生成只有页面或模拟按钮的占位单元。

### 明确不做与发布口径

本批次不生成 U1—U9 内容，不实现 OCR、任意网页抓取、真实云 Provider、protected bundle lease 或隐藏测试分发。当前可以称为“带真实学习证据链审计门的 U0 可试学开发版”，仍不得称为完整课程、`V1 Candidate`、`V1 Validated` 或“每个单元已经完成”。
