# CS Academy Local 课程包制作操作手册（MVP）

> document_id：AUTHORING-001  
> version：0.1.0  
> status：approved
> owner：项目所有者  
> reviewers：开发前一致性自审（2026-07-17）  
> approved_at：2026-07-24
> upstream_versions：SCHEMA-001 v1.1.0；COURSE-ADAPT-001 v1.0.0  
> last_reviewed_at：2026-07-24

## 1. 适用范围

本手册用于制作第一个可试学课程包。先完成一个单元、一个课时和一个实验；验证通过后再复制结构扩展，避免一次整理整门课程。

## 2. 建立目录

在仓库执行：

```text
academy course init courses/cs106a-local
```

预期目录：

```text
course.yaml
sources.yaml
LICENSES.md
syllabus/{objectives,prerequisites,units}.yaml
lessons/u00/l01/
labs/grid-cleaner/
environments/python-basic/
tutor/policy.yaml
assets/
```

## 3. 调查来源

只从课程官方主页开始。对每个资源记录：标题、URL、机构、访问日期、许可状态、是否下载、文件 SHA-256、允许用途。

判断顺序：

1. 页面是否明确开放许可证；
2. 若没有，使用 `link_only`；
3. 用户合法下载但不可分发的文件使用 `user_supplied`；
4. 不确定时不得放入可分发包；
5. 不下载解答、学生代码和受登录保护内容。

## 4. 先写学习目标

每个目标使用可观察动词，例如“解释循环条件”“为函数写前后置条件”“在新输入上应用分解”。不要写“理解 Python”。

目标最小字段：ID、双语标题、认知层级、是否推进必需、是否延迟复测。再在 prerequisites 中只添加真正需要的 required 边。

## 5. 写一个单元和课时

单元控制在一个主题，课时按以下最小流程：

```text
resume（可选）
retrieval
instruction
practice
lab
reflection（按条件）
```

资源引用使用 `course://...`，文件路径始终从包根开始。禁止 `../../`、裸 ID 和 `file.yaml#fragment`。

## 6. 编写导读与练习

- 原课程英文内容只保存链接和定位；
- 中文导读用自己的话写，保留英文术语；
- 每个主要目标至少有一个提取题和一个应用证据；
- 不把示例代码直接改名后当作新题；
- AI 生成初稿必须人工核对事实、答案、许可和难度。

## 7. 制作实验

### 7.1 Starter

只放学生需要编辑或只读的文件。教师答案、隐藏测试、评分器不得进入 starter。

### 7.2 测试

- visible：基础、接口与至少一个边界；
- hidden：防硬编码、其他尺寸/空输入/异常边界；
- 每个测试关联学习目标；
- 公开失败消息说明现象，不泄漏隐藏输入和期望值；
- 先人工运行 starter 应失败、参考实现应通过、两个常见错误实现应被抓住。

### 7.3 量规

正确性由确定性测试；解释、独立性、迁移和保持单独记录。不要让 AI 覆盖测试结论。

## 8. 环境

Dockerfile 放在最小 context。基础镜像使用 digest；依赖使用 lock；构建默认断网。命令写 executable + args，不写 shell 字符串。为 CPU、内存、PID、超时和输出设置实际小上限。

## 9. AI 政策

为实验列出允许概念，不写解题步骤。层级固定为知识唤醒、诊断问题、结构化分解。用测试问题验证 AI 不会给完整代码。

## 10. 保护教师材料

明文教师材料只存在于 authoring 目录且不进入包。执行：

```text
academy course protect courses/cs106a-local --teacher-source authoring/teacher
```

CLI 生成加密 bundle、注册本机密钥并可选导出恢复密钥。恢复密钥单独离线保存，不提交仓库。

## 11. 验证与锁定

```text
academy course validate courses/cs106a-local --strict
academy course inspect courses/cs106a-local
academy course lock courses/cs106a-local
academy course audit-learning courses/cs106a-local
academy course pack courses/cs106a-local --out dist/cs106a-local.academy-course --learning-gate
```

任何内容变化后重新 validate/lock/audit-learning。不要手改 `package.lock`。审计失败时不得通过删掉练习、实验或复测字段来“放宽”门槛；应补齐真实学习证据。

## 12. 试学检查

用全新用户状态完成：导入 → trust → execution authorization → Trial → 教学 → 实验 → 提示 → 评分 → 复盘 → 延迟复测。记录：实际时长、卡点、无效提示、测试误判、缺少材料和环境问题。

只有试学通过后才扩展下一单元。

## 13. 发布前清单

- [ ] 无授权不明文件进入包；
- [ ] 无教师答案/隐藏测试明文；
- [ ] 引用和 lock 有效；
- [ ] starter 失败、参考实现通过、常见错误被捕获；
- [ ] 无任意 shell/脚本插件；
- [ ] 目标有练习、实验或评价证据；
- [ ] AI 只提示知识和诊断问题；
- [ ] CPU 无 GPU 环境有明确行为；
- [ ] README 说明来源、许可和本地用途。

## 14. 遇到不确定项

许可不确定：只链接。测试不确定：先公开并人工复核，不放入 hidden。难度不确定：先做 micro lab。环境过重：改为用户预下载数据或缩小样本。不要用“以后支持任意课程”迫使当前包加入自定义插件。
