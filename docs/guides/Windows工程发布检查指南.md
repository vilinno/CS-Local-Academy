# Windows 工程发布检查指南

## 1. 目的

本指南用于重复构建并验证 Windows 工程发布链。通过只表示安装产物和自动化工程门可用，不表示 `V1 Candidate` 或 `V1 Validated`。

## 2. 前置环境

- Windows 11；
- Rust/Tauri、Node、Python 3.12；
- 已安装项目依赖；
- 构建依赖：`python -m pip install -e ".[build]"`。

PyInstaller 仅用于把既定 Python Sidecar 生成目录式产物。选择它是因为 ADR-0001 要求 onedir Sidecar；继续依赖仓库源码和系统 Python 无法形成可独立安装产物。它扩大了构建时依赖面，但不增加运行时网络权限。删除成本为移除 build extra、三个发布脚本、Tauri resource 配置和打包路径回退；源码开发回退仍保留。

## 3. 完整工程检查

```powershell
powershell -ExecutionPolicy Bypass -File scripts\windows_candidate.ps1
```

脚本依次执行：

1. 全量 Python 测试与 OpenAPI/TypeScript 生成；
2. React typecheck 和 production build；
3. Rust fmt/check/test；
4. PyInstaller onedir Sidecar 构建和运行指标采集；
5. Tauri release 与 current-user NSIS 构建；
6. 唯一临时目录静默安装、同版本升级、启动/退出、Sidecar 清理和卸载。

脚本不会启动、安装或修改 Docker Desktop，也不会执行关机命令。

## 4. 分步命令

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_sidecar.ps1
powershell -ExecutionPolicy Bypass -File scripts\measure_sidecar.ps1
npm run tauri:build --workspace apps/desktop
powershell -ExecutionPolicy Bypass -File scripts\windows_installer_smoke.ps1
```

安装冒烟使用 `%TEMP%\CSAcademyCandidate-<随机ID>`，先验证父目录确为系统临时目录。测试数据位于该安装目录下；卸载后不接触正式 `%LOCALAPPDATA%\CS Academy Local\data`。

跨版本 migration 验证必须保留上一版本的真实安装包，并执行：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\windows_cross_version_upgrade.ps1 `
  -PreviousInstaller <0007安装包路径> `
  -CurrentInstaller <0008安装包路径> `
  -ExpectedPreviousRevision 0007_course_learning_delivery `
  -ExpectedCurrentRevision 0008_local_materials_notes
```

脚本拒绝相同路径或相同 SHA-256 的两个产物；在两个独立随机临时目录中完成旧版启动、新版覆盖安装、Alembic 跨版本迁移、SQLite integrity/foreign key、核心 profile 计数、外部数据标记保留、进程生命周期和卸载验证。它不会读写正式用户数据。

## 5. 结果口径

必须分别记录：

- 自动测试数量与失败数；
- OpenAPI 路径和 Schema 数量；
- Sidecar ready 时间、工作集、SQLite 版本和 journal mode；
- NSIS 路径；
- 安装、同版本升级、Sidecar 生命周期和卸载结果；
- 有旧产物时，跨版本安装包 SHA-256、迁移前后 revision、数据与完整性结果；
- 尚未完成的真实使用、课程内容、Notebook、真实 Provider 与安全专项。
