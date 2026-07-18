# ADR-0006：不可信课程包采用四阶段信任生命周期

- 状态：accepted
- 日期：2026-07-16
- 决策者：项目所有者
- 影响文档：PRD、技术架构、Schema、数据库、API、实验安全

## 决策

课程包状态：

Imported → Validated → Trusted → Executable → Active

结构验证不能等同于允许执行。未达到 Executable 不得构建 Dockerfile、运行评分器或加载交互能力。

## 验证

导入一个结构合法但未信任的课程包，执行接口必须拒绝。
