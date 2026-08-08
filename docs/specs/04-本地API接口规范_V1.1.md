# CS Academy Local 本地 API 接口规范 V1.1

> document_id：API-001  
> api_version：v1-draft.2  
> document_version：1.1.0  
> status：approved
> owner：项目所有者  
> reviewers：开发前一致性自审（2026-07-17）  
> approved_at：2026-07-24
> upstream_versions：PRD-001 v1.1.0；TECH-001 v1.1.0；DB-001 v1.1.0  
> supersedes：`docs/04-本地API接口规范.md` v0.2.0  
> last_reviewed_at：2026-07-31

## 1. 边界与命名

`/api/v1` 是 WebView 与 Python 教学核心的普通业务接口。桌面高权限操作使用 Tauri Command；`/bridge/v1` 只允许 Tauri Core Token，永不暴露给 WebView。

统一名词：

- `package_key`：课程包逻辑 ID，如 `stanford.cs106a.python.local`；
- `package_record_id`：某次导入的具体版本数据库 ID；
- `enrollment_id`：一次主线或探索修读；
- `lab_definition_id`：导入索引中的实验定义；
- `workspace_id`：用户的实验工作区。

端点只使用上述资源名，不再混用 `course_id`、package ID 和 enrollment ID。

## 2. 启动与认证

Base URL：`http://127.0.0.1:{random_port}/api/v1`。

普通业务请求必须携带 `Authorization: Bearer <ui-token>`。`/bridge/v1` 使用独立 Core Token。Token 每次启动重新生成，只在内存中；不使用 Cookie、query、localStorage 或日志。

Sidecar ready 消息只在迁移、完整性检查和启动对账完成后输出：

```json
{"event":"ready","port":54321,"pid":12345,"api_version":"v1","app_version":"0.1.0"}
```

匿名 `/healthz` 只返回 `starting|ready|unhealthy` 和 API major。

## 3. 通用约定

- JSON 使用 UTF-8；时间为 UTC RFC 3339；本地日期为 `YYYY-MM-DD`；
- ID 为 UUID 字符串；列表使用游标分页；
- 资源变更请求包含 `expected_lock_version`；
- 创建或有副作用的请求支持 `Idempotency-Key`；
- 响应不返回绝对路径、密钥、隐藏测试、教师答案或模型私有推理。

错误格式：

```json
{
  "error": {
    "code": "PRIMARY_SLOT_OCCUPIED",
    "message": "当前主线名额已被占用。",
    "details": {"enrollment_id": "..."},
    "action": {"type": "open_enrollment", "target_id": "..."},
    "trace_id": "..."
  }
}
```

`details` 必须脱敏：绝对路径替换为资源 ID；代码、模型响应和教材仅返回摘要；诊断引用必须由受控 API 解析。

## 4. 安全响应与资源加载

本地资源响应至少设置：

```text
X-Content-Type-Options: nosniff
Cache-Control: no-store
Content-Security-Policy: default-src 'none'; img-src 'self' blob: data:; style-src 'unsafe-inline'
Referrer-Policy: no-referrer
```

小型内容使用带 Authorization 的 fetch 后生成 Blob URL。视频、大 PDF 或需要 Range 的内容先创建短期资源授权：

```http
POST /resource-grants
{"resource_id":"...","purpose":"inline_pdf","allow_range":true}
```

返回的 `grant_url` 使用独立、限定资源、60 秒过期的 grant；它不是 UI/Core 启动 Token。MIME 不在 allowlist、资源分类不允许展示或授权过期时拒绝。外部网页返回 `open_external` 动作，由 Tauri 在系统浏览器打开。

## 5. Job 与 fetch-stream SSE

业务接口创建 Job 后返回：

```json
{"job_id":"...","status":"queued","events_path":"/api/v1/jobs/.../events"}
```

前端使用：

```text
fetch(events_path, {
  headers: {Authorization: "Bearer ...", Accept: "text/event-stream", Last-Event-ID: "42"}
})
```

事件包含 `id`、`event`、单行 JSON data。事件序号持久化且单调递增。断线流程：查询 `GET /jobs/{id}` → 使用最后已处理 ID 重连 → 去重。若事件已过保留期，返回 `410 JOB_EVENT_HISTORY_EXPIRED`，客户端显示 Job 最终状态。

