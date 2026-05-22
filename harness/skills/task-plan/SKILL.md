---
name: task-plan
description: 用于把策划需求文档解析成轻量交付计划和 HTML 审查页；只保留需求理解、交付块、候选文件、风险和待确认项，不直接写入 task-manager。
---

# task-plan

## 职责

`task-plan` 接受用户描述、docx、xmind、云文档或 UTF-8 文本，生成可审查的轻量交付计划并交给用户查看。

`task-plan` 不默认审查所有状态、变量、红点、协议、配置和 UI 细节。只有当这些内容会改变交付范围、风险或验证路径时，才作为影响点写入计划。

只有 IL Step1 使用 sub-agent。其余步骤全部由主 session 直接运行脚本或 CLI。

## 输出产物

- `requirement.ir.json`：输入解析结果，保留结构化节点和原子需求，不包含 `raw_text`。
- `agent-context.json`：输入层给主 session 的调度契约，不包含 `raw_requirement`，不内嵌完整 `requirement_ir`。
- `il-input.json`：IL sub-agent 唯一需求输入，包含结构化 IR、模板目录、facts schema 和项目 profile，不包含原文。
- `requirement.facts.json`：IL Step1 正式产物，只包含交付相关事实和选中的模板填充内容。
- `synthesized.json`：主 session 基于 `requirement.facts.json` 生成的轻量交付计划。
- `plan.index.json` / `plan.json`：机器可读轻量计划。
- `plan.md`：Markdown 审查文档。
- `plan.html`：用户审查页面，必须生成。
- `blocks/*.json|md|html`：每个交付块的简版页面。

## 标准流程

1. 主 session 创建输出目录，并把用户目标写入 UTF-8 no BOM 文件。
2. 主 session 直接运行 `task-plan extract`，生成 `agent-context.json`、`il-input.json` 和 `requirement.ir.json`。
3. 主 session 运行 `task-plan check-il output/<case>/agent-context.json output/<case>/il-input.json`。
4. 启动唯一的 `il` sub-agent，只让它读取 `il-input.json`、当前 facts schema 说明和唯一输出路径 `requirement.facts.json`。
5. 主 session 运行 `task-plan check-il output/<case>/requirement.facts.json`；若失败，将校验结论交给 `il` sub-agent 修正，不直接阅读或修改 IL JSON。
6. 主 session 执行 `synthesize_plan`，只读取 `requirement.facts.json`、模板目录和 Step2 schema，生成临时 JSON。
7. 主 session 必须通过 `task-plan write-json --input-json synthesized.tmp.json --output synthesized.json` 写出 `synthesized.json`，禁止使用 PowerShell `Set-Content` / `Out-File` 写 JSON。
8. 主 session 运行 `task-plan check-il output/<case>/synthesized.json`。
9. 主 session 直接运行 `task-plan materialize --facts-json ...`，生成 `plan.html`、`plan.md`、`plan.json` 和 `blocks/*`。不得为 materialize 启动 sub-agent。
10. 主 session 运行最终校验，确认全部输出产物存在、UTF-8 no BOM、无编码污染，再把 `plan.html` 交给用户审查。
11. 用户确认后，后续工具再进入测试计划、任务编排或 task-manager。

如果 IL 失败或超时，只重跑 `il` sub-agent；不要拆回多个 sub-agent，除非用户明确要求定位某个阶段。

## sub-agent 调度规则

- 只有 `extract_requirement_facts` 使用 sub-agent。
- `extract`、`check-il`、`write-json`、`materialize` 都是主 session script-only 步骤。
- `il` sub-agent 的 prompt 必须包含：`il-input.json` 路径、唯一输出路径 `requirement.facts.json`。
- `il` sub-agent 只写 `requirement.facts.json`。不得写 `synthesized.json`、HTML、Markdown、项目代码或输出层产物。
- `il` sub-agent 不得读取 docx/xmind/云文档原文、`raw_requirement`、`requirement_ir.raw_text`、未裁剪的 `agent-context.json` 长文本或原始文档。
- `requirement.facts.json` 必须是紧凑结构：不得搬运大段原文，不得输出 `cleanup`、`noise_removed`、`clean_sections`、`normalized_requirements`、`diagnostics`、`il_timing`，不得输出与交付范围无关的完整状态机、完整变量生命周期或完整协议/配置表。
- 主 session 必须在启动下一阶段前用 `task-plan check-il` 验证当前产物；主 session 只消费脚本给出的通过/失败结论，不直接修正 IL JSON。
- 主 session 不得因为自己已经整理出 Markdown 草稿而停止、取消或忽略仍在运行的 `il` sub-agent；除非用户明确要求停止该 sub-agent。
- `il` sub-agent 不得调用 `task-plan materialize`，也不得执行 `synthesize_plan`。
- 主 session 执行 Step2 时只能读取 `requirement.facts.json`；不得回读原文、IR 或 agent-context 长文本。

