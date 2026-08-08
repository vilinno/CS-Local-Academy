# 课程包 Schema M0

`schema/1.0/course.schema.json` 是课程包机器契约的单一来源。M0 只验证最小 fixture、路径/压缩包安全和信任生命周期，不制作完整 CS106A 内容。

正式课程包在锁定和打包前还必须通过真实学习证据链审计：

```text
python scripts/course_cli.py audit-learning <dir>
python scripts/course_cli.py pack <dir> --out <file> --learning-gate
```

审计要求每个 `completion.required_units` 单元具备目标、`retrieval → instruction → practice → reflection` 阶段；提取、教学和反思阶段必须引用非空真实资源，练习阶段必须有可执行练习；同时还要有确定性练习、反思材料、延迟复测，以及核心单元的可执行实验（starter、可见测试、受限 runner 和资源限制）。审计不能替代项目所有者真实试学，也不声称内容教学效果已通过。
