---
name: task-executor
description: 使用 sub-agent 执行已批准的开发任务包；支持接收多个 work items，先由同一个 developer sub-agent 顺序完成开发，再由独立 checker sub-agent 做一次整体检视。
---

# task-executor

## 职责

`task-executor` 是执行工作流，不是任务状态系统。它接收已经通过需求评审的开发任务包，委派 sub-agent 完成实现和整体检视，降低主 session 上下文污染。

项目内代码开发、bug 修复、测试代码、配置或资源修改不得直接从聊天上下文进入实现；必须先由 `task-manager` 绑定当前对话 Task，进入已批准的开发/修复 subTask，再由本 skill 执行。

它负责：

- 将一个 work package 拆给 developer sub-agent 顺序执行。
- 在全部 work items 完成后启动 checker sub-agent 做整体检视。
- 返回每个 work item 的执行结果和整体检视结论。

它不负责：

- 分析新需求。
- 创建、移动、删除或完成 task-manager subTask。
- 在需求未确认时补写规划任务。
- 在执行过程中临时扩大需求范围。

仅当需求已经通过评审、当前 subTask 允许实现、且 sub-agent 已授权时，才使用本 skill。授权可以来自当前请求，也可以来自项目 `AGENTS.md` 中对 `task-executor` 使用 sub-agent 的预批准。`requirement-review` 阶段不得进入本 skill 做代码实现。对于 requirement-map 流程，用户确认候选 subTask 列表时如果已明确“写入并执行”，该确认同时视为本 block 的 task-executor 执行授权，不需要再次询问是否开始开发。

如果当前对话还没有绑定 task-manager Task，或当前 subTask 不是已批准的开发/修复任务，应先回到 `task-manager` 解析或创建任务，不要执行代码编写。

## 默认执行模式

默认模式是：

```text
package-develop-then-review
```

流程：

1. 同一个 developer sub-agent 顺序接收任务包内的多个 work items。
2. developer sub-agent 逐项完成开发，并为每项返回结果摘要。
3. 每完成一个 work item，executor 必须向控制器或主 session 发出 `work_item_completed` 进度报告，用于立即写回对应 task-manager subTask 状态。
4. 单项进度写回成功后，才继续执行下一个 work item；如果写回失败，应停止任务包执行并暴露阻塞错误。
5. developer 不在每个任务后触发 checker 循环。
6. 全部 work items 完成且单项结果都已写回后，启动另一个 checker sub-agent。
7. checker 对照完整任务包、需求产物、确认结论、代码改动和测试结果做整体检视。
8. checker 只输出检视结论、缺口和建议补充项；不直接改写外部任务系统。

逐项 developer/checker 循环只作为兼容模式保留。只有用户明确要求“每个任务都开发-检视循环”，或任务元数据设置 `execution_mode = "per-item-loop"` 时才使用。

## 与 task-manager 的边界

task-manager 可以把同一个 group 内已批准的多个 `code-develop` subTask 打包为 executor request。

调用方负责：

- 读取 task-manager 中的任务、权限、顺序和状态。
- 组装 `work_package`、`work_items`、需求产物和用户确认结论。
- 接收 executor 的 `work_item_completed` 进度报告，并在每个 subTask 完成后立即写回 task-manager。
- 接收 executor 最终结果，并写回整体检视摘要。

task-executor 负责：

- 执行 work package。
- 返回每个 work item 的结果：`done`、`blocked`、`failed` 或 `skipped`。
- 返回整体检视结果：`passed`、`gaps` 或 `blocked`。

task-executor 不直接创建、移动、完成或删除 task-manager subTask。

当前代码保留 `complete()` / `execute_and_complete()` 作为兼容适配层，用于旧调用方把单个 subTask 执行结果写回 task-manager。正式接入的新链路应优先由 task-manager 作为调用方统一写回状态，避免 executor 和调用方重复写状态。

## sub-agent 授权

在 Codex 中，只有用户明确要求 sub-agent、委派或并行 agent 工作后，才允许调用 `spawn_agent`。该授权可以来自当前对话中的明确要求、requirement-map 候选 subTask 列表确认语句中的“确认后写入并执行 / 使用 task-executor 执行”，也可以来自项目 `AGENTS.md` 中对 `task-executor` 的 sub-agent 预批准。

