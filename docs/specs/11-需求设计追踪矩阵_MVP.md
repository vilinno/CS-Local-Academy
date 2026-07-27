# CS Academy Local 需求—设计—测试追踪矩阵（MVP）

> document_id：TRACE-001  
> version：0.1.0  
> status：approved
> owner：项目所有者  
> reviewers：开发前一致性自审（2026-07-17）  
> approved_at：2026-07-24
> last_reviewed_at：2026-07-27

## 1. 核心追踪

| 需求 | 设计/契约 | 数据/API | 测试 |
|---|---|---|---|
| 一主一副、暂停不释放 | PRD 4；ADR-0004 | DB Enrollment；API 9 | COURSE-01—06、E2E-03 |
| 今日学习与提醒 | PRD 8；TECH 4；UX 2—4 | plans/sessions；API 10 | 学习与恢复、性能 |
| 中断恢复 | PRD 7、14 | recovery cases；API 10 | E2E-02 |
| 课程包导入与信任 | PRD 5；SCHEMA；RUNNER 3 | packages/trust/auth；API 8 | M0-10、课程包契约 |
| 活动课程版本固定 | ADR-0008；SCHEMA 15 | pinned fields；upgrade impact | COURSE-06 |
| Python/Notebook 实验 | RUNNER 2、9 | workspace/jobs/test runs | 实验与评分 |
| VS Code 外部编辑 | TECH 4；RUNNER 6；UX 6 | Tauri command + workspace | E2E-01 |
| 自动评分与六类证据 | PRD 14；SCHEMA 11 | attempts/test/mastery | 实验与评分、复测 |
| 严格 AI 私教 | PRD 11；TUTOR | tutor/transfer API | TUTOR-01—04 |
| 不可变云端批准 | ADR-0007；DB 6；API 13 | transfer preview/items/attempts | PRIV-01—05、E2E-04 |
| 教材本地导入 | PRD 9 | user documents；API 11 | 学习与恢复、隐私 |
| 快速记录问题 | PRD 8.3 | quick notes；API 11 | CRUD + 重启保持 |
| 学习笔记 | PRD 9.2 | learning notes；API 11 | CRUD + transfer selection |
| 富内容不可信 | ADR-0009；TECH 7 | resource grants | M0-09 |
| 备份恢复 | PRD NFR；DB 10 | backup/restore API | 备份迁移删除 |
| CS106A 主课程 | COURSE-ADAPT | course package | E2E-01、Candidate 真实使用 |

## 2. 非功能追踪

| NFR | 设计 | 测试 |
|---|---|---|
| 本地单用户 | TECH 2、5；DB 1 | 无网络核心闭环 |
| 启动与常驻 | TECH 2、12 | M0-01、热/冷路径 |
| 权限最小化 | ADR-0003；TECH 4 | M0-02—04 |
| 数据可恢复 | DB 10—12 | 备份/迁移/中断 |
| 课程内容安全 | SCHEMA 13—14；RUNNER | 课程包安全矩阵 |
| Windows V1 | TECH 13 | Windows 实机 Gate |

## 3. 里程碑覆盖

- M0：TECH、SCHEMA、DB、API、RUNNER 的阻塞风险；
- M1—M3：桌面、课程制度、今日学习和无实验闭环；
- M4：实验垂直切片；
- M5：AI 与隐私；
- M6：Notebook、恢复、报告与备份；
- M7：完整课程与示范单元；
- M8：Candidate Gate。

当前可行版本增加自动化与 Windows 实机证据 `E2E-LOCAL-01`，覆盖 Trial/Activate、暂停不释放主线名额、今日任务、会话草稿恢复、幂等完成、quick note 和复测证据。它是 M1—M3 的纵向切片，不替代包含真实课程包、实验、AI 和恢复演练的 E2E-01—04。

M4 可行切片增加 `E2E-LOCAL-02`，覆盖核心托管工作区、Tauri Core 路径校验、不可变 snapshot、PythonProjectRunner、visible/hidden case 脱敏、取消与评分证据。实现对应 `0003_labs_jobs_idempotency`、API 12、RUNNER 8/11/12 和真实 Docker harness；尚不覆盖 Notebook、正式 CS106A 包、protected bundle lease 或完整 rubric。

M5—M6 可行切片增加 `E2E-LOCAL-03`：M5 对应 ADR-0007、TUTOR 4—7/12、API 13 和 `0004_tutor_privacy`，覆盖四项独立分析、不可变 preview、批准、一次消费、源变化失效和本地泄漏检查；M6 对应 DB 10、API 15，覆盖核心备份 manifest、SQLite/外键/文件哈希/snapshot 引用及隔离恢复演练。真实云 Provider、Notebook 和当前数据目录原子切换仍未覆盖。

M6 增加 `E2E-LOCAL-06`：对应 RUNNER 9/19、DB 10/12、API 10/12/14 和 `0006_notebook_recovery_reports`，覆盖 Notebook 旧输出清除、全新 kernel、断网受限容器、主动 MIME 清洗、恢复原因持久化、确定性诊断、允许动作应用、无机械任务债务、掌握证据摘要和本地聚合报告。当前数据目录原子恢复切换、Notebook artifact/图片、真实恢复使用证据仍未覆盖。

M7 课程制作与信任门增加 `E2E-LOCAL-04`：对应 SCHEMA 3—5/12—16、API 8、ADR-0006/0008 和 `0005_course_package_lifecycle`，覆盖真实 `.academy-course` 的锁定、ZIP 安全检查、ID/CourseRef 语义验证、一次性文件句柄、四项显式信任、独立执行策略审计、课程索引和 Trial package/lock/grader/environment 固定。正式 U0—U9、课程包自定义 Runner、四类示范单元与真实试学仍需后续完成。

M8 工程发布链增加 `E2E-LOCAL-05`，并由 `E2E-LOCAL-06` 补充真实 `0005 → 0006` 跨 migration 覆盖升级：对应 ADR-0001、TECH 12—14 和 Candidate Windows 安装门，覆盖 PyInstaller onedir Sidecar、Tauri NSIS、临时目录静默安装、不同安装包升级、数据库完整性、数据保留、打包 Sidecar 启停和卸载。它不覆盖四周真实使用、12 次会话、3 个实验、1 个大型实验、3 次复测和 1 次真实恢复，因此当前状态仍不是 `V1 Candidate`。

任何新增 P0 需求必须先增加追踪行；没有设计、契约和测试三者之一，不得进入开发。
