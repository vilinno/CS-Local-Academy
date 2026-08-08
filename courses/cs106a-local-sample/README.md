# CS106A U0 真实试学候选

这个目录包含一个可锁定、可打包、可由桌面应用实际推进的 U0 主线课程包。当前覆盖一个完整课时和一个微型环境实验，目的是验证真实学习纵向切片，不代表 U0—U9 已完成。

## 当前学习流程

学习者需要依次完成：

1. 不查资料写下环境与学习证据的先验判断；
2. 阅读本地独立编写的中文导读；
3. 完成一组包含确定性概念题和开放解释题的练习；
4. 提交阶段复盘，进入课程包登记的 Python 环境实验；
5. 在核心托管工作区修改 `diagnose.py`，使用不可变快照运行公开测试；
6. 正式测试通过后留下实验复盘，并在两天后完成无旧答案复测。

页面打开、文本停留或直接点击“完成”都不能跳过阶段证据。

## 课程边界

- Stanford 资源只保存链接和元数据；
- 中文导读、练习、starter 与公开测试均为本地独立编写；
- starter 有意不能通过公开测试；
- 教师答案和隐藏测试不进入课程包；
- 导入成功只代表结构和锁文件有效，仍需独立完成信任与执行授权；
- 当前 U0 只有公开测试，完整课程核心实验仍需 protected bundle 与隐藏边界用例；
- U0 尚未经过项目所有者真实试学，状态仍是候选而不是已验证单元。

## 本地验证

```powershell
python scripts/course_cli.py validate courses/cs106a-local-sample
python scripts/course_cli.py lock courses/cs106a-local-sample
python scripts/course_cli.py validate courses/cs106a-local-sample --strict
python scripts/course_cli.py pack courses/cs106a-local-sample --out dist/cs106a-u0-sample-0.2.0.academy-course
python scripts/docker_course_u0_harness.py
```

任何文件变化后必须重新执行 `lock`，不得手工修改 `package.lock`。

打包后可在桌面应用的“课程”页选择“选择并导入”。系统通过一次性文件句柄读取归档，校验成功后只登记为 `Validated`；必须由项目所有者显式核对来源、许可、Dockerfile 和远程输入，再由教学核心完成执行策略审计。