端点：

```text
GET  /jobs/{job_id}
GET  /jobs/{job_id}/events
POST /jobs/{job_id}/cancel
POST /jobs/{job_id}/retry
```

`retry` 只对服务端标为 `retry_available` 的纯安全任务有效，并创建新 Job。应用崩溃后的旧 running Job 变为 `interrupted`，不得伪装为仍运行。

取消状态：`queued → cancelling → cancelled`；强制终止后为 `cancelled_with_force`。取消超时与容器清理结果必须可查询。

## 6. 幂等语义

课程导入、试学创建、工作区创建、测试、报告、隐私发送和 AI 请求必须带 `Idempotency-Key`。服务端保存规范化 request hash：

- 同 key + 同 hash：返回原 HTTP 状态和资源；
- 同 key + 不同 hash：`409 IDEMPOTENCY_KEY_REUSED`；
- 源资源变化不改变旧结果；调用者必须新建 key；
- 默认保留 24 小时，课程导入与隐私发送保留 7 天。

## 7. 桌面高权限命令

以下能力**不是** HTTP API：

```text
pick_course_package
pick_user_document
pick_export_directory
store_provider_secret
delete_provider_secret
prepare_provider_lease
open_workspace_editor
show_notification
quit_application
```

WebView 只传资源 ID 和窄化意图。Tauri 与 Sidecar 的内部桥端点只接受 Core Token：

```text
POST /bridge/v1/file-handles
POST /bridge/v1/credential-leases
GET  /bridge/v1/workspaces/{id}/editor-intent
POST /bridge/v1/notification-intents/{id}/consumed
```

普通 UI Token 调用内部桥一律 401/403。公共 `/system/shutdown` 和读取密钥接口删除。

`editor-intent` 可在 Core Token 响应中携带核心登记的绝对工作区路径，供 Tauri Core 二次规范化并校验其位于应用数据目录的 `workspaces/{workspace_id}` 后启动 VS Code。该字段不得进入 WebView、普通业务 API、日志或错误正文。

## 8. 课程包接口

```text
GET  /course-packages
POST /course-packages/import-jobs
GET  /course-packages/{package_record_id}
GET  /course-packages/{package_record_id}/validation
POST /course-packages/{package_record_id}/validate
POST /course-packages/{package_record_id}/trust-decisions
POST /course-packages/{package_record_id}/execution-authorizations
POST /course-packages/{package_record_id}/revoke-trust
GET  /course-packages/{package_record_id}/upgrade-impact
```

导入请求只接受 Tauri 生成的 `file_handle_id`。信任和执行授权分别操作，不允许 `validate` 自动进入 Executable。

## 9. Enrollment 与一主一副

创建试学：

```http
POST /enrollment-trials
{
  "package_record_id": "...",
  "role": "primary",
  "idempotency_key_context": "..."
}
```

`role` 必须为 `primary|exploration`，且包已 Executable。

端点：

```text
GET  /enrollments
GET  /enrollments/{enrollment_id}
POST /enrollments/{id}/activate
POST /enrollments/{id}/abandon-trial
POST /enrollments/{id}/pause
POST /enrollments/{id}/resume
POST /enrollments/{id}/withdrawal-review
POST /enrollments/{id}/withdraw
POST /enrollments/{id}/complete
POST /exploration-enrollments/{id}/complete-unit
POST /exploration-enrollments/switch
```

`activate` 请求含 `expected_lock_version`，服务端根据 role 进入 `active` 或 `active_unit`。主线 `trial|active|paused|withdrawal_review` 均占名额；暂停后创建第二主线返回 `409 PRIMARY_SLOT_OCCUPIED`。

`abandon-trial` 仅允许 Trial，终态为 `trial_abandoned`，释放对应名额；它不等同于正式修读后的退课。

探索 switch 是原子操作：旧 Enrollment 必须为 `unit_completed`，或已退出且冷静期结束；新包必须支持 exploration。主线压力触发自动暂停使用内部计划服务，但通过同一状态机和审计。

## 10. 今日、计划、会话与恢复

