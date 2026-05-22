# feature-plan

> 封存状态：本 skill 已封存，不建议继续用于新的完整需求分析任务。保留本目录仅用于历史产物查看、数据契约参考和问题复盘。

`feature-plan` 用于把策划需求文档解析成一份可审查、可重建的功能实现报告。

它不是任务排期工具，也不是从文档里抽关键词的脚本工具。它的核心目标是让用户在开发前看懂：AI 准备把一个完整功能拆成哪些可实现的功能点，每个功能点会怎样落地，哪些内容需要用户确认。

## 为什么封存

完整功能测试证明，该流程在全量需求分析场景下成本不可控：

- Token 消耗极高：`J-结婚 (1).docx` 的完整测试中，仅执行到部分功能块 planner 阶段，单次会话已消耗 5h 限额约 70% Token。
- 耗时过长：全量功能点合并曾耗时约 45 分钟；重新执行后合并阶段仍约 12 分钟，后续功能块 planner 还会继续放大耗时。
- 主 session 调度成本过高：每个功能点都需要主 session 逐个派发、等待、接收、推进队列，导致上下文快速膨胀。
- 输出进度难读：即使压缩汇报，长时间 planner 阶段仍需要额外心跳和状态汇总，否则用户很难判断是否卡死。
- 工具链噪声明显：PowerShell 编码显示、临时脚本路径、validator 阶段状态和 sub-agent 报错重试都会增加排查成本。

结论：本 skill 的设计更适合作为实验性原型，不适合作为后续完整需求分析主流程。后续应转用新的需求分析方案，重点解决批处理调度、上下文隔离、可恢复执行和低 Token 状态同步。

## 核心概念

### 需求点

需求点是从策划文档中读到的单条直接需求。

需求点必须忠于原文，只记录文档明确表达的要求，不把 AI 推测、项目实现方案或后续拆解结果混进去。

示例：

- “用户点击入口按钮后打开目标界面”
- “提交时间不能早于当前服务器时间”
- “缺少必填材料时不允许提交”

### 功能点

功能点是一个变量、一个功能逻辑或一个界面行为的最小实现单元。

功能点由一个或多个需求点合并而来。合并标准不是文本相似度，而是它们是否属于同一个变量、同一个状态变化、同一段功能逻辑或同一个用户操作结果。

每个功能点必须存储为独立文件，拥有稳定 ID、来源需求、用户可读说明、预期详细实现、待确认项和变更记录。这样后续需求变更时，可以直接增删查改对应功能点，而不是重新丢失上下文。

### 功能块

功能块是多个功能点组合成的功能划分。

功能块面向用户审查，不面向代码目录或文档标题。它通常对应一个界面、一个业务流程、一个系统能力，或一组强相关的配置、协议、状态逻辑。

## 标准流程

1. Agent 读取策划文档，提取全部需求点。
2. Agent 合并需求点，形成最小可实现的功能点。
3. Agent 把功能点写入文件，保证稳定 ID、可追踪来源和可重建内容。
4. Agent 按业务语义划分功能块，并把功能点填入对应功能块。
5. Agent 生成面向用户审查的 HTML 报告。
6. Agent 运行 `python -m feature_plan_tools.validator <output-dir>` 做固定质量门禁。
7. 用户已明确授权使用 sub-agent；在交付 HTML 前，默认使用 sub-agent 模拟用户审查报告可读性。
8. 如果审查不通过，按审查意见修改 HTML，再重新审查或向用户报告无法通过的原因。

## 输出位置

所有 `feature-plan` 产物默认写入当前 ny-harness 仓库的 `output/feature-plan-<case>/`。

当 ny-harness 通过符号链接挂在项目内时，例如：

```text
C:/NuoYaIdle/Client/AI/skills/ny-harness -> E:/Data/Project/ny-harness
```

报告应写入：

```text
C:/NuoYaIdle/Client/AI/skills/ny-harness/output/feature-plan-<case>/
```

不要写入被分析项目根目录的 `output/`，例如 `C:/NuoYaIdle/Client/output/`。

## 产物目标

一次 `feature-plan` 输出应至少包含：

- `feature_plan.meta.json`：报告元信息、来源、版本、生成时间和审查状态。
- `requirement_points.json`：需求点索引。
- `feature_points/*.json`：每个功能点一个文件。
- `feature_point_index.json`：功能点索引，便于查找和重建。
- `feature_blocks.json`：功能块和功能点归属。
- `reviews/report.html`：用户审查页面。
- `reviews/review-notes.md`：sub-agent 审查结论、修改记录或未通过原因。

