# task-plan 说明文档

## 目标

`task-plan` 是需求解析与轻量交付计划工具。它把用户描述、策划文档或云文档整理成一份可由用户审查的方案，并输出机器可读计划供后续测试计划、任务编排或 `task-manager` 使用。

当前版本不追求穷尽式审查。它不再默认要求完整状态机、变量追踪、红点规划、协议设计、配置表设计和每个 block 的全量细节。它只保留会影响交付范围、风险、文件落点或验证路径的信息。

## 核心产物

- `requirement.ir.json`：输入解析结果，保留文档结构、原文和原子需求。
- `plan.index.json`：主索引。
- `plan.json`：兼容旧入口的索引别名。
- `plan.md`：Markdown 审查文档。
- `plan.html`：用户审查页面。
- `blocks/feature-*.json|md|html`：每个交付块的简版审查页。

## 总体架构

`task-plan` 仍分为三层：

1. 输入层：脚本读取文档，生成 `RequirementIR` 和 `agent-context.json`。
2. IL 层：agent 基于上下文生成轻量计划 JSON。
3. 输出层：脚本消费 JSON，渲染 Markdown、HTML 和机器可读产物。

输入层和输出层可以用脚本保证格式稳定。IL 层负责需求理解和交付计划判断。

## 输入层

入口：`extract`

输入来源：

- 自然语言 objective。
- UTF-8 文本文件。
- docx 文档。
- xmind 文档。
- 飞书/lark 云文档链接，依赖本地 `lark-cli`。

输入层职责：

- 读取原始材料。
- 解析文档层级。
- 保留原文。
- 生成 `RequirementInput`。
- 生成 `RequirementIR`。
- 生成 `agent-context.json`。

输入层不负责最终需求理解、交付块拆分或实现方案。

## IL 层

IL 层输出三份 JSON：

- `cleanup.json`
- `insights.json`
- `synthesized.json`

### Step 1: cleanup_and_enrich

目标：清理非需求内容，保留原文需求和引用关系。

只做：

- 去掉文档作者、修订记录、备注、装饰标题等非需求内容。
- 整理 section。
- 补充被引用文档中的需求事实。
- 保留原文 requirement。

不做：

- 交付块拆分。
- 实现方案。
- 状态机或变量建模。

### Step 2: extract_key_insights

目标：提取影响交付计划的候选信号。

可以提取：

- 会影响实现或测试的状态/流程节点。
- 会影响数据来源、展示、持久化或验证的变量。
- 会影响入口、红点、提醒、旧功能或 UI 的点。
- 可能独立交付的子功能、子界面或验证单元。

不要求：

- 完整状态机。
- 完整变量生命周期。
- 完整红点规则。
- 完整协议或配置设计。

### Step 3: synthesize_plan

目标：生成轻量交付计划。

必须包含：

- `feature_summary`：功能目标、业务目标、入口。
- `block_plan`：可交付功能块。
- `review_payload.structured_requirement`：明确需求、待确认项、默认假设、AI 推测。

推荐包含：

- `code_file_plan`：候选文件或模块职责。
- `block_plan[].file_changes`：每个交付块的候选文件改动。
- `block_plan[].detail_sections`：简短交付说明、验收点、风险或待确认项。

可选包含：

- `state_machine`
- `variable_inventory`
- `redpoint_inventory`
- `ui_plan`
- `recommended_configs`
- `recommended_protocols`

这些可选项只有在影响交付范围、风险或验证路径时才填写。

## plan.html 展示结构

`plan.html` 是用户必须查看的审查产物。默认展示：

1. 需求摘要。
2. 轻量交付计划。
3. 候选文件改动。
4. 关键影响。
5. 风险与待确认项。

它不再默认展示：

- 完整主状态机。
- 完整变量追踪。
- 完整红点规划。
- 完整 UI 规划。
- 完整协议与配置表。
- 图形化方案。

## 与 task-manager 的关系

`task-plan` 只生成审查产物。用户未通过 `plan.html` 前，不得写入 `task-manager`。

后续流程可以在用户确认后把 `plan.json` 交给测试计划、任务编排或 `task-manager`。`confirm/apply` 仅保留为兼容入口。

## CLI 入口说明

可用入口：

- `analyze`：粗略复杂度分析。
- `extract`：执行输入层，生成 agent context。
- `materialize`：执行输出层，消费三步 IL JSON。
- `render`：从已有 plan 索引重新渲染 Markdown/HTML。
- `validate`：检查 plan 是否可确认。
- `confirm`：兼容入口，确认并分解 subTask。
- `apply`：兼容入口，把已确认 plan 写入 task-manager。
- `plan-legacy`：旧版规划入口，仅保留用于对照。

禁用入口：

- `plan`：会提示必须使用 `extract + agent IL + materialize`。
- `scope` / `scope-save`：会提示 IL 必须由 agent 执行。

## 编码与路径规则

- 中文需求文本写入 UTF-8 文件后再用 `--objective-file`、`--raw-requirement-file` 或 `--document-path` 读取。
- 不要通过 PowerShell 管道、here-string 管道、`python -c`、`python -` 直接喂中文内容给 Python。
- 生成后检查 `plan.html`、`plan.md`、`plan.index.json`、`blocks/*.html`、`blocks/*.md`、`blocks/*.json`。如果文件中出现连续 `????` 或替换字符 `�`，说明内容已经被编码污染，必须丢弃该轮产物并重新生成。
- 终端显示乱码不一定等于文件损坏；判断以 UTF-8 文件内容、编辑器和浏览器显示为准。

## 维护原则

- 默认输出短而可审查。
- 只展示影响交付、风险和验证的信息。
- 对不确定项目映射使用 `pending-review`。
- 不用报告规模制造完整感。
- 保留 HTML 审查页，降低审查噪音。
