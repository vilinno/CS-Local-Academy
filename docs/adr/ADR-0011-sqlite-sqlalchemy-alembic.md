# ADR-0011：持久化采用 SQLite、SQLAlchemy 与 Alembic

- 状态：accepted
- 日期：2026-07-17
- 决策者：项目所有者
- 影响文档：技术架构、数据库、打包与迁移
- 替代：ORM 与迁移工具仍为开放问题的旧表述

## 决策

V1 使用 SQLite、SQLAlchemy 2.x typed declarative 和 Alembic。只有 Python 教学核心拥有数据库写入权；Worker、Tauri、WebView 和 Docker 容器不得直接写库。

若启用 WAL，打包产物必须使用 SQLite `>= 3.51.3`，或官方修复回移版本 `3.50.7`、`3.44.6`。启动时检测实际 `sqlite3.sqlite_version`，不满足时降级为 rollback journal 并记录诊断。

## 实施要求

- 禁止用运行时 `create_all` 代替迁移；
- 升级前生成一致性备份；
- 迁移失败阻止 API ready；
- 数据库不可放置于网络文件系统；
- 备份不得只复制处于活动 WAL 状态的主数据库文件。

## 验证方式

打包产物运行版本门槛测试、迁移回滚测试、进程中断测试、备份恢复测试和外键一致性检查。
