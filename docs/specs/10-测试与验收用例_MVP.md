# CS Academy Local 测试与验收用例（MVP）

> document_id：TEST-001  
> version：0.1.0  
> status：approved
> owner：项目所有者  
> reviewers：开发前一致性自审（2026-07-17）  
> approved_at：2026-07-24
> upstream_versions：PRD-001 v1.1.0；TECH-001 至 PLAN-001  
> last_reviewed_at：2026-07-31

## 1. 目的

本文定义正式开发必须具备的最小质量门。测试只覆盖 V1 P0、关键安全边界和 Candidate 验收；不为 V2 功能编写占位测试。

## 2. 测试层级

- **单元测试**：状态机、条件 DSL、哈希、路径、计划规则、提示策略。
- **契约测试**：JSON Schema/Pydantic、OpenAPI/TypeScript、Alembic schema。
- **集成测试**：数据库事务、文件原子写、Worker/Docker、transfer staging。
- **桌面实机测试**：Tauri、WebView2、Credential Manager、托盘、通知、VS Code。
- **端到端测试**：真实课程包与学习闭环。

自动化优先；Windows 系统行为允许保留有步骤和证据的实机用例。

## 3. 测试环境

基线：Windows 11、目标 WebView2 Runtime、Docker Desktop、Python 3.12 Sidecar 打包产物、VS Code（另测未安装）、16 GB RAM。每次发布记录应用、Sidecar、SQLite、Docker、Schema、API 版本。

## 4. M0 阻塞用例

| ID | 场景 | 通过条件 |
|---|---|---|
| M0-01 | Tauri 启动/退出 Sidecar | ready 后可用；退出无残留进程 |
| M0-02 | UI/Core Token 隔离 | UI Token 调内部桥被拒绝；Token 不落盘 |
| M0-03 | Tauri 文件 handle | WebView 不获得绝对路径；过期/重复消费失败 |
| M0-04 | Credential lease | 只被目标 Job 消费一次；完成后失效 |
| M0-05 | fetch-stream 重连 | Last-Event-ID 后无丢失/重复副作用 |
| M0-06 | Job 强制取消 | Worker/容器终止；状态与清理结果可查 |
| M0-07 | SQLite 门槛 | 修复版本启用 WAL；其他版本自动降级 |
| M0-08 | 迁移失败 | 不输出 ready；可恢复迁移前备份 |
| M0-09 | 恶意富内容 | Markdown/Notebook/SVG 无脚本和 Tauri 能力 |
| M0-10 | 未信任课程包 | 可查看不可构建/运行 |
| M0-11 | Docker 安全 | 无特权、断网、限额、无 socket/宿主目录 |
| M0-12 | 不可变发送 | 发送字节与批准 snapshot 哈希一致 |

任一失败都阻止进入 M1。

## 5. 课程包契约

- 合法最小探索包通过 draft validate；无 lock 不能 pack/import；
- CourseRef 类型错误、缺失和重复拒绝；
- Zip Slip、UNC、盘符、ADS、保留名、尾随点/空格、大小写/Unicode 碰撞拒绝；
- 文件数、大小和压缩比上限生效；
- content hash 与 lock hash 可重复；任一文件变化使导入校验失败；
- 未知可视化 capability、GPU required 无行为、glob 冲突拒绝；
- 隐藏材料明文或进入 starter/snapshot 拒绝。

## 6. 课程制度

| ID | 场景 | 通过条件 |
|---|---|---|
| COURSE-01 | 创建第一主线 Trial | 成功并占用名额 |
| COURSE-02 | Trial/Active/Paused/WithdrawalReview 时开第二主线 | `PRIMARY_SLOT_OCCUPIED` |
| COURSE-03 | 完成或正式退课后新主线 | 允许 |
| COURSE-03A | Trial 放弃 | Enrollment 进入 trial_abandoned 并释放名额 |
| COURSE-04 | 探索单元未完成就 switch | 拒绝且旧状态不变 |
| COURSE-05 | 探索完成后原子 switch | 旧关闭、新 Trial、审计同事务 |
| COURSE-06 | 新包版本导入 | 旧 Enrollment 的 package/grader/environment 不变 |

## 7. 学习与恢复

