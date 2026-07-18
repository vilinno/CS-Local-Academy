# CS Academy Local 项目交接

> 快照日期：2026-07-18  
> 当前阶段：M0 技术风险验证（实现批次）
> 当前结论：M0 骨架与自动化验证已实现；Docker/部分 Windows 实机证据待补齐；文档包仍为 `conditionally_approved`
> 维护规则：每个有实质影响的开发或文档批次结束后更新本文件

## 1. 一分钟了解项目

CS Academy Local 是面向单个用户的本地常驻计算机科学学习系统。它把公开大学课程整理为每日教学、练习、实验、评分、复习和中断恢复流程，并通过严格的苏格拉底式 AI 私教提供方向性帮助。

产品实行“一主一副”：一门完整推进的主线课程和一门低负担探索课程。系统可以约束课程切换、暂停探索内容、延迟提示或安排复测，以解决用户兴趣过广、课程难以坚持、遇到困难缺少指导和知识难以迁移的问题。

V1 的工程目标是形成可运行的 Windows 桌面闭环；产品有效性目标是用户最终完成一门主线课程并能独立完成核心实验和延迟复测。二者不能混为一谈。

## 2. 当前仓库状态

### 2.1 已有内容

当前仓库已包含 M0 技术验证实现和自动化测试；M1—M8 产品功能尚未开始。完整产品 UI、课程内容和正式业务数据库仍未实现。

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

### 2.2 文档状态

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
