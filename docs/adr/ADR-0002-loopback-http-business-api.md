# ADR-0002：普通业务通信采用受认证的 loopback HTTP

- 状态：accepted
- 日期：2026-07-17
- 决策者：项目所有者
- 影响文档：技术架构、本地 API、安全测试
- 替代：HTTP 与原生 IPC 并列的开放状态

## 背景

教学核心需要 REST、OpenAPI、流式任务事件和可调试的契约。全部改用命名管道或自定义 IPC 会增加 Python、Rust 双端实现和契约生成成本。

## 决策

React WebView 与 Python Sidecar 的普通学习业务使用 `127.0.0.1` 随机端口 HTTP。每次启动生成独立 UI Bearer Token，只存于内存。服务不绑定 `0.0.0.0`，不使用 Cookie，不把启动令牌放入 URL。

## 安全边界

- UI Token 只代表普通业务客户端，不代表 Tauri 核心；
- 高权限桌面能力不进入普通 HTTP API；
- Sidecar 另设仅供 Tauri 核心使用的内部凭据；
- Host、Origin、CORS、日志脱敏和速率限制必须启用。

## 选择理由

- FastAPI/OpenAPI 可作为接口单一来源；
- 易于实现幂等、乐观锁和流式读取；
- V1 单用户本地场景不需要分布式服务。

## 验证方式

验证伪造 Origin、错误 Host、无令牌、令牌重放到下一次启动、端口扫描和普通 UI 调用内部桥接口均被拒绝。

## 回滚条件

若 M0 发现 loopback 暴露无法达到威胁模型要求，再评估 Windows 命名管道；不在没有证据时提前承担双协议成本。
