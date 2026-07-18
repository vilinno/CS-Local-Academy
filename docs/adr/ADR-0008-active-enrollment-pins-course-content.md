# ADR-0008：活动课程固定课程包内容哈希

- 状态：accepted
- 日期：2026-07-16
- 决策者：项目所有者
- 影响文档：PRD、Schema、数据库、API

## 决策

Enrollment 激活时固定 package ID、version、content hash、lock hash、grader version 和 environment digest。新版本不得静默替换。

## 验证

导入课程新版本后，旧 enrollment 的实验和历史评分仍使用原版本。
