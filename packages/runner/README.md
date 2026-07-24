# Runner

`academy_core.runner` 生成受限 Docker 参数列表并检查 daemon/策略；`academy_core.worker_probe` 提供可取消、可对账的容器 Job 生命周期；`academy_core.labs` 已接入 M4 `PythonProjectRunner` 纵向切片。

当前切片只执行内置、无第三方教材正文的 U2 网格练习。评分固定不可变 snapshot，容器默认断网、非特权、非 root、无 Docker socket，并限制 CPU、内存、PID、临时空间、输出和超时。普通 API 只返回公开用例或匿名隐藏用例结果。

NotebookRunner、课程包自定义环境、protected bundle lease 和完整 rubric 仍未实现，不能把当前切片描述为完整 Runner 平台。
