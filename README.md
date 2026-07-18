# CS Academy Local

CS Academy Local 是面向单个用户的本地常驻计算机科学学习系统。当前仓库处于 M0 技术风险验证阶段，正式文档仍为 `conditionally_approved`，不得将当前状态描述为 V1 Candidate 或 V1 Validated。

## 当前实现范围

- Tauri 2 + React/TypeScript/Vite 桌面骨架；
- Python 3.12 + FastAPI Sidecar；
- UI/Core 双 Token 与 `/healthz`；
- OpenAPI 到 TypeScript 的本地生成链；
- SQLite 版本门与 Alembic 首个迁移；
- M0 安全、任务、课程包和隐私快照验证 harness。

完整产品范围、架构边界和开发顺序以 `AGENTS.md`、`HANDOVER.md` 和 `docs/` 当前规范为准。

## 本地检查

```powershell
python -m pytest
python scripts/generate_contracts.py
npm run typecheck --workspace apps/desktop
```

Docker 相关用例要求 Docker Desktop daemon 已启动；缺少 daemon 时只能运行非 Docker 检查，并在交接记录中标记阻塞。
