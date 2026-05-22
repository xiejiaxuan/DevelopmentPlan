---
name: task-manager
description: 管理 ny-harness 开发任务、subTask、权限、任务事件、任务关联、分组和任务状态导出；用于创建、恢复、查询、推进和关闭开发任务。
---

# task-manager

## 职责

`task-manager` 是 ny-harness 的任务状态层。它只负责持久化和调度，不负责理解需求，也不直接执行代码开发。

它保存：

- Task 标题、目标、项目、单号、项目路径、标签和关联上下文。
- subTask 列表、当前 subTask、subTask 分组、顺序和状态。
- 当前阶段、有效权限、任务历史、产物路径和任务之间的父子/相关关系。

凡是任务需要跨会话恢复、阶段推进、多人协作、权限控制或进度查询，都应先进入 `task-manager`。

## 开发/修复入口绑定

在项目内进行代码开发、bug 修复、测试代码、配置或资源修改前，必须先把当前对话绑定到一个 task-manager Task。

绑定规则：

1. 先按用户目标、单号、项目、项目路径、标签和上下文搜索现有 Task。
2. 如果只有一个高置信相关任务，直接选择该 Task 作为当前对话任务。
3. 如果没有相关任务，直接创建新 Task，并从默认 `requirement-review` 开始。
4. 如果有多个高置信候选任务，向用户列出候选并询问选择；用户选择前不得开始代码编写。
5. 绑定成功后，必须读取当前 subTask 和有效权限；只有已批准的开发/修复 subTask 才能进入代码编写。
6. 代码编写和修复执行必须由 `task-executor` 负责，task-manager 负责提供 Task/SubTask、权限和状态写回。

推荐 CLI：

```bash
python skills/task-manager/src/cli.py resolve-development-task "修复登录按钮无响应" --project client --ticket "#31759"
```

返回 `action = selected` 时直接使用该任务；返回 `action = created` 时使用新建任务；返回 `action = needs_user_selection` 时必须询问用户。

## 默认闸门

每个新 Task 默认包含两个系统 subTask：

- `requirement-review`：位于开头，用于需求分析和方案确认，`can_auto_advance = false`。
- `delivery-test`：位于末尾，用于用户交付测试，`can_auto_advance = false`。

普通新增 subTask 必须插入到 `delivery-test` 之前，保证交付测试永远是最后的用户确认闸门。

`requirement-review` 只允许需求分析、方案确认和需求分析产物写入，不允许代码、测试、配置或资源修改。用户确认方案前，不得写入最终开发任务列表。

`delivery-test` 不允许代码修改。只有用户明确告知交付测试通过后，agent 才能完成该 subTask 并关闭或完成 Task。若用户在交付测试中反馈 bug，新增修复 subTask 必须插入到 `delivery-test` 之前，并切换为当前 subTask；修复完成后再回到交付测试。

## 大型需求流程

大型需求文档默认使用 `requirement-map`：

1. 在 `requirement-review` 内运行 `requirement-map`，生成粗粒度功能块。
2. 粗粒度分析完成后，可以先把基础 block group 和每个 group 的 `requirement-detail` 入口写入 task-manager。
3. 向用户发起粗粒度功能划分审核，并主动询问是否开始某个推荐 block 的细粒度分析。
4. 用户认可粗粒度划分，或明确开始某个 block 的细粒度分析时，默认 `requirement-review` 可标记完成。
5. 进入对应 block 的 `requirement-detail` subTask。
6. `requirement-detail` 产出细粒度报告、待确认点、用户确认结论和候选 subTask 列表。
7. 用户最终确认候选 subTask 列表后，允许把该 block 的具体开发 subTask 写入同一 group，并可直接进入该 block 的开发执行流程。

task-manager 只保存结构、顺序、状态、权限和产物引用。它不为每个 block 默认添加单独检视 subTask；整体检视属于 `task-executor` 的职责，除非用户明确要求把检视也作为可跟踪任务。

## 小型需求和 Bug