```text
GET  /today/brief
POST /today/replans
GET  /plans/current
GET  /plans/{id}/tasks
POST /tasks/{id}/defer
POST /study-sessions
GET  /study-sessions/{id}
POST /study-sessions/{id}/pause
POST /study-sessions/{id}/resume
POST /study-sessions/{id}/complete
POST /study-sessions/{id}/stages/{stage_key}/start
POST /study-sessions/{id}/stages/{stage_key}/complete
GET  /recovery/status
POST /recovery-cases
GET  /recovery-cases/{id}
POST /recovery-cases/{id}/cause
POST /recovery-cases/{id}/diagnostic-jobs
POST /recovery-cases/{id}/apply
```

前端不能直接设置 recovery 决策、完成条件或 mastery state。普通任务延期最多到次日；大型实验通过 milestone 窗口处理。

## 11. 内容、教材、笔记与快速问题

```text
GET  /lessons/{lesson_id}
GET  /resources/{resource_id}
POST /resource-grants
GET  /quick-notes
POST /quick-notes
PATCH /quick-notes/{id}
POST /user-documents/import-jobs
GET  /user-documents/{id}
GET  /user-documents/{id}/locators
GET  /learning-notes
POST /learning-notes
PATCH /learning-notes/{id}
```

教材导入只接受 `file_handle_id`。普通响应返回资源 ID、MIME、哈希和定位信息，不返回本地路径。快速问题不是聊天请求。

## 12. Assessment 与 Lab

```text
GET  /assessment-items/{id}
POST /assessment-items/{id}/attempts
GET  /attempts/{id}
GET  /lab-definitions
POST /lab-definitions/{lab_definition_id}/workspaces
GET  /lab-workspaces/{workspace_id}
POST /lab-workspaces/{workspace_id}/snapshots
GET  /lab-workspaces/{workspace_id}/snapshots
POST /lab-workspaces/{workspace_id}/run-jobs
POST /lab-workspaces/{workspace_id}/test-run-jobs
GET  /test-runs/{test_run_id}
GET  /test-runs/{test_run_id}/cases
GET  /test-runs/{test_run_id}/notebook-output
```

统一使用 `/lab-workspaces/{workspace_id}/test-run-jobs`，删除旧 `/labs/{workspace_id}/test-runs`。运行必须绑定不可变 snapshot。隐藏 case 只返回匿名公开消息，绝不返回输入、期望输出、路径或私有 evidence。

Notebook 公开输出接口仅在运行成功且结果通过二次清洗后可用。响应只含 cell 序号、执行序号、纯文本输出、被阻断 MIME 类型和截断标志；不返回 cell 源码、HTML、JavaScript、SVG、widget、异常堆栈或本地路径。

打开 VS Code：WebView 调用 `open_workspace_editor(workspace_id)` Tauri Command；普通 UI API 不返回可执行文件或路径。Tauri Core 只接受 Core Token 的 `editor-intent`，并对返回路径再次执行应用数据根目录和工作区 ID 校验。

## 13. Tutor 与隐私快照

创建预览：

```http
POST /transfer-previews
{
  "purpose":"tutor_hint",
  "provider":"...",
  "model":"...",
  "selection":{"session_id":"...","workspace_id":"...","code_files":["main.py"]}
}
```

响应包含 preview ID、逐项类别/大小/哈希摘要、不会发送的类别、expires at 和 manifest hash。服务端已生成不可变 staging。

批准与发送：

```text
POST /transfer-previews/{id}/approve
POST /tutor-request-jobs
GET  /tutor-requests/{id}
POST /lab-workspaces/{workspace_id}/tutor-previews
GET  /transfer-previews/{id}
GET  /privacy/transfers
```

`tutor-request-jobs` 必须包含 approved preview ID、hint level、expected/actual/attempted/error hypothesis。服务端验证目的、Provider、Model、未过期、未消费和逐项哈希；实际只发送 staging。源代码改变不会改变预览内容，但 UI 必须提示“源已变化”，并要求重新预览；禁止悄悄发送新内容。

Tutor Job 创建后先进入 `awaiting_credential`；Tauri 注入单 Job 凭据租约后才进入 queued，30 秒内没有租约则失败。

