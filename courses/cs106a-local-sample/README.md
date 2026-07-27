# CS106A U0 真实课程包样例

这个目录展示一个可锁定、可打包的最小主线课程包。样例只覆盖 U0 的一个课时和一个微型环境实验，目的是先验证制作方法，不代表 U0—U9 已完成。

## 样例边界

- Stanford 资源只保存链接和元数据；
- 中文导读、练习、starter 与公开测试均为本地独立编写；
- starter 有意不能通过公开测试；
- 教师答案和隐藏测试不进入课程包；
- 导入成功只代表结构和锁文件有效，不代表已经获得信任或执行授权。

## 本地验证

```powershell
python scripts/course_cli.py validate courses/cs106a-local-sample
python scripts/course_cli.py lock courses/cs106a-local-sample
python scripts/course_cli.py validate courses/cs106a-local-sample --strict
python scripts/course_cli.py pack courses/cs106a-local-sample --out dist/cs106a-u0-sample-0.1.0.academy-course
```

任何文件变化后必须重新执行 `lock`，不得手工修改 `package.lock`。

打包后可在桌面应用的“课程”页选择“选择并导入”。系统通过一次性文件句柄读取归档，校验成功后只登记为 `Validated`；本样例尚不能自动进入 `Trusted` 或 `Executable`。
