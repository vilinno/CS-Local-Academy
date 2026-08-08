# CS Academy Local 课程包 Schema 详细规范 V1.1

> document_id：SCHEMA-001  
> schema_version：1.0-draft.2  
> document_version：1.1.0  
> status：approved
> owner：项目所有者  
> reviewers：开发前一致性自审（2026-07-17）  
> approved_at：2026-07-24
> upstream_versions：PRD-001 v1.1.0；ADR-0006、0008、0009  
> supersedes：`docs/02-课程包Schema详细规范.md` v0.2.0  
> last_reviewed_at：2026-07-31

## 1. 契约地位与范围

本文是课程包的唯一可执行文字规范。JSON Schema 2020-12 是机器可读单一来源；Pydantic 模型、CLI、示例包和编辑器提示必须通过契约测试与其一致。

V1 只表达课程元数据、单元、课时、资源、测验、Python/Notebook 实验、评分、提示政策、预注册可视化和 GPU 请求。不支持课程自带 JavaScript、平台插件或任意宿主命令。

## 2. 最小目录

```text
course-pack/
├── course.yaml
├── sources.yaml
├── LICENSES.md
├── syllabus/
│   ├── objectives.yaml
│   ├── prerequisites.yaml
│   └── units.yaml
├── lessons/
├── labs/                 # 探索课程可无
├── environments/         # 无实验时可无
├── tutor/                # 主线编程课程必需
├── assets/
└── package.lock          # draft validation 可无；pack/import 必需
```

Schema 扩展、第三方插件目录、课程内脚本入口均推迟到核心 Schema 1.0 后。

## 3. 标识符与引用

### 3.1 ID 命名空间

ID 在实体类型内全包唯一，格式为 `^[a-z][a-z0-9-]{1,63}$`。类型包括：`objective`、`unit`、`lesson`、`resource`、`assessment-group`、`assessment-item`、`lab`、`environment`、`rubric`、`tutor-policy`、`visualization`。

### 3.2 Canonical CourseRef

所有跨实体引用只使用：

```text
course://<entity-type>/<id>
```

示例：

```text
course://objective/decomposition
course://unit/u01
course://lesson/u01-l01
course://assessment-group/retrieval-u01-l01
course://assessment-item/q-output-01
course://lab/karel-newspaper
course://environment/python-basic
course://tutor-policy/strict-socratic
```

V1 禁止 `path.yaml#fragment`、JSON Pointer、`../../` 与仅写裸 ID 的混合引用。引用解析只查全包实体索引；找不到、类型不匹配或重复均为 Error。

### 3.3 文件路径

字段名为 `path`、`*_path`、`*_dir` 的值始终相对于**课程包根目录**，不是当前 YAML 文件。使用 `/`，不得含绝对路径、`.`/`..` 段、盘符、UNC、冒号或 NUL。

## 4. 顶层 `course.yaml`

```yaml
schema_version: "1.0"
package:
  id: "stanford.cs106a.python.local"
  version: "0.1.0"
  title: "Programming Methodology"
  description: "本地适配课程"
  maintainers:
    - name: "local-maintainer"
language:
  source: "en"
  tutor: "zh-CN"
  terminology_mode: "bilingual"
source:
  institution: "Stanford University"
  course_name: "CS106A"
  term: "selected-public-version"
  sources_path: "sources.yaml"
  licenses_path: "LICENSES.md"
workload:
  primary:
    supported: true
    trial_sessions: 4
    sessions_per_week: {minimum: 4, recommended: 5}
    session_minutes: {minimum: 45, recommended: 75}
  exploration:
    supported: false
runtime:
  default_environment_ref: "course://environment/python-basic"
policies:
  tutor_policy_ref: "course://tutor-policy/strict-socratic"
content:
  objectives_path: "syllabus/objectives.yaml"
  prerequisites_path: "syllabus/prerequisites.yaml"
  units_path: "syllabus/units.yaml"
completion:
  required_units: "all-core"
  required_core_labs: "all"
  minimum_independent_core_lab_rate: 0.70
  minimum_delayed_retention_rate: 0.75
```