## IL Step1: extract_requirement_facts

由 `il` sub-agent 执行，只输出 `requirement.facts.json`。该文件可包含：

- `source_summary`：来源摘要。
- `fact_index`：交付相关需求句、状态、变量、红点、旧功能触点、UI 单元、功能单元、协议、配置。
- `selected_templates`：从固定模板目录中选择并填充的交付候选。
- `open_reference_gaps`：来源缺口，文本不带展示标识。

该步骤不再“清理非需求内容”。非需求内容只在提取时直接排除，不记录 `noise_removed` 或清理报告。

固定模板目录由系统提供，IL sub-agent 只能从目录中选择模板类型并填充字段，不得创造新的模板类型。模板类型包括 `ui_flow`、`state_logic`、`protocol`、`config`、`legacy_touchpoint`、`verification`、`mixed`。

## Step2: synthesize_plan

由主 session 执行，只输出 `synthesized.json`。Step2 只允许使用：

- `requirement.facts.json`
- 固定模板目录
- Step2 schema

Step2 不得读取 `agent-context.json`、`requirement.ir.json`、`requirement_input.raw_requirement` 或任何原始长文本；只基于 `requirement.facts.json.fact_index` 和 `requirement.facts.json.selected_templates` 组装功能分块、文件骨架、风险、待确认项和验收点。

`file_changes` 由 Step2 根据 `selected_templates[*].required_file_roles`、`file_name_hints` 和模板类型统计组装；Step1 只负责给出模板、文件角色、风险、待确认项和验收提示。

## 标识规则

- IL JSON 中禁止出现 `[AI推测]`、`AI推测`、`AI猜测`、`pending-review:` 等面向展示的推测标识。
- JSON 中允许 `change_status: pending-review` 作为机器可读状态。
- 面向人的推测、缺口、待确认项统一由最终 HTML/Markdown 生成阶段添加 `[AI推测]` 前缀。
- 输出层需要兼容旧产物中的 `pending-review:`、`AI猜测:`、`AI推测:`，展示时统一规范为 `[AI推测]`，避免重复标识。

## 编码规则

- 所有 JSON 写入必须优先使用 `task-plan write-json` 或 Python `_write_utf8_no_bom`。
- 禁止使用 PowerShell `Set-Content` / `Out-File` 写 JSON 产物。
- 所有 JSON、Markdown、HTML 产物必须使用 UTF-8 且不带 BOM。
- 不要通过 PowerShell 管道、here-string 管道、`python -c`、`python -` 直接喂中文内容给 Python。
- `task-plan check-il` 仍作为 guard，检查 UTF-8、BOM、连续问号污染和关键 JSON 结构；失败时只把错误摘要交给对应执行者修正，不要让下一阶段继续运行。

## CLI 入口

输入层：

```bash
python skills/task-plan/src/cli.py extract \
  --objective-file task-plan/input/objective.txt \
  --document-path task-plan/input/requirement.docx \
  --source-type document \
  --output output/<case>/agent-context.json
```

规范写 JSON：

```bash
python skills/task-plan/src/cli.py write-json \
  --input-json output/<case>/synthesized.tmp.json \
  --output output/<case>/synthesized.json
```

输出层：

```bash
python skills/task-plan/src/cli.py materialize \
  --objective-file task-plan/input/objective.txt \
  --document-path task-plan/input/requirement.docx \
  --source-type document \
  --facts-json output/<case>/requirement.facts.json \
  --synthesized-json output/<case>/synthesized.json \
  --output-dir output/<case>
```

IL 产物校验：

```bash
python skills/task-plan/src/cli.py check-il \
  output/<case>/il-input.json \
  output/<case>/requirement.facts.json \
  output/<case>/synthesized.json
```

兼容入口：

- `--il-json` 仅兼容旧版 merged cleanup+insights 产物，新流程使用 `--facts-json`。
- `plan-legacy` 仅用于对照旧版输出，不作为新流程入口。
- `confirm/apply` 是兼容入口；新流程优先由后续 pipeline 或 task-manager 显式处理。
