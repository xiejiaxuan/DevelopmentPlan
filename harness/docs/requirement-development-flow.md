# 新需求开发流程

本文描述 ny-harness 从输入新需求到进入具体开发任务之间的标准流转。正式接入项目时，三套核心 skill 的职责边界如下：

- `task-manager`：任务持久化、subTask 顺序和状态控制、权限控制、分组、进度导出、调起 executor、写回执行结果。
- `requirement-map`：需求分析、原文保留、粗粒度分块、单 block 细粒度分析、HTML 审查报告生成、待确认点询问、候选 subTask 列表生成。
- `task-executor`：接收已批准开发任务包，使用 sub-agent 执行开发，并在全部开发完成后做整体检视。

## 总流程

大型需求文档：

```text
task-manager 创建 Task
  -> 默认进入 requirement-review
  -> requirement-map 粗粒度分块
  -> 生成 HTML 总览报告
  -> 写入基础 block group 和 requirement-detail 入口
  -> 用户审核粗粒度划分
  -> 单 block 细粒度分析
  -> 生成单 block HTML 细粒度报告
  -> 待确认点逐项确认
  -> HTML 报告中的候选 subTask 列表给用户最终确认
  -> task-manager 写入该 block 的开发 subTask
  -> task-executor 批量开发 + 整体检视
  -> task-manager 写回结果
  -> delivery-test 等待用户交付测试
```

小型需求、局部新增或明确 bug：

```text
task-manager 创建或定位 Task
  -> 默认进入 requirement-review
  -> agent 给出轻量设计/修复方案
  -> 用户确认方案
  -> task-manager 插入一个开发/修复 subTask
  -> task-executor 执行开发 + 整体检视
  -> delivery-test 等待用户交付测试
```

两类任务在 task-manager 中没有本质差异，都从 `requirement-review` 开始，都以 `delivery-test` 结束。区别只是大型需求额外使用 `requirement-map` 做启发式需求分析。

## 1. task-manager 创建任务

新需求需要持久状态、跨会话恢复或进度控制时，先创建或定位 task-manager Task。

新 Task 默认包含：

- `requirement-review`：需求分析闸门，当前 subTask。
- `delivery-test`：交付测试闸门，位于末尾。

在 `requirement-review` 内不允许代码、测试、配置或资源修改，但允许写入需求分析报告、HTML、JSON 等审查产物。用户确认方案前，不得写入最终开发 subTask。

使用 `requirement-map` 时，用户审查必须基于 HTML 报告。主 session 不能用聊天正文中的大段需求分析替代 HTML 产物，只能提供报告路径、简短摘要、待确认问题和下一步提示。

功能块面向用户展示时必须使用可读名称，例如 `功能块-代码骨架和状态流转`。`block-001` 这类编号只作为内部 ID、文件名、metadata 和技术定位信息保留，不应作为用户审查时的主要称呼。

## 2. 大型需求粗粒度分析

大型需求文档使用 `requirement-map`。

流程：

1. `prepare-source` 读取文档，生成 `source.index.json` 和 `source.md`。
2. agent 阅读需求源并编写 `agent-blocks.json`。
3. `materialize` 物化 blocks、overview、HTML 和 task-manager group 写入计划。
4. 每个 block 保存对应原文摘录，后续细粒度分析默认只读目标 block，不重新导入完整文档。
5. 校验 `overview.html` 和 block HTML 页面存在后，再让用户审查粗粒度分块。

粗粒度 block 必须由 agent 判断，脚本不能 fallback 成硬切分。block 应按功能骨架、状态流转、页面流程、玩法流程、协议/配置/NPC 等责任边界拆分，而不是按文字篇幅拆分。

每个 block 都需要有用户可读标题。HTML 总览、细粒度页面、task-manager 分组和主 session 提示中，应显示 `功能块-<标题>`；内部 JSON 仍保存稳定 `block_id`，例如 `block-001`。

粗粒度页面必须帮助用户理解需求，不能只展示原文摘录。每个 block 应包含：

- 职责说明。
- 粗略需求设计。
- 整理后的需求摘要。
- 候选文件影响范围。
- 风险和待确认方向。
- 原文追溯。

粗粒度分析完成后，必须以 `overview.html` 作为用户审查入口。主 session 可以说明报告位置和列出极简审查提示，但不得把完整分块分析直接贴在聊天里让用户审视。提示用户选择功能块时，应使用 `功能块-<标题>`，不要要求用户记住 `block-001`。

粗粒度分析完成后，可以先把 block group 和 `requirement-detail` 入口写入 task-manager。用户认可粗粒度划分，或选择开始某个 block 的细粒度分析时，默认 `requirement-review` 完成，并进入对应 `requirement-detail`。

## 3. 单 block 细粒度分析

细粒度分析以用户审查需求实现流程为核心，不是直接为 task-manager 服务。

输入：

- 当前 block 的原文摘录。
- 用户对该 block 的反馈。
- 真实项目代码。

禁止：

- 使用旧 feature-plan 导出结果作为实现依据。
- 使用旧 task-plan 导出结果作为实现依据。
- 使用 scratch 报告替代项目代码。
- 只根据聊天记忆推断。

分析顺序：

1. 先根据需求文本提出目标实现方式。
2. 再检查当前项目代码进展。
3. 然后列出差距、风险、边界和建议动作。
4. 最后给出实施拆解。

