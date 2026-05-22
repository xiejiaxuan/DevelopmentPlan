---
name: planning-pipeline
description: 在 task-plan 和 test-plan 之间编排完整交付计划；合并设计方案、测试计划和任务拆分，生成 delivery-plan，并负责确认后写入 task-manager。
---

# planning-pipeline

## 职责

`planning-pipeline` 是规划编排 skill。它负责把 `task-plan` 的设计方案和 `test-plan` 的测试用例合并成可执行交付计划。

职责边界：

- `task-plan`：只负责需求解析、方案设计和评审产物。
- `test-plan`：只负责测试用例、断言、覆盖映射和测试反馈。
- `planning-pipeline`：负责合并产物、生成开发 subTask、绑定测试用例、生成 `delivery-plan`，并在确认后写入 `task-manager`。

## 临时 sub-agent 执行规则

为了避免交付计划合并、绑定分析和反馈检查污染主 session，上层 harness 默认应把本 skill 的计划生成和检查流程交给 sub-agent、子会话或编辑器等价的隔离 worker 执行。

- 用户对本 harness 的强制偏好是：`planning-pipeline` 的计划生成、绑定、检查和草案产出作为一个整体由 sub-agent 执行，而不是只把某个绑定分析步骤交给 sub-agent。
- 主 session 只负责提供 `plan.json`、`test-plan.json`、当前 Task 信息和用户确认状态，以及在派发后读取落盘 artifact 的路径、质量闸门、阻塞项和摘要。
- sub-agent 负责读取完整方案和测试计划，自由执行 `compose`、生成 `delivery-plan`、绑定说明、阻塞项、质量闸门和补充检查记录，不要被过窄的固定返回字段限制。
- sub-agent 必须把可消费结果落盘为 `delivery-plan.json` 和 `delivery-plan.md`，也可以额外输出审查说明。
- 主 session 只读取 `quality_gate`、`blockers`、`plan_feedback`、subTask 摘要和产物路径。
- 写入 task-manager 的动作不得交给通用 sub-agent 执行。`apply`、`apply-change`、`bugfix` 必须由主 session 在用户确认后执行，并确认写入成功。
- 如果当前平台要求“本轮对话显式授权”但用户尚未明确授权，主 session 必须先询问用户是否允许本轮 `planning-pipeline` 使用 sub-agent；得到明确同意后再派发。
- 如果平台没有 sub-agent 能力，可以降级为当前 session 执行，但必须明确说明降级，并尽量只保留落盘 artifact 和简短摘要，不要把完整合并分析过程写进聊天。

## 使用时机

适用场景：

- `task-plan` 已产出 `plan.json` / `plan.html`，且用户已经通过方案评审。
- `test-plan` 已产出 `test-plan.json`，需要把测试用例绑定到开发任务。
- 需要根据测试计划反馈修订 `task-plan`。
- 需要把最终任务写入 `task-manager`。
- 开发过程中用户临时提出新增逻辑，需要把最小改动方案插入现有任务。
- 开发或交付测试中已经通过 `search-bug` 得出根因，需要补充验证用例并插入修复 subTask。

不要让 `task-plan` 直接承担最终任务编排。旧的 `task-plan confirm/apply` 只能作为兼容入口；新流程应优先使用本 skill。

## 推荐流程

1. 使用 `task-plan` 生成并评审 `plan.json` / `plan.html` / `plan.md`。
2. 只有用户通过 `plan.html` 后，才使用 `test-plan` 基于 `plan.json` 生成 `test-plan.json` / `test-plan.md`。
3. 使用 `planning-pipeline compose` 合并两者，生成 `delivery-plan.json` / `delivery-plan.md`。
4. 检查 `delivery-plan` 中的 `plan_feedback`、`blockers` 和 `quality_gate`。
5. 如果存在 blocking feedback，回到 `task-plan` 修订方案，不写入 task-manager。
6. 用户确认后，使用 `planning-pipeline apply` 写入 task-manager。

## 开发中新增逻辑流程

当任务开发过程中没有出现 bug，但用户临时提出“再加一个逻辑 / 顺手支持一个能力 / 新增一个分支”时：