`package.id` 格式为 `^[a-z0-9][a-z0-9.-]{2,63}$`；`package.version` 使用 SemVer。活动 Enrollment 固定 package version、content hash、lock hash、grader version 和 environment digest。

## 5. 来源、许可与外部 URL

`sources.yaml` 的每条来源必须包含：`id`、`type`、`title`、`url`、`accessed_at`、`license.status`。当状态为 `reviewed` 时还必须记录 `reviewed_by`、`reviewed_at`、`evidence` 和 `allowed_use`。

外部 URL 默认必须为 HTTPS。可执行构建输入和自动下载还必须声明：

```yaml
download:
  url: "https://example.org/data.zip"
  sha256: "..."
  allowed_hosts: ["example.org"]
  offline_required: false
```

`unknown`、`restricted`、缺少校验和的自动下载不能进入 Executable；仅作为用户点击的外部链接可以保留 Warning。

## 6. 教学实体

### 6.1 Objectives

目标包含 `id`、双语标题、说明、认知层级、先修关系和是否需要延迟复测。认知层级固定为 `recognize|explain|apply|analyze|design`。

### 6.2 Units

单元包含 `id`、`sequence`、`kind`、预计时间、目标引用、课时引用、实验引用和推进条件。`kind` 为 `core|optional|exploration|recovery`。

### 6.3 Lessons 与 Stages

课时阶段只允许：

```text
resume retrieval instruction practice lab assessment reflection review
```

每个阶段的 `source_ref`、`resource_refs`、`lab_ref` 均使用 CourseRef。完成不能由“页面打开”或“视频播放结束”单独证明。

### 6.4 Assessments

V1 题型：`single_choice|multiple_choice|true_false|short_text|structured_text|code_output|code_fill|file_submission`。答案、量规和反馈不得通过普通内容 API泄漏；AI 评分只保存公开评价理由，不保存模型私有推理。

## 7. 统一条件 DSL

`required_if`、milestone completion 和 progression gate 共用有限 DSL：

```yaml
all_of:
  - predicate: "test_group_passed"
    params: {group: "basic"}
  - predicate: "reflection_submitted"
```

允许组合：`all_of`、`any_of`、`not`。叶节点固定为 `predicate + params`。V1 predicate：

```text
error_occurred
hint_used
forced_unlock_used
large_lab
delayed_review_failed
plan_submitted
test_group_passed
all_required_tests_passed
reflection_submitted
metric_at_least
objective_state_at_least
```

禁止字符串表达式、Python、Jinja、JavaScript 和课程自定义操作符。

## 8. 实验与命令

命令必须为：

```yaml
command:
  executable: "python"
  args: ["-m", "pytest", "-q"]
```

执行器不经过 shell。`executable` 必须属于环境 allowlist。实验声明 workspace、runner、limits、grading、milestones 和 tutor policy；隐藏测试与教师答案只可引用保护区封装。

### 8.1 Glob 语义

- 逻辑匹配大小写敏感，分隔符为 `/`；
- 支持 `*`、`?`、`**`，不支持 brace、extglob 或正则；
- `editable` 与 `readonly` 交集为 Error；
- `ignored` 优先于 snapshot include；
- 隐藏材料和 grader 目录不得匹配 editable/snapshot；
- Windows 上按 Unicode NFC + casefold 检查碰撞。

## 9. 环境、构建和 GPU

```yaml
id: "dl-demo"
runner: "docker"
image:
  dockerfile_path: "environments/dl-demo/Dockerfile"
  context_path: "environments/dl-demo"
  base_images:
    - ref: "docker.io/library/python@sha256:..."
build:
  network: "none"
  remote_inputs: []
runtime:
  network: false
  readonly_rootfs: true
  user: "1000:1000"
gpu:
  mode: "optional"
  runtime: "nvidia"
  device_count: 1
  minimum_vram_mb: 4096
  cpu_fallback:
    supported: true
    expected_minutes: 20
  unavailable_behavior: "use_fallback"
```

