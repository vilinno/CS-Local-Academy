# CS Academy Local

CS Academy Local 是面向单个用户的本地常驻计算机科学学习系统。当前文档包已批准，M0 技术风险门已通过；仓库包含 M1—M3 本地学习闭环和 M4 Python 实验纵向切片。当前仍是开发版，不得描述为 V1 Candidate 或 V1 Validated。

## 当前实现范围

- Tauri 2 + React/TypeScript/Vite 桌面骨架；
- Python 3.12 + FastAPI Sidecar；
- UI/Core 双 Token 与 `/healthz`；
- OpenAPI 到 TypeScript 的本地生成链；
- SQLite 版本门与 Alembic 首个迁移；
- M0 安全、任务、课程包和隐私快照验证 harness；
- 今日学习、主线约束、会话恢复、快速问题和延迟复测；
- 核心托管实验工作区、不可变快照、受限 Docker Runner、公开/隐藏测试和评分证据；
- 严格私教的不可变发送清单、本地安全降级与泄漏检查；
- 核心证据备份、逐文件 manifest 和隔离恢复验证。

完整产品范围、架构边界和开发顺序以 `AGENTS.md`、`HANDOVER.md` 和 `docs/` 当前规范为准。

## 本地检查

```powershell
python -m pytest
python scripts/generate_contracts.py
python scripts/docker_lab_m4_harness.py
npm run typecheck --workspace apps/desktop
```

Docker 相关用例要求 Docker Desktop daemon 已启动；缺少 daemon 时实验功能会报告环境阻塞，非实验学习、私教安全降级和备份仍可使用。