1. 先回到 `task-plan` 做变更分析，目标是最小改动，不需要先询问用户是否允许分析。
2. `task-plan` 只产出变更范围、影响面、最小文件改动和风险，不直接写入 subTask。
3. 使用 `test-plan` 生成测试用例，必须同时覆盖新增功能和对原功能的影响。
4. 使用 `planning-pipeline compose` 合并变更方案和测试计划，产出给用户确认的 `delivery-plan`。
5. 用户确认后，使用 `planning-pipeline apply-change` 把新增 subTask 插入现有 Task 的 `delivery-test` 之前，并切换到第一条新增 subTask。

如果用户没有确认 `delivery-plan`，不得插入 subTask，也不得开始实现新增逻辑。

## Bug 修复流程

当开发过程中或 `delivery-test` 中发现 bug 时：

1. 使用 `search-bug` 定位直接失败点、执行链路和根因。
2. 根因已经闭环后，使用 `test-plan` 为该 bug 生成回归和验证用例。
3. 使用 `planning-pipeline bugfix` 读取根因和 `test-plan.json`，生成修复 subTask。
4. 修复 subTask 必须插入到 `delivery-test` 之前，并切换为当前 subTask。
5. 修复完成后回到原交付测试闸门，等待用户确认是否通过。

不要在 `task-executor` 内部临时触发 `test-plan` 并直接改写任务。测试设计和任务写入必须通过本 skill 编排。

## 输入

主要输入：

- `plan.json`：来自 `task-plan`。
- `test-plan.json`：来自 `test-plan`，可选但推荐。
- `task_id` 或 project 信息：用于写入 task-manager。

## 输出

默认输出到 `plan.json` 所在目录：

- `delivery-plan.json`
- `delivery-plan.md`

默认输出到 `plan.json` 所在目录。标准布局是仓库根目录 `output/<case>/`：`task-plan` 产物、`test-plan.json` / `test-plan.md`、`delivery-plan.json` / `delivery-plan.md` 都应放在同一文件夹下。

`delivery-plan.json` 必须包含：

- `source`
- `summary`
- `subtasks`
- `test_cases`
- `bindings`
- `plan_feedback`
- `blockers`
- `quality_gate`
- `task_manager`

## 绑定规则

每个开发或检视 subTask 都应绑定测试证明方式：

- 相关 `unit_cases`
- 相关 `flow_cases`
- 相关断言
- `done_gate`

绑定优先级：

1. `test-plan.coverage_map` 中明确引用的用例。
2. 与 subTask 的 `requirement_refs`、文件路径、变量、协议或 UI 来源匹配的用例。
3. 没有直接匹配时，绑定所有 P0 单元用例作为最低证明要求，并把缺口写入 `plan_feedback`。

## 反馈规则

`test-plan` 可以反向要求修订 `task-plan`。以下情况必须写入 `plan_feedback`：

- 测试用例无法找到对应阶段。
- 断言无法找到变量或协议来源。
- P0 用例缺少可执行入口。
- 流程测试被设计为 P0，但方案没有完整启动路径或入口。
- `quality_gate.passed` 为 false。

blocking feedback 会阻止 `apply`。

## 写入 task-manager

`planning-pipeline apply` 是推荐的写入入口。

写入规则：

- 必须要求 `delivery-plan.quality_gate.passed = true`，除非用户明确允许带阻塞项写入。
- 必须把 `plan`、`test-plan`、`delivery-plan` 路径写入 Task context/metadata，由 task-manager 记录后续阶段要读取的文件位置。
- 每个 subTask 的 metadata 必须写入绑定的测试用例 ID。
- 开发、检视、测试 subTask 必须插入到 `delivery-test` 之前。
- 如果存在 P0 flow case，应至少生成一个 `testing` subTask，作为交付前流程测试入口。
- `planning-pipeline apply-change` 只能写入现有 Task，不能创建新 Task；写入后应切换到第一条新增 subTask。
- `planning-pipeline bugfix` 写入的修复 subTask 必须带上 `search-bug.root_cause` 和 `test-plan.bugfix_cases` 引用，并成为当前 subTask。

## 兼容说明

`task-plan` 中已有的拆分能力可以继续作为底层函数复用，但面向 Agent 的推荐入口应切换到 `planning-pipeline`。