当前本地安全降级 Provider `local-safe-fallback` 不联网、不需要凭据，仍必须经过完整 preview、批准、源文件复核、一次性消费、结构校验和泄漏检查。它只生成固定规则约束的知识唤醒/诊断问题，不得被描述为云端模型调用。未来云端 Provider 仍按 `awaiting_credential` 规则实现。

同一预览只能消费一次，并在首次网络发送前原子消费。Provider 适配器可以在同一 send attempt 内做一次传输级自动重试；用户主动重试必须重新生成预览。Provider 凭据由 Tauri 的单 Job 租约注入。

## 14. Review、Mastery 与报告

```text
GET  /reviews/today
POST /reviews/{id}/start
POST /reviews/{id}/complete
GET  /mastery
POST /report-generation-jobs
GET  /reports/{id}
GET  /reports/{id}/markdown
POST /reports/{id}/transfer-previews
POST /report-send-jobs
```

报告发送请求必须声明目的地与 Provider；同一报告可以有多次独立 transfer attempt，不使用单一 `sent_to_cloud` 作为事实来源。

## 15. 设置、状态、备份与诊断

```text
GET  /system/status
GET  /settings
PATCH /settings
GET  /settings/ai-providers
POST /backup-jobs
GET  /backups
POST /restore-validation-jobs
POST /diagnostic-bundle-jobs
GET  /privacy/data-inventory
POST /privacy/export-jobs
POST /privacy/delete-previews
POST /privacy/delete-jobs
```

诊断包默认不含绝对路径、代码、教材、答案、AI 正文、Token 和密钥。删除必须引用短期 delete preview，不能只传布尔确认。

当前核心备份 API 同步返回已完成的开发版结果，但仍使用 `*-jobs` 稳定路径；后续数据量需要异步时沿用同一路径和 Job/SSE 契约。`restore-validation-jobs` 只做隔离验证，不在线覆盖当前数据目录。

## 16. 稳定错误码最小集

```text
AUTH_INVALID
CORE_CHANNEL_REQUIRED
ORIGIN_REJECTED
RESOURCE_VERSION_CONFLICT
IDEMPOTENCY_KEY_REUSED
PRIMARY_SLOT_OCCUPIED
EXPLORATION_UNIT_NOT_COMPLETED
COURSE_PACKAGE_NOT_EXECUTABLE
COURSE_PACKAGE_VERSION_PINNED
TRANSFER_PREVIEW_EXPIRED
TRANSFER_PREVIEW_INVALIDATED
TRANSFER_PREVIEW_CONSUMED
JOB_INTERRUPTED
JOB_NOT_RETRYABLE
JOB_EVENT_HISTORY_EXPIRED
DOCKER_UNAVAILABLE
WORKSPACE_LOCKED
HIDDEN_RESOURCE_FORBIDDEN
RESOURCE_GRANT_INVALID
DOCUMENT_IMPORT_REJECTED
DOCUMENT_HANDLE_INVALID
DOCUMENT_NOT_FOUND
DOCUMENT_QUERY_INVALID
DOCUMENT_ASSOCIATION_INVALID
LEARNING_NOTE_INVALID
LEARNING_NOTE_NOT_FOUND
LEARNING_NOTE_CONFLICT
LEARNING_NOTE_ASSOCIATION_INVALID
```

错误文案可本地化，错误码不可随意改变。

## 17. OpenAPI 与契约测试

FastAPI OpenAPI 是 API 机器单一来源，生成 TypeScript 类型和客户端。发布构建运行：路径快照、枚举同步、所有状态变更的 request/response/lock/idempotency 检查、无未记录端点检查。

必须测试：双 Token 隔离、fetch-stream 重连、事件过期、取消强杀、崩溃对账、相同幂等键不同请求、主线暂停锁、探索原子 switch、不可变 transfer、受认证资源、绝对路径脱敏、隐藏材料拒绝。

## 18. 验收

- 不存在 EventSource + Authorization 的矛盾；
- 桌面高权限操作不属于普通 HTTP；
- 预览和发送使用同一不可变字节；
- 图片/PDF/视频有可实现的认证加载路径；
- 主线/探索接口与两套状态机一致；
- Lab 和课程包资源命名唯一；
- Job 重启、取消、事件与幂等语义可测试。