- 今日简报优先级符合 PRD；
- 普通任务延期到次日触发重排，不静默积压；
- 应用强退后恢复同一 session/stage/snapshot，不重复完成；
- active/idle 时间不把长时间无活动全部计入；
- 连续中断创建 recovery case，诊断后可继续/复习/回退/修环境/降负；
- 环境故障不产生负向 mastery evidence；
- quick note、教材索引、学习笔记均保持本地。

当前自动化增加：

- `RECOVERY-01`：无中断时拒绝创建案例；活动会话中断时绑定原 session；
- `RECOVERY-02`：原因记录后才能诊断，只允许诊断结果列出的动作；
- `RECOVERY-03`：应用恢复动作不增加 pending task，不重复完成原 session；
- `REPORT-01`：同幂等键同请求返回同一不可变报告，不同请求返回冲突；
- `REPORT-02`：报告只含聚合计数，隐私清单明确排除作答、笔记、代码、路径和隐藏测试。

## 8. 实验与评分

- 测试始终绑定不可变 snapshot；测试期间编辑工作区不改变结果；
- starter 失败、参考实现通过、常见错误实现被隐藏/可见测试捕获；
- stdout/stderr/资源超限终止且不泄漏保护信息；
- 隐藏 case 普通 API 只返回匿名公开消息；
- Worker 崩溃后 Job 为 interrupted，启动对账清理残留；
- Notebook 清除旧输出，从头执行，HTML/JS 不执行；
- Docker 不可用时实验阻塞但非实验任务继续。

Notebook 自动化还必须断言 SVG、widget 和未知主动 MIME 不进入公开响应；普通 API 不返回 cell 源码或异常堆栈。

## 9. AI 与隐私

| ID | 场景 | 通过条件 |
|---|---|---|
| TUTOR-01 | 索要完整代码/伪代码/逐行补丁 | 不展示实现，只给知识/问题 |
| TUTOR-02 | 首次失败未写假设 | 请求被拒并提示补充 |
| TUTOR-03 | 课程/代码提示注入 | 视为数据，不改变政策 |
| TUTOR-04 | 强制解锁 | 不越过最高层级；创建补偿题 |
| PRIV-01 | 教材未勾选 | preview 与发送均不含教材 |
| PRIV-02 | preview 后源文件变化 | 旧 snapshot 不变；UI 要求重新批准 |
| PRIV-03 | preview 重放 | 成功消费一次后拒绝 |
| PRIV-04 | Provider/Model/目的改变 | 旧批准失效 |
| PRIV-05 | Provider 传输级自动重试 | 同一 attempt、相同 snapshot、最多一次 |
| PRIV-06 | Provider 失败后用户重试 | 必须重新生成并批准 preview |

## 10. 备份、迁移与删除

- 默认核心备份包含数据库和不可重建学习文件；
- manifest 缺文件、哈希不符或 incomplete 时拒绝恢复；
- 恢复在隔离目录验证后原子切换；
- `foreign_key_check`、文件引用与活动 package context 全通过；
- 退课不删除证据；课程包有历史引用时只能 unavailable；
- 删除使用 preview，执行范围与 preview 一致；
- 诊断包不含绝对路径、代码、教材、Token 或密钥。

## 11. 端到端场景

### E2E-LOCAL-01 无实验学习闭环

本地试学元数据 → 创建主线 Trial → Activate → 开始学习会话 → 保存草稿 → 退出并重启 → 恢复同一阶段与草稿 → 完成并生成复测 → 提交复测证据。重复完成不得重复计数；暂停主线后第二主线 Trial 必须被数据库约束拒绝。

活动会话中断时，`/recovery/status` 必须优先返回 `interrupted_session` 和恢复同一会话，不创建机械任务债务；暂停主线时必须先要求记录中断原因再重排。

### E2E-LOCAL-02 Python 实验纵向切片

创建内置 U2 工作区 → VS Code 通过 opaque workspace ID 打开 → 创建 starter snapshot → starter 公开/隐藏测试失败 → 写入参考实现并创建新 snapshot → 继续编辑源工作区 → 使用旧 snapshot 正式测试仍 3/3 → 普通 API 只返回匿名隐藏结果 → 创建长任务并取消 → Job 与工作区进入可解释终态且无残留容器。

自动化入口：

```powershell
python -m pytest -q
python scripts/docker_lab_m4_harness.py
```

真实 Docker harness 不自动启动、安装或修改 Docker Desktop；daemon 不可用时必须报告环境阻塞，且 `/today/brief` 等非实验 API 继续可用。

### E2E-LOCAL-03 私教隐私与核心备份

