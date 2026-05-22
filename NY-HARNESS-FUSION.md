# ny-harness 融合说明

本工作台已吸收 `ny-harness` 的核心流程思想，但不依赖 Python 版 `ny-harness` 运行时。当前项目继续保持 Node 单体工作台，避免引入第二套运行时。

## 已融合能力

- 本地任务库：AI 任务和开发任务持久化到 `data/harness-tasks.json`。
- 需求粗拆：策划文档拆分 prompt 已按 `requirement-map` 思路升级，不按长度硬切，而按业务责任、状态流转、UI、协议、配置、数据、资源和代码边界拆分。
- 来源追踪：功能块会保留 `sourceRefs`、`sourceSummary`、`sourceDesignText`、责任边界、粗粒度设计、影响范围、风险和开放问题。
- 细粒度分析：选中功能块后生成目标实现、当前进度、差距检查、实现切片、待确认点、候选 subTask 和 HTML 报告。
- 待确认点：协议、配置、资源、数据结构、UI 口径或业务规则不明确时进入 `confirmationQuestions`，确认后再写入开发任务。
- 候选 subTask：标题按稳定需求能力命名，不写成“修复/补齐/完善当前实现”。
- task-manager：确认候选 subTask 后写入本地任务队列，形成 `task_execution_package`。
- task-executor：开发包按确认后的 subTask 顺序执行，要求记录每项修改文件和验证结果。
- 独立 checker：开发包完成后进入 `checker_pending`，启动 checker 做整体检视，通过后进入 `delivery-test`。
- delivery-test 闸门：开发完成或 checker 通过后不自动关闭任务，必须等用户验收通过才算 `done`。

## 前端操作

- `细粒度分析`：对当前功能块生成细粒度分析和 HTML 报告。
- `确认子任务`：确认细粒度报告中的候选 subTask，并写入 task-manager。
- `执行开发包`：对选中的 `ready_execute` 开发包启动顺序开发。
- `启动检查`：对选中的 `checker_pending` 开发包启动独立 checker。
- `验收通过`：确认当前模块交付测试通过，任务状态变为 `done`。
- `退回修复`：交付测试不通过，任务状态变为 `needs_fix`，保留退回原因。

## 数据位置

```text
data/harness-tasks.json
```

该目录已加入 `.gitignore`，用于本机流程恢复，不建议提交到仓库。

## 和 ny-harness 的关系

- `requirement-map` 思想对应当前的粗拆 prompt、来源追踪字段和 HTML 审阅入口。
- `task-manager` 思想对应本地任务库、任务事件、状态机和开发包。
- `task-executor` 思想对应 Claude 开发包、独立 checker、进度文件和交付验收闸门。

尚未直接接入 Python 版 `requirement-map/task-manager/task-executor` CLI。