## 工具脚本

`skills/feature-plan/src/feature_plan_tools/` 提供通用脚手架，避免每次临场写一次性生成器。

- `$env:PYTHONPATH='skills/feature-plan/src'; python -m feature_plan_tools.split_site <output-dir>`：把当前数据契约下的功能点、功能块和实现草案渲染为 `reviews/site/` 拆页 HTML。
- `$env:PYTHONPATH='skills/feature-plan/src'; python -m feature_plan_tools.validator <output-dir>`：检查核心文件、artifact 引用、自依赖、依赖原因、步骤细节、公开 HTML 内部内容和编码问题。
- `$env:PYTHONPATH='skills/feature-plan/src'; python -m feature_plan_tools.comments install-assets <output-dir>`：给 `reviews/site/` 安装选中文本评论插件。
- `$env:PYTHONPATH='skills/feature-plan/src'; python -m feature_plan_tools.comments accept <output-dir> <review-comments.json>`：把浏览器导出的评论登记为接纳输入，生成 `reviews/accepted-comments.json` 和 `requested_change_manifest.json` 骨架。
- `$env:PYTHONPATH='skills/feature-plan/src'; python -m feature_plan_tools.comments clear <output-dir>`：重建并通过校验后，写入评论清空标记。
- `$env:PYTHONPATH='skills/feature-plan/src'; python -m feature_plan_tools.run_temp_script <script.py>`：通过临时文件执行较长 Python 脚本，避免 Windows 命令行长度限制。

这些脚本只处理格式稳定性、固定页面渲染和审查输入管理。需求理解、功能点合并、依赖原因和实现草案仍必须由 agent 完成。

新增执行约束：

- 功能块划分后使用 `python -m feature_plan_tools.planner_state init <output-dir> --max-active-blocks 3` 初始化功能块 planner 队列。
- 主 session 同时只保留 3-4 个功能块 planner sub-agent。
- 每个 planner sub-agent 一次只处理一个功能点，完成后主 session 再派发同功能块下一个功能点。
- 功能块完成后关闭对应 planner sub-agent。
- 执行 PowerShell 命令时遵守 `references/windows-execution.md`，不要用 PowerShell 解析大型 JSON 或内联长 Python。
- 最终 HTML 交付前必须运行 review sub-agent；不能启动时标记 `blocked-no-subagent` 并停止交付。

## HTML 评论闭环

报告页可以启用评论能力：用户选中文本后点击“评论”，写入意见并导出 `review-comments.json`。接纳意见时，agent 读取导出的评论，判断影响哪些需求点和功能点，更新对应 JSON，重建报告并清空评论。

评论不能由脚本直接替换页面文字或需求语义；脚本只负责把评论保存成可追踪输入。

## 交付物边界

`feature-plan` 的“审查报告”只能指功能实现审查报告，不是需求文档质量审查报告。

必须交付的是：

- 需求点、功能点、功能块、依赖图和 artifact registry。
- 面向用户的 HTML 功能实现审查页。
- 每个功能点的函数级实现草案。
- sub-agent 质量门禁记录。

禁止把以下内容当成最终交付：

- 只有 P0/P1/P2 问题列表的需求评审报告。
- 只有 docx、md 或纯文本总结，没有功能点 JSON 和 HTML 站点。
- 把 sub-agent 的审查意见、失败原因或风险列表渲染成最终 HTML。
- 把“暂不建议进入开发排期”“需求存在阻塞问题”作为 feature-plan 的主要结论。

如果需求文档本身存在矛盾，应把矛盾写入对应功能点的 `confirmation_needed`、`risk_notes` 或“待确认项”，同时仍然完成需求点提取、功能点合并和实现草案。只有在文档完全无法判断功能范围时，才停止生成，并明确说明缺少哪些输入。

## 关键原则

- 语义理解必须由 agent 完成，不能用关键词脚本代替。
- Skill 只沉淀通用流程、通用数据结构和通用审查标准，不写入任何具体功能规则。
- 用户可以要求改变生成产物，但具体功能内容只能写入本次输出目录，不能写回 skill。
- sub-agent 审查是已授权的默认质量门禁，不需要每次生成报告前重复请求授权。
- HTML 报告的第一目标是可读性。页面应简短、明确、易懂，避免超长滚动列表。
- 所有程序字段、协议名、配置名、变量名或文件职责都必须有中文解释。
- 面向用户的报告不能暴露 agent 内部推理、prompt、审查 prompt、模型自评或“AI 看给自己”的内容。