细粒度页面按功能点组织。每个功能点内合并展示目标实现方式、当前进展、差距检查、实施拆解、建议动作、证据文件和折叠的需求原文，避免用户上下翻找同一功能点的信息。

细粒度分析完成后，必须生成或更新对应 `details/<block-id>-detail.html`。用户审查细粒度分析、待确认点和候选 subTask 时，以该 HTML 页面为准；主 session 不得用聊天正文中的完整分析内容替代细粒度 HTML 报告。

## 4. 待确认点

初版细粒度报告生成后，如果存在待确认点，必须先处理确认流程。

待确认点包括：

- 需求不明确。
- 需求歧义。
- 关键数据结构。
- 协议或数据归属。
- 整体流程流转。
- 范围决策。
- 资源或 UI 依赖。

agent 必须先给出完整待确认点列表，再按顺序逐项询问。每项询问应包含推荐方案。用户跳过或不回答时，按推荐方案记录。

每次用户回答后，更新细粒度报告，并继续询问下一个未确认问题。全部处理完前，不允许导出 task-manager 开发 subTask。

## 5. 候选 subTask 最终确认

待确认点处理完成后，agent 必须把候选 subTask 列表写入细粒度报告并渲染到 HTML 页面，供用户最终确认。

候选列表需要包含：

- 稳定任务名。
- 目标。
- 已确认的需求口径或约束。
- 验收关注点。

任务名必须描述需求能力，例如 `社交入口与结婚页签`，不要使用 `修复 XXX`、`补齐 XXX`、`完善当前实现`。当前项目是否已实现，应在执行或回补时判断。

用户确认候选列表后，才允许写入 task-manager。该确认同时表示允许直接进入该 block 的开发执行流程；除非用户明确说“先写入、暂不执行”，否则不需要再次询问是否开始开发。

主 session 可以用极简文字提示用户审查 HTML 中的候选 subTask，也可以列出候选任务名帮助定位，但不能用聊天正文中的完整候选列表替代 HTML 审查。

## 6. task-manager 写入和调度

粗粒度阶段可写入基础 block group：

- group 保存 block 标题、职责、排序和 artifact 路径。
- 每个 group 的第一个 subTask 是 `requirement-detail`。

细粒度阶段用户确认候选列表后，写入具体开发 subTask：

- 写入同一 group。
- 位于 `requirement-detail` 入口之后。
- 位于全局 `delivery-test` 之前。
- 默认不额外添加 review subTask。
- 写入后默认直接交给 `task-executor` 执行该 block 的任务包；不追加二次开发确认。

task-manager 可以使用 `outline <task_id>` 随时导出结构化任务列表，供用户查看任务名、编号、分组、需求内容、完成情况和当前状态。

## 7. task-executor 执行

进入开发阶段后，task-manager 将同一 group 内已批准的多个开发 subTask 打包为一个 executor request。

默认执行模式：

```text
package-develop-then-review
```

流程：

1. `task-executor` 接收多个 work items。
2. 同一个 developer sub-agent 顺序开发全部 work items。
3. 每个 work item 完成后，executor 向主 session 或控制器报告 `work_item_completed`，结果为 `done`、`blocked`、`failed` 或 `skipped`。
4. 主 session 立即写回对应 task-manager subTask 状态、artifacts 和错误；写回成功后才继续下一个 work item。
5. 如果单项写回失败，停止后续执行，先修复任务状态同步问题。
6. 全部 work items 完成并写回后，独立 checker sub-agent 做整体检视。
7. checker 返回 `passed`、`gaps` 或 `blocked`。
8. task-manager 根据 checker 结果写回整体摘要和检视结论。

`task-executor` 不直接创建、移动或完成 task-manager subTask。

## 8. 开发中反查回补

如果一个任务已在开发中，但 task-manager 状态落后于真实代码进展，可以执行反查回补。

流程：

1. 读取 Task、subTask、requirement-map 报告和用户确认结论。
2. 对每个开发 subTask，根据目标能力、验收条件和确认口径反查项目代码。
3. 输出状态建议：`done`、`in_progress`、`blocked`、`not_started` 或 `needs_user_confirmation`。
4. 每项建议附带证据文件、关键函数/配置/协议、缺口说明和置信度。
5. 先生成回补报告给用户确认。
6. 用户确认后，主 session 才能批量写回 task-manager。

反查回补只能同步状态，不能擅自扩大需求范围。若发现任务拆分不匹配需求，应回到 requirement-map 调整 block 或候选 subTask。

## 9. 后续变更

开发过程中如果用户新增需求或修改口径：

- 小型变更：回到 `requirement-review` 风格的轻量设计确认，或在对应 block 的细粒度报告中补充确认。
- 大型变更：回到对应 block 的细粒度分析，必要时生成 `derived_blocks`。
- 用户确认变更后的候选 subTask 列表后，再写入 task-manager。

不要在 executor 内部临时扩大需求范围或直接追加规划任务。

## 正式接入验证

正式接入项目前建议执行：

```bash
python -m pytest skills/requirement-map/tests/test_requirement_map.py skills/task-manager/tests/test_task_manager.py skills/task-executor/tests/test_executor.py -q
python skills/task-manager/src/cli.py --help
python skills/requirement-map/src/requirement_map/cli.py --help
```
