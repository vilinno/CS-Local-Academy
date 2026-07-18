# ADR-0010：长任务事件采用带认证头的 fetch 流

- 状态：accepted
- 日期：2026-07-17
- 决策者：项目所有者
- 影响文档：技术架构、本地 API、数据库、前端客户端
- 替代：原生 EventSource 与 Bearer Header 并用的不可实现设计

## 背景

标准 `EventSource` 构造器只接受 URL 与 `withCredentials`，不能设置自定义 `Authorization` Header；启动 Bearer Token 又禁止出现在 URL。

## 决策

前端使用 `fetch()` 发起 `Accept: text/event-stream` 请求，并在 Header 中携带 UI Bearer Token。客户端自行解析 SSE 帧、维护事件序号、退避重连，并通过 `Last-Event-ID` Header 续传。

## 实施要求

- 每个 Job 的事件序号单调递增并持久化；
- 断线后先查询 Job 当前状态，再从最后序号续传；
- 事件至少保留 24 小时或直到 Job 归档；
- 取消使用独立 REST 命令，不通过事件流反向发送；
- 启动 Token、Core Token 均不得出现在事件 URL。

## 备选方案

短期、一次性、限定 Job 的流令牌可作为浏览器兼容降级，但 V1 默认不采用。

## 验证方式

验证断线重连、事件去重、事件缺口、完成后重连、应用重启后的 interrupted 状态和无认证请求拒绝。