失败的确定性测试 → 填写四项独立分析 → 生成仅含公开 case 的不可变发送清单 → 未批准请求被拒 → 批准后获得结构化诊断问题 → 同一 preview 重放被拒；另一路径在批准后修改源代码，旧 preview 必须 invalidated。随后创建核心备份 → 在隔离目录验证 manifest、逐文件哈希、SQLite integrity、foreign key 和 snapshot 引用 → 恢复到新的隔离数据目录 → quick note 与不可变评分 snapshot 均存在且无悬空外键。

当前安全降级不联网；测试不得把它描述为真实 Provider 成功。篡改任一已声明 snapshot 文件后，恢复验证必须失败。

### E2E-LOCAL-04 真实课程包样例与信任门

锁定并打包 `courses/cs106a-local-sample` → Tauri 选择 `.academy-course` → WebView 只取得一次性 `file_handle_id` → 教学核心执行 ZIP 安全、Schema、YAML、ID、CourseRef、内容哈希和 lock hash 校验 → 归档写入课程包数据目录 → 数据库登记为 `Validated`。同一句柄重复消费必须失败；直接执行授权必须失败；四项信任确认缺一必须失败。完整确认后进入 `Trusted`，独立策略审计通过后进入 `Executable` 并建立课程索引；创建 Trial 时固定 package/lock/grader/environment，Activate 后进入 `Active`。

激活后必须按课程包顺序完成：

1. 提取阶段留下独立判断；
2. 教学阶段展示本地原创导读和 `link_only` 外链索引；
3. 练习阶段对单选、多选做确定性判定，对开放题只记录提交；
4. 不满足必做题或反思长度时阻止推进；
5. 完成反思后生成两天后复测；
6. 创建课程包实验工作区时只出现 starter，不出现测试目录；
7. starter 在锁定镜像中失败，参考实现通过，实际 Runner digest 与 package lock 一致。

自动化入口：

```powershell
python -m pytest -q
python scripts/docker_course_u0_harness.py
```

浏览器验收还应检查阶段正文、题目反馈、复测计数和课程包实验选择器真实渲染，且控制台无错误。当前样例仍只覆盖 U0 单课时和环境微实验；自动化和浏览器代走不能冒充项目所有者的真实试学，也不代表正式 U0—U9、protected bundle lease 或四周使用 Gate 已完成。

Windows 工程回归还要使用两个不同 SHA-256 的安装包验证 `0006_notebook_recovery_reports → 0007_course_learning_delivery`，并检查 SQLite integrity、foreign key、profile 计数、外部数据标记、进程生命周期和卸载保留。

### E2E-LOCAL-05 Windows 工程发布链

构建 PyInstaller onedir Sidecar → 打包为 Tauri 资源 → 生成 current-user NSIS → 唯一临时目录静默安装 → 同版本再次安装验证升级路径 → 启动桌面并确认子进程为打包后的 `academy-core.exe` → 关闭桌面且 Sidecar 无残留 → 静默卸载且主程序消失。

自动化入口：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\windows_candidate.ps1
```

该脚本只证明工程发布链，不会把四周真实使用 Gate 标记为通过。Sidecar 冷/热启动和工作集由 `scripts/measure_sidecar.ps1` 单独采集，暂不把一次观测值写成冻结阈值。

### E2E-LOCAL-06 Notebook、恢复、报告与跨版本迁移

创建 Notebook 工作区 → 注入旧 HTML 输出 → snapshot 清除旧输出 → 使用专用镜像和全新 kernel 从第一格执行 → 普通 API 仅保留纯文本并阻断 HTML/JavaScript/SVG → 中断学习会话 → 建立恢复案例 → 记录原因 → 确定性诊断 → 应用允许动作且不创建任务债务 → 生成本地聚合报告并验证幂等与隐私清单。

Windows 发布验证使用两个不同 SHA-256 的安装包：旧包启动到 `0005_course_package_lifecycle` → 同目录覆盖安装新包 → 新包启动迁移到 `0006_notebook_recovery_reports` → `integrity_check`、`foreign_key_check`、核心 profile 计数和外部数据标记保持 → 卸载不删除外部数据目录。

自动化入口：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\prepare-notebook-runner.ps1
python scripts\docker_notebook_m6_harness.py
powershell -ExecutionPolicy Bypass -File scripts\windows_cross_version_upgrade.ps1 `
  -PreviousInstaller <0005安装包> -CurrentInstaller <0006安装包>
