# ADR-0003：桌面高权限能力使用独立 Tauri Command Surface

- 状态：accepted
- 日期：2026-07-17
- 决策者：项目所有者
- 影响文档：技术架构、本地 API、隐私、安全存储
- 替代：WebView 与 Tauri 主进程共享同一 Bearer Token 的旧设计

## 背景

文件选择、凭据存储、打开外部程序、系统通知和 Sidecar 退出具有桌面权限。普通 WebView Bearer Token 无法证明调用者是 Tauri 核心，也不能限制任意路径和任意程序。

## 决策

建立最小、受 Tauri capabilities 与 scopes 约束的命令面。WebView 只可请求窄化意图，不能传任意可执行文件、任意路径或系统命令。Tauri 核心与 Sidecar 使用不暴露给 WebView 的独立 Core Token 进行内部协调。

V1 命令面仅包括：

- 交互式选择课程包、教材和导出位置；
- 保存、删除 Provider 凭据；
- 为单个 AI Job 注入短期凭据租约；
- 打开由 Sidecar 注册的工作区；
- 创建系统通知；
- 控制窗口、托盘和应用退出；
- 查询 WebView2、VS Code 和 Docker 的桌面可用性。

## 实施要求

- 每个命令使用显式 allowlist、参数 Schema 和审计事件；
- 路径通过不透明 handle 传递，不向 WebView 返回绝对路径；
- 打开编辑器只能使用固定程序与已登记 workspace ID；
- Provider 密钥只在 Tauri 与指定 AI Job 的 Sidecar 内存中短期存在；
- `/api/v1` 不提供 shutdown、凭据读取或任意 opener 接口。

## 风险

主 WebView 若被攻破，仍可能调用其被授权的窄化命令。因此命令必须保持最小能力，敏感动作需要用户手势、范围检查和必要确认；capability 不能替代命令内部校验。

## 验证方式

恶意课程 Markdown、Notebook 输出和普通前端脚本无法读取密钥、打开任意程序、选择任意文件后静默上传或终止 Sidecar。
