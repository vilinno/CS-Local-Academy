# ADR-0009：课程与模型富内容默认不可信

- 状态：accepted
- 日期：2026-07-16
- 决策者：项目所有者
- 影响文档：PRD、技术架构、API

## 决策

课程 Markdown、Notebook HTML、SVG、Mermaid、PDF 和模型 HTML 默认不可信。必须清洗、使用严格 CSP，并与 Tauri capability 隔离。外部网页默认在系统浏览器打开。

## 验证

恶意 Markdown、SVG 和 Notebook 输出不能执行脚本或调用桌面命令。