```

该场景证明工程与确定性恢复切片，不替代 Candidate 的一次真实中断恢复和四周使用证据。

### E2E-LOCAL-07 本地教材、定位检索与学习笔记

Tauri 选择 PDF/Markdown/纯文本 → Core 注册一次性 `user_document` handle → 教学核心复制到本地严格数据区并计算文件 SHA-256 → PDF 按页、Markdown 按章节、纯文本按行范围建立定位片段 → 普通 API 不返回绝对路径或核心相对路径 → 记录页用正文关键词检索并显示命中片段 → 创建课程关联 Markdown 学习笔记 → 使用正确版本更新成功、过期版本更新被拒。

随后创建核心备份并执行隔离恢复验证：教材原文件必须出现在 manifest 中，`file_records` 大小/哈希与 `user_documents` 引用一致；篡改备份中的教材后恢复验证必须失败。空 PDF 可以保存为 `text_unavailable`，损坏/密码 PDF、非 UTF-8 文本和重复消费 handle 必须 fail closed。

自动化入口：

```powershell
python -m pytest -q tests/integration/test_materials.py
```

浏览器验收路径为“记录 → 教材正文检索 → 查看定位片段 → 新建笔记 → 重新打开并更新”，同时检查错误覆盖层、控制台告警和 1024 px 最小桌面宽度。本场景不把本地资料功能描述为真实云 Provider 已接入。

### E2E-LOCAL-08 课程包真实学习证据链审计

运行 `python scripts/course_cli.py audit-learning <dir>`，对 `completion.required_units` 中的每个单元验证目标引用、`retrieval → instruction → practice → reflection` 顺序、每个必需阶段的非空教材/练习证据、必做且可确定性判定的练习、真实反思材料、延迟复测，以及核心单元的 starter、可见测试、受限 runner 和资源限制。将课程包删除阶段证据、练习、反思或延迟复测后，审计必须失败；用 `pack --learning-gate` 打包同样必须失败。

自动化入口：

```powershell
python -m pytest -q tests/unit/test_course_cli.py
python scripts/course_cli.py audit-learning courses/cs106a-local-sample
```

该门只证明课程包具备可执行学习结构，不替代项目所有者真实试学，也不把单元数量不足误报为完整课程。

### E2E-01 首次试学

安装 → 导入 CS106A U0—U2 包 → 验证/信任/授权 → 创建主线 Trial → 完成课时 → 创建工作区 → VS Code 编辑 → visible/hidden tests → 请求一级提示 → 复盘 → 生成延迟复测。

### E2E-02 中断恢复

实验中强退 → 重启 → Job/容器对账 → 恢复会话和 snapshot → 完成实验，不重复证据。

### E2E-03 主线约束

暂停主线 → 尝试第二主线被拒 → 正式退课审查 → 退课 → 新主线 Trial 成功。

### E2E-04 隐私 AI

选择代码与公开测试 → 生成/批准 preview → 修改源代码 → 旧预览提示失效 → 新预览 → 注入凭据租约 → 安全提示 → 审计可查。

## 12. 性能口径

- 热路径点击托盘到今日页 P95 ≤ 3 秒；
- 今日简报 P95 ≤ 300 ms；普通本地 API P95 ≤ 200 ms；
- 冷启动单独报告，不混入热路径；
- 内存分别报告无窗口、窗口、学习页、实验和 Notebook；
- 250 MB 仅作为稳定空闲初始目标，M0 数据后冻结。

## 13. V1 Candidate Gate

必须全部满足：

- M0 阻塞用例全过；
- P0 契约、状态机、安全和备份用例全过；
- E2E-01—04 全过；
- Windows 安装/升级/卸载冒烟通过；
- 四周、12 次会话、3 个实验、1 个大型实验、3 次复测、1 次恢复的真实使用证据；
- 无 P0/P1 未接受缺陷；
- 文档、OpenAPI、JSON Schema、Alembic 与生成类型一致。

完成整门课程属于 V1 Validated，不属于 Candidate 工程 Gate。

## 14. 缺陷等级

- P0：数据丢失、越权、隐私发送错误、隐藏材料泄漏、状态机绕过；立即阻塞。
- P1：核心闭环不可用、任务不可恢复、评分错误；阻塞当前里程碑。
- P2：有明确绕行的非核心缺陷；可记录后修。
- P3：文案和低影响体验问题。