`gpu.mode` 为 `none|optional|required`；`unavailable_behavior` 为 `block|use_fallback|skip_optional_stage`。正式包必须锁定基础镜像 digest。Trusted 之前不得构建；Executable 前必须通过 06 安全策略。

## 10. 预注册可视化

```yaml
id: "bfs-state"
capability_id: "algorithm.graph-traversal.v1"
config:
  directed: false
  show_queue: true
data_ref: "course://resource/bfs-example-data"
interaction: "predict-next-step"
```

课程包只能使用平台注册的 `capability_id` 与对应 JSON Schema 配置。V1 首批注册表固定为：

- `algorithm.array-state.v1`
- `algorithm.graph-traversal.v1`
- `python.execution-trace.v1`
- `ml.training-metrics.v1`

不存在的 capability 为 Error；课程包不得携带 JS、React 组件或可执行 HTML。

## 11. Tutor Policy 与 Rubric

Tutor Policy 只声明允许层级、解锁条件和禁止输出；具体执行以 05 文档为准。V1 层级为 `knowledge_recall`、`diagnostic_questions`、`structured_decomposition`，禁止完整代码、完整算法、可执行伪代码、逐行补丁和代写反思。

Rubric 维度固定为 `correctness|completion|code_quality|explanation|independence|reflection|transfer|retention` 的子集；source 为 `deterministic|system|ai_rubric|mixed`。权重和为 1.0，推进门槛使用统一条件 DSL。

## 12. `package.lock` 生命周期与算法

```text
draft → validated → locked → packed → imported
```

- draft validation 可无 lock；
- `lock`、`pack`、`import` 必须通过严格验证；
- imported 内容只读；修改后产生新 package version/content hash。

哈希算法：

1. 拒绝符号链接、重解析点和非普通文件；
2. 路径转 `/`、Unicode NFC，并按 UTF-8 字节升序排列；
3. 对除 `package.lock` 外所有包文件的**原始字节**计算 SHA-256；
4. `content_hash = SHA256(path + NUL + file_sha256 + LF 的有序拼接)`；
5. `package.lock` 保存逐文件摘要、镜像 digest、grader version 和 protected material ID；
6. 将 lock 解析为数据对象，移除 `lock_hash`，按 RFC 8785 JSON Canonicalization Scheme 序列化后计算 `lock_hash`；
7. 导入时同时验证 content hash 与 lock hash。

换行变化会改变原始字节哈希，这是预期行为。Lock 自身不参与 content hash，避免自引用。

## 13. 压缩包与 Windows 安全

导入 Zip 前必须在隔离临时目录执行中央目录预检。V1 默认门槛：

- 压缩包 ≤ 2 GiB；解压后总量 ≤ 8 GiB；文件数 ≤ 50,000；
- 单文件 ≤ 2 GiB；总压缩比和单文件压缩比 ≤ 100:1；
- 禁止嵌套归档自动展开；
- 禁止符号链接、硬链接、junction、reparse point、设备文件；
- 拒绝绝对路径、UNC、盘符、ADS、NUL、`..`、尾随点/空格；
- 拒绝 Windows 保留名 `CON/PRN/AUX/NUL/COM1..9/LPT1..9`；
- Unicode NFC + casefold 后重名即拒绝；
- 规范化相对路径长度默认 ≤ 240 字符；
- 解压时逐项重新检查目标仍位于隔离根目录内。

任一门槛可由平台版本调整，但课程包不能自行放宽。

## 14. 信任与执行授权

信任状态不写入课程包自声明字段，而由本地数据库保存：

```text
Imported → Validated → Trusted → Executable → Active
```

课程包可以声明所需能力，但不能声明自己“可信”。`Trusted` 记录用户、来源、许可、Dockerfile 与远程输入确认；`Executable` 记录安全策略版本、镜像 digest 和 capability 审计。撤销信任后禁止新执行，历史证据仍保留。