本版关闭 `REV-API-001` 至 `REV-API-007`。

## 19. 当前课程包生命周期纵向切片

2026-07-27 已实现课程包接口中的导入、读取验证结果、显式信任、执行授权和撤销信任最小闭环：

- 导入严格停在 `Validated`；
- `trust-decisions` 要求来源、许可、Dockerfile、远程输入四项均由本机项目所有者显式确认；
- `execution-authorizations` 重新验证只读归档与 lock，并审计 digest、构建/运行断网、非 root、只读根、命令 allowlist、远程输入哈希和预注册 capability；
- 只有 `Executable|Active` 课程包能够创建 Trial；
- Trial 固定 package version、content hash、lock hash、grader version 和 environment digest；
- Activate 后课程包进入 `Active`；普通 API 仍不返回课程包绝对存储路径。

该切片不把静态策略审计描述为任意 Dockerfile 的完整试构建，也不替代正式课程包实验与 protected bundle 验证。

## 20. 当前恢复状态切片

`GET /recovery/status` 已提供只读恢复诊断摘要：检测活动会话、暂停主线和到期复测，优先返回恢复上下文或记录中断原因的下一步；它明确返回 `task_debt_created=false`，不把缺课机械转换为待办债务。前端今日页在需要恢复时展示该摘要。恢复原因持久化、诊断题和原子应用重排仍使用第 10 节后续接口完成。

## 21. 当前课程包学习交付切片

2026-07-31 已在现有稳定路径下补齐课程包驱动的课时和测验接口：

```text
POST /study-sessions/{session_id}/stages/{stage}/complete
POST /assessment-items/{assessment_item_id}/attempts
```

- `POST /study-sessions` 对课程包 lesson 返回当前阶段、阶段清单、安全资源、公开测验配置和本会话最近结果；
- 阶段完成接口只接受当前阶段；前序阶段、必做题结果和最终反思长度不满足时返回稳定的 409 错误，不推进任务；
- 测验作答必须绑定活动会话和当前阶段；选择题返回 `correct|incorrect` 与公开反馈，开放题返回 `submitted`，不会声称自动判对；
- 完成最终反思后，服务写入掌握证据、完成 lesson task，并按课程包定义安排延迟复测；
- 课程包 lab 继续使用第 12 节的 workspace/snapshot/test-run 路径；普通 lab definition 响应不返回 starter 路径、测试路径、命令、评分器正文或绝对路径。

OpenAPI 已重新生成。当前实现只覆盖 U0 所需的受审查题型和阶段，不把任意课程 YAML 当作可执行程序。

## 22. 当前本地教材与学习笔记切片

2026-07-31 补齐第 11 节的本地资料接口，并增加记录页所需的教材列表：

```text
GET   /user-documents?query=&course_id=
POST  /user-documents/import-jobs
GET   /user-documents/{document_id}
GET   /user-documents/{document_id}/locators?query=&offset=&limit=
GET   /learning-notes?course_id=
POST  /learning-notes
PATCH /learning-notes/{note_id}
```

- 教材导入只接受 `user_document` 一次性 `file_handle_id`，允许 `.pdf|.md|.txt`；源文件变化、重复消费、损坏 PDF、非 UTF-8 文本和大小上限错误均拒绝；
- 导入响应只返回 opaque ID、标题、MIME、SHA-256、大小、索引状态和课程关联，不返回绝对路径、核心相对路径或文件记录 ID；
- locator 只返回页/章节/行范围、片段正文和片段哈希；默认分页 100 条、单次最多 200 条，带检索词时最多返回 50 个命中；
- 教材查询只在本机数据库中搜索标题、文件显示名和已提取片段；不会联网、抓取网页或把内容交给 AI；
- 学习笔记以 Markdown 原文保存；`PATCH` 必须带 `expected_version`，过期写入返回 409，正文不会被当作 HTML 执行；
- 当前云端发送清单尚未接入教材/笔记选择器，因此本切片只声明本地保存、定位和检索完成，不声称已发送给真实 Provider。

OpenAPI 已重新生成。本切片新增稳定错误族 `DOCUMENT_*` 与 `LEARNING_NOTE_*`，错误正文不包含源文件绝对路径。