项目 `AGENTS.md` 已批准时：

- `task-executor` 必须直接使用真实 developer/checker sub-agent。
- 不要再次询问本次任务是否允许 sub-agent。
- 不允许降级为当前 session 内的顺序模拟。
- 如果运行环境没有真实 sub-agent adapter，应返回阻塞错误，而不是继续执行。
- executor 会从请求中的 `project_root`、`workspace_root`、`repository_root`、`repo_root`、`cwd` 以及当前工作目录向上查找 `AGENTS.md`。

未授权时：

- 不要启动实现。
- 询问用户是否授权本次任务使用 developer/checker sub-agent。
- 不要把本地顺序执行伪装成 sub-agent 模式。
- 如果用户拒绝，只能停止。

## 输入契约

推荐输入结构：

```json
{
  "requirement": "实现结婚入口与状态展示",
  "work_package": "block-002",
  "context_artifacts": [
    "output/.../details/block-002-detail.json"
  ],
  "confirmed_decisions": [
    "无巡游和婚宴流程时无法邀请任何人"
  ],
  "work_items": [
    {
      "subtask_id": "...",
      "title": "社交入口与结婚页签",
      "unit_type": "code-develop",
      "acceptance": "社交入口能按状态展示结婚入口"
    },
    {
      "subtask_id": "...",
      "title": "婚前主界面状态展示",
      "unit_type": "code-develop"
    }
  ],
  "test_cases": [
    {"name": "unit", "command": "pytest tests/test_login.py -q"},
    {"name": "lint", "command": "ruff check ."}
  ],
  "execution_mode": "package-develop-then-review",
  "timeout_seconds": 1800,
  "developer_model": "gpt-5.4",
  "checker_model": "gpt-5.4-mini",
  "subagent_authorized": true
}
```

也接受单个 task-manager subTask 风格输入，但正式接入时推荐统一转换为 `work_items`。

## 内置模板

派发执行时使用这些资源：

- [references/developer-subagent-prompt.md](references/developer-subagent-prompt.md)
- [references/checker-subagent-prompt.md](references/checker-subagent-prompt.md)
- [references/subagent-result-contract.md](references/subagent-result-contract.md)

## 执行规则

支持 sub-agent 时：

1. 根据 developer 模板构造开发任务包。
2. 选择 developer 模型。
3. 启动一个 developer sub-agent。
4. 将同一任务包内的 work items 按顺序交给同一个 developer sub-agent。
5. 每个 work item 完成后记录结果摘要，并把必要上下文传给下一项。
6. 全部 work items 完成后，根据 checker 模板构造整体检视任务。
7. 启动独立 checker sub-agent。
8. 根据 checker 结果返回任务包通过、存在缺口或阻塞。

不支持 sub-agent 或缺少 concrete developer/checker adapter 时，必须返回阻塞错误。不要用当前 session 顺序模拟 developer/checker，也不要声称使用了平台不支持的模型或 agent 能力。

## 支持的 task-manager unit_type

以下类型可映射到本执行流程：

- `task-execution-loop`
- `code-develop`
- `code-review`
- `testing`

默认情况下，多个 `code-develop` 或 `testing` work item 进入任务包级 developer 顺序执行，最终 checker 检视由 executor 自身发起，不需要调用方额外提供 `block-review` subTask。

## 输出契约

executor 在任务包执行过程中必须输出单项进度报告：

- `event = "work_item_completed"`
- `execution_mode`
- `work_package`
- `work_item_index`
- `work_item_count`
- `work_item_result`

每个 `work_item_result` 至少包含：

- `subtask_id`
- `status`
- `summary`
- `artifacts`
- `error`

最终返回结果应足够让 task-manager 写回整体状态：

- `work_package`
- `execution_mode`
- `work_item_results[]`
- `checker_result`
- `changed_files`
- `tests_run`
- `blocked_reason`
- `follow_up_recommendations`

每个 `work_item_results[]` 至少包含：

- `subtask_id`
- `status`
- `summary`
- `artifacts`
- `error`

## 测试

```bash
python -m pytest skills/task-executor/tests/test_executor.py -q
```