小型需求、局部新增或明确 bug 可以不走完整 `requirement-map`，但仍必须发生在默认 `requirement-review` 内：

1. 给出轻量设计或修复方案。
2. 方案至少包含：需求理解、推荐实现方式、预计影响文件或模块、边界条件和风险、待确认点、候选 subTask。
3. 用户确认方案。
4. 将 `requirement-review` 标记为完成。
5. 在 `delivery-test` 前插入一个 `code-develop` 或 bugfix subTask。
6. 将当前 subTask 切换到新增开发/修复 subTask，并调起执行流程。

如果轻量分析发现范围扩大、涉及多个独立功能块、需求原文较长或需要长期追踪，应升级为 `requirement-map` 流程。

## 功能块分组

当 `requirement-map` 导出一个功能块 group 时，推荐结构为：

1. `requirement-detail`：细粒度分析和确认入口，`is_group_entry = true`。
2. 多个 `code-develop`：用户已确认的稳定需求能力任务。

group 需要保存：

- `group_id`：稳定功能块 ID。
- `title`：用户可读功能块名称。
- `order`：排序字段。
- `source_artifact`：粗粒度 block 文件路径。
- `detail_artifact`：细粒度报告路径，可在细粒度分析后补充。
- `metadata`：职责、需求摘要或其他可检索信息。

## subTask 命名

从需求分析导出的 subTask 标题必须描述稳定需求能力，不要描述当前实现缺口。

推荐：

- `社交入口与结婚页签`
- `婚前主界面状态展示`
- `心心相印传送`

避免：

- `修复 XXX`
- `补齐 XXX`
- `完善当前实现`
- `requirement-confirm`

当前代码是否已完成、部分完成或缺失，应记录在状态、artifacts、验收条件或检视备注中。这样同一份需求多次重建 subTask 时，任务身份仍然稳定。

需求疑问、协议未定、数据结构未定和范围决策应在 `requirement-detail` 报告中解决，不要默认导出成位于开发组中间的确认任务。

## 执行对接

进入开发阶段时，task-manager 可以把同一功能块 group 内已批准的多个 `code-develop` subTask 打包为一个 `task-executor` request。

任何项目代码编写、修复、测试代码、配置或资源修改都必须从已绑定 Task 的开发/修复 subTask 进入此执行对接；不得只凭聊天上下文直接实现。

推荐执行模式为 `package-develop-then-review`：

1. task-manager 读取 group 内已批准的开发 subTask。
2. task-manager 构造 executor work package。
3. `task-executor` 使用同一个 developer sub-agent 顺序处理全部 work items。
4. 每个 work item 完成后，task-manager 接收 `work_item_completed` 进度报告，并立即写回对应 subTask 的状态、artifacts 和错误。
5. 如果单项写回失败，task-manager 应阻止 executor 继续执行后续 work items，避免真实代码进度和任务库状态脱节。
6. 全部 work items 完成并写回后，`task-executor` 启动独立 checker sub-agent 做整体检视。
7. task-manager 接收 executor 最终结果，并写回整体执行摘要和检视结论。

`task-executor` 不直接创建、移动或完成 task-manager subTask。

如果用户在 requirement-map 的候选 subTask 列表确认中已经同意“写入并执行”，task-manager 写入后不需要再向用户追加一次“是否开始开发”的确认。只有用户明确要求“先写入、暂不执行”时，才停在任务列表状态。

## 进度查询和结构化导出

当用户要求查看任务进度、任务列表、分组进展或当前状态时，优先使用只读导出：

```bash
python skills/task-manager/src/cli.py outline <task_id>
```

`outline` 不生成文件，只返回结构化数据。向用户展示时应转成简洁中文文本，并优先突出：

- 当前任务名、单号、阶段、总完成情况。
- 每个分组的 `group_no`、`group_title`、需求内容和完成统计。
- 每个 subTask 的编号、任务名、需求内容、完成情况、当前状态。
- `is_current = true` 的当前执行位置。

## 开发中任务反查回补

如果任务已经进入开发中，但 task-manager 状态落后于真实代码进展，可以执行反查回补。

