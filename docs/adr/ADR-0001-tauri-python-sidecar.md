# ADR-0001：桌面应用采用 Tauri 2 与 Python Sidecar

- 状态：accepted
- 日期：2026-07-17
- 决策者：项目所有者
- 影响文档：PRD、技术架构、本地 API、开发任务分解
- 替代：旧文档中尚未冻结的桌面进程方案

## 背景

产品需要 Windows 常驻、托盘、通知、开机启动和受控本机能力，同时教学计划、课程包、Notebook、AI 与评分生态主要位于 Python。

## 决策

桌面外壳采用 Tauri 2；教学核心采用 Python 3.12 Sidecar。Rust 负责桌面生命周期和最小系统能力，Python 负责全部教学业务。实验与评分任务由 Python 核心启动独立 Worker，不在 API 进程内直接执行。

## 选择理由

- 避免同时维护 Node 后端和 Python 后端；
- 保留 Web 前端的交互与可视化生态；
- 将桌面系统权限与教学业务分离；
- 空闲时不运行 Docker 容器和本地模型。

## 负面影响与风险

- 需要定义 Tauri、WebView、Sidecar 和 Worker 四者之间的能力边界；
- Sidecar 打包、崩溃恢复和中文路径需要专门验证；
- Rust 与 Python 之间存在版本兼容契约。

## 实施要求

- Sidecar 使用目录式打包；
- ready 握手必须包含 API major、进程 ID 和随机端口；
- Tauri 负责 Sidecar 优雅停止与异常回收；
- Worker 必须可取消、可对账、可清理。

## 验证方式

在 Windows 11 上验证开机启动、托盘驻留、Sidecar 启停、崩溃重启、中文与空格路径、安装包升级和异常退出清理。

## 回滚条件

若 M0 证明 Sidecar 打包或桌面生命周期无法稳定满足验收，重新评估 PySide 桌面方案；不直接改为 Electron。