## 15. 版本与评分可追溯

活动 Enrollment 不静默升级。以下变化即使语义版本标为 PATCH，也会产生新的 content hash 与 grader version：隐藏测试、量规、推进门槛、环境镜像、教师材料。历史成绩始终绑定原定义哈希。

## 16. 验证级别

- **Error**：结构、引用、路径、哈希、命令、隐藏材料、能力或可计算性错误；不能导入/执行。
- **Warning**：许可未知、外链不可离线、缺少中文导读、目标证据不足；可以导入但不能自动成为 Executable。
- **Info**：可选资源缺失、链接未健康检查等。

语义验证至少覆盖：ID、引用、required 前置图无环、完成条件可达、环境/runner 匹配、glob 冲突、隐藏材料隔离、权重、capability、GPU fallback、lock 和来源许可。

## 17. CLI 最小集

```text
academy course init <dir>
academy course validate <dir> [--strict]
academy course inspect <dir>
academy course lock <dir>
academy course audit-learning <dir> [--required-unit <unit-id>]
academy course pack <dir> --out <file> [--learning-gate]
academy course import <file>
```

`audit-learning` 是内容打包前的真实学习证据链门：对每个要求单元检查目标、提取、教学、练习、反思阶段的顺序和非空可执行证据、确定性评估、延迟复测和核心实验的可执行材料。`pack --learning-gate` 会在生成归档前强制通过该门；不带该选项只表示 Schema/路径/lock 严格校验通过，不代表课程可以用于真实学习。

AI 生成课程包初稿属于制作辅助能力，不是 V1 运行时 P0，也不阻塞开发。V1 CLI 只需提供模板、验证、锁定和打包。

## 18. 机器契约与测试

```text
packages/course-schema/
├── schema/1.0/*.schema.json
├── fixtures/valid/
├── fixtures/invalid/
└── tests/
```

必须测试：最小探索包、CS106A 单元、Notebook、GPU 可选回退、预注册可视化、引用错误、Zip Slip、大小写碰撞、炸弹、lock 漂移、隐藏材料进入工作区、未知 capability 和命令注入。

## 19. V1.1 验收

- 引用只存在一种规范；
- draft 与 import 的 lock 要求不冲突；
- 压缩包与 Windows 安全规则可自动测试；
- Validated 不等于 Executable；
- 可视化与 GPU 可表达但不允许任意插件；
- JSON Schema、Pydantic、示例包和文档枚举通过契约测试；
- 活动课程版本和评分上下文可固定。

本版关闭 `REV-SCHEMA-001` 至 `REV-SCHEMA-006`。隐藏材料加密封装细节由 06 文档规定。

## 20. 当前 U0 真实学习纵向切片

2026-07-31 的实现已把 `courses/cs106a-local-sample` 更新为 `0.2.0` 可试学候选，并把课程包定义接入实际学习与实验流程：

- 只有 `Executable|Active` 包会发布课时、资源、测验组、测验题、实验和有序学习任务索引；
- 课时按 `retrieval → instruction → practice → reflection` 推进，每阶段必须留下独立作答或满足必做测验门槛；最终反思至少 40 个字符；
- `single_choice`、`multiple_choice` 和 `true_false` 使用课程包定义做确定性判定；开放文本只判定是否提交了足够证据，不把长度伪装成知识正确性；
- 普通 API 只返回可展示的题干、选项和反馈，不返回正确选项字段；课程资源按安全文本展示，外链只作为链接索引；
- 每个已发布实体和学习任务都固定 `definition_hash`，完成课时后按包内声明安排延迟复测；
- 课程包实验只复制 starter 到工作区，测试文件在运行时进入核心私有 staging；正式通过后写掌握证据并完成对应学习任务。

该切片只证明 U0 单课时和环境微实验能够形成真实的“提取—教学—练习—反思—实验—复测”链。它不代表正式 U0—U9 已完成，也不替代项目所有者真实试学、protected bundle lease 或四周使用证据。