反查回补只用于同步状态，不直接扩大需求范围：

1. 读取 Task、subTask、关联 requirement-map 产物和用户确认结论。
2. 对每个开发 subTask，根据目标能力、验收条件、确认口径和相关文件范围反查真实项目代码。
3. 输出状态建议：`done`、`in_progress`、`blocked`、`not_started` 或 `needs_user_confirmation`。
4. 每个建议必须带证据文件、关键函数/配置/协议、缺口说明和置信度。
5. 先输出回补报告给用户确认，不直接写回 task-manager。
6. 用户确认后，主 session 才能批量更新 subTask 状态、artifacts 和备注。

如果反查发现任务拆分不匹配当前需求，应回到 `requirement-map` 更新对应 block 或候选 subTask，不要在反查流程中直接重写任务结构。

## 任务关联

- 创建子任务时使用 `parent_task_id`。
- 已有任务之间建立父子关系时使用 `link --relation child`。
- 横向关联使用 `related_task_ids` 或 `link --relation related`。
- 使用 `links <task_id>` 查看父任务、子任务和相关任务摘要。
- 父子关系有方向：父任务记录 `child_task_ids`，子任务记录 `parent_task_id`。
- 相关关系双向记录。

## 编码安全

PowerShell 文本管道可能在 Python 接收前把中文替换成问号字符。一旦发生，原中文无法恢复。

- 中文 objective 优先使用 `--objective-file`，文件必须是 UTF-8。
- 只有调用方能保证传入原始字节时，才使用 `--objective-stdin`。
- task-manager 检测到可疑连续问号或替换字符时，必须拒绝写入，避免污染任务库。

## 单号规则

支持：

- 单号：`#31593`
- 父子单：`#31593#31760`

写入 `Task.ticket` 时沿用规范化规则：

- `#31593` 写入 `#31593`。
- `#31593#31760` 写入最后一个子单号 `#31760`。

非法格式应拒绝，例如 `31593`、`31593#31760`、`#abc`。

## 常用 CLI

在仓库根目录运行：

```bash
python skills/task-manager/src/cli.py create --objective-file docs/objective.txt --project ny-client --title "结婚功能" --ticket "#31760" --project-path "../target-project"
python skills/task-manager/src/cli.py resolve-development-task --objective-file docs/objective.txt --project ny-client --ticket "#31760"
python skills/task-manager/src/cli.py recent --limit 20
python skills/task-manager/src/cli.py search "#31760"
python skills/task-manager/src/cli.py get <task_id>
python skills/task-manager/src/cli.py outline <task_id>
python skills/task-manager/src/cli.py get-current-subtask <task_id>
python skills/task-manager/src/cli.py get-permissions <task_id>
python skills/task-manager/src/cli.py can <task_id> code:write
python skills/task-manager/src/cli.py create-group <task_id> --group-id block-001 --title "功能骨架与状态流转" --order 10
python skills/task-manager/src/cli.py add-subtask <task_id> "实现某个稳定能力" --title "稳定能力名称" --unit-type code-develop --group-id block-001 --group-title "功能骨架与状态流转"
python skills/task-manager/src/cli.py insert-subtasks-batch <task_id> --json-file subtasks.json
python skills/task-manager/src/cli.py update-subtask <subtask_id> --status in_progress --worker agent-main
python skills/task-manager/src/cli.py complete <subtask_id>
python skills/task-manager/src/cli.py close <task_id> --actor agent-main
python skills/task-manager/src/cli.py link <child_task_id> <parent_task_id> --relation child
python skills/task-manager/src/cli.py links <task_id>
```

## 存储

- Task 数据库默认位于 `~/.ny-harness/data/tasks.db`。
- 日志默认位于 `~/.ny-harness/logs/task-manager/`。
- 可通过 `NY_HARNESS_DATA_DIR` 和 `NY_HARNESS_LOG_DIR` 覆盖。

## 测试

```bash
python -m pytest skills/task-manager/tests/test_task_manager.py -q
```
