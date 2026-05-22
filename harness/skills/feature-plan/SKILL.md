---
name: feature-plan
description: 【已封存，不建议使用】曾用于把策划需求文档、产品说明或功能描述解析成可审查、可重建的功能实现拆解报告。完整功能测试证明该流程在全量需求分析场景下 Token 消耗极高、耗时长、主 session 调度成本不可控，后续应改用其他需求分析方案。
---

# feature-plan

## 封存状态

本 skill 已封存，默认不得再用于新的完整需求分析任务。

封存原因：

- 全量需求分析 Token 消耗过高。以 `J-结婚 (1).docx` 测试为例，在仅完成需求抽取、功能点合并和部分功能块 planner 阶段时，单次执行已消耗 5h 限额约 70% Token。
- 耗时不可接受。全量功能点合并曾出现约 45 分钟耗时；即使重新执行优化后，功能点合并仍约 12 分钟，后续 planner 阶段仍需大量 sub-agent 时间。
- 主 session 调度成本过高。每个功能点由主 session 逐个派发、等待、接收、再派发，导致上下文增长快，调度信息噪声多，且很难稳定提取有效进度。
- sub-agent 按功能块处理的质量较好，但全量串行/半并行执行成本仍过高。32 个功能点、8 个功能块的完整执行按当前设计不可控。
- PowerShell、临时脚本、validator 输出和编码显示问题会持续引入流程噪声，进一步增加排查成本。

后续方向：

- 不再用本 skill 承担完整需求分析。
- 后续需求分析应转用新的方案，优先考虑更强的批处理调度、外部状态机、低上下文任务分片和可恢复执行。
- 本目录仅作为历史实现、数据契约和问题复盘材料保留。

如确需临时查看历史报告或历史产物，只允许读取已有输出，不应继续运行完整 `feature-plan` 流程。

## 职责

把需求文档解析成用户能审查的功能实现报告。报告要回答：

- 文档里有哪些直接需求。
- AI 准备把这些需求合并成哪些最小功能点。
- 每个功能点预计怎样实现。
- 哪些功能点属于同一个功能块。
- 用户需要确认哪些不明确内容。

不要把 `feature-plan` 当成关键词抽取器、任务排期器或代码生成器。需求点原文收集由脚本按文档结构完成，功能点合并、功能点粒度判断、功能块划分和实现草案必须由 agent 完成。

## 防误触边界

在本 skill 中，“审查报告”固定指“功能实现审查报告”，不是“需求文档问题审查报告”。

即使用户说“重新审查”“审核报告”“生成审核页”，只要上下文是 `feature-plan`，最终产物也必须围绕需求点、功能点、功能块和实现草案展开。不要把文档矛盾整理成 P0/P1/P2 问题列表作为主交付。

禁止交付以下形式作为 feature-plan 结果：

- 只有 P0/P1/P2 的问题清单。
- 只有 docx、md、纯文本报告，没有 `requirement_points.json`、`feature_points/*.json`、`feature_blocks.json` 和 HTML 站点。
- 把 sub-agent 审查意见、质量门禁失败原因或风险列表渲染成最终 HTML。
- 以“暂不建议进入开发排期”作为用户 HTML 主页主结论。

如果需求文档存在矛盾、缺字段或规则不一致，应将其记录到相关功能点的 `confirmation_needed`、`risk_notes`、`edge_cases` 或待确认区，并继续生成可审查的实现拆解。只有无法判断功能范围时才停止，并说明缺少哪些输入。

## 必读引用

执行该 skill 时读取：

- `references/data-contract.md`：输出目录、需求点、功能点、功能块的数据约束。
- `references/project-derive.md`：接入真实项目，读取命名习惯、现成代码和可参照实现的流程。
- `references/html-report-guidelines.md`：HTML 报告结构、可读性限制和禁止展示内容。
- `references/review-subagent.md`：用户授权后的 sub-agent 审查方式和通过标准。

## 标准流程

1. 建立输出目录，例如 `<ny-harness-root>/output/feature-plan-<case>/`。
   - `<ny-harness-root>` 是当前 skill 所在的 ny-harness 仓库根目录，不是被分析的项目根目录。
   - 如果 ny-harness 通过符号链接挂到项目内，例如 `C:/NuoYaIdle/Client/AI/skills/ny-harness`，输出仍然写入该符号链接下的 `output/`，也就是 `C:/NuoYaIdle/Client/AI/skills/ny-harness/output/feature-plan-<case>/`。
   - 不要把 feature-plan 产物写到目标项目根目录的 `output/`，例如不要写到 `C:/NuoYaIdle/Client/output/`。
2. 读取需求文档或用户描述，保留来源路径、标题和可引用位置。
3. 脚本提取源片段和需求点：
   - 运行 `$env:PYTHONPATH='skills/feature-plan/src'; python -m feature_plan_tools.extract_requirements <source-doc> <output-dir>`。
   - 脚本必须写出 `source_fragments.json` 和 `requirement_points.json`。
   - 脚本按标题、表格编号、表格名称、冒号项、分支行和连续原文行拆分需求；每条需求点保留 `source_fragment_ids`、`source_path`、`paragraph_range`、`text` 和 `structure_type`。
   - 脚本可把纯标题、表头和结构分支写入 `ignored_fragments`，但不能合并功能点、判断实现职责或生成实现草案。
4. Agent 从 `requirement_points.json` 合并为功能点并生成实现草案：
   - 合并同一变量、同一状态变化、同一界面行为、同一提交校验、同一协议交互或同一配置驱动逻辑。
   - 功能点过大时继续拆分，直到每个功能点可以用一段明确实现逻辑说明。
   - 功能点过小时合并，避免把单个枚举值、按钮文案、布尔值或孤立字段拆成独立功能点，除非它本身有独立实现逻辑。
   - 合并后立即基于真实项目尝试规划具体改动，不等到 HTML 阶段。
   - 每个功能点必须尝试形成 `implementation_draft`：要改哪些文件、哪些函数、是否新建文件、函数职责、数据/协议/配置变更。
   - 每个功能点必须由 agent 判断 `feature_kind`，并选择 `selected_display_aspects` 生成 `implementation_sections`。界面功能至少说明界面对管理器数据的操作权限和刷新时机；非界面功能至少说明数据结构或数据更新方式；只有存在明确阶段或流程时才展示状态流转。
   - 如果某个功能点依赖另一个功能点先创建文件、协议、配置或公共函数，必须记录依赖关系。
5. 写入功能点文件和依赖图：
   - 每个功能点一个 JSON 文件。
   - ID 必须稳定，后续变更优先复用原 ID。
   - 同步更新索引文件。
   - 写出 `feature_dependencies.json`，记录功能点之间的依赖和建议实现顺序。
6. 接入真实项目进行 derive：
   - 读取项目目录、命名习惯、现成代码、同类功能、配置、协议和 UI 入口。
   - 为每个功能点补充可参照实现、候选代码路径、函数级修改草案和不确定项。
   - 没有真实项目证据时，不允许伪造代码路径；必须标记为待确认。
   - 如果 derive 发现实现草案不符合项目结构，必须更新功能点文件和依赖图。
7. 划分功能块：
   - 功能块面向用户审查，按业务流程、界面、系统能力或强相关逻辑划分。
   - 不直接照搬文档标题。
   - 不用代码目录、脚本规则或关键词决定功能块。
8. 生成 HTML 报告：
   - 面向小白程序员和需求方。
   - 用短句解释 AI 会怎样开发这个功能。
   - 所有技术字段都给出中文作用说明。
   - 主页只做总览和跳转，功能点拆成独立页面。
   - 页面左侧必须有完整导航，功能点页底部必须有上一条和下一条快捷按钮。
   - 必须使用当前 feature-plan 的新版 `split_site.py` 样式和拆页结构生成 `reviews/site/`。
   - 不要使用临时 `generate_report.py`、`apply_review_fixes.py` 或脚本内联旧 CSS 直接生成最终报告。
   - 不要兼容旧版 `feature-plan.v2` 数据结构；发现旧结构时直接失败并要求重新按当前数据契约生成。
9. 安装可选 HTML 评论资源：
   - 运行 `$env:PYTHONPATH='skills/feature-plan/src'; python -m feature_plan_tools.comments install-assets <output-dir>`，给报告页添加“选中文本 -> 评论 -> 导出 JSON”的审查入口。
   - 如果用户要求接纳评论，先运行 `$env:PYTHONPATH='skills/feature-plan/src'; python -m feature_plan_tools.comments accept <output-dir> <review-comments.json>`，再由 agent 读取 `reviews/accepted-comments.json`，语义更新需求点、功能点和报告。
   - 评论处理脚本只负责记录评论和生成变更清单骨架，不得自动用字符串替换修改需求语义。
10. 运行本地质量门禁：
   - 运行 `$env:PYTHONPATH='skills/feature-plan/src'; python -m feature_plan_tools.validator <output-dir>`。
   - 必须通过核心文件、artifact 引用、自依赖、依赖原因、步骤细节、公开 HTML 内部内容和乱码检查。
   - 长脚本不得直接塞进 shell 命令；把脚本保存为 `.py` 文件，必要时用 `$env:PYTHONPATH='skills/feature-plan/src'; python -m feature_plan_tools.run_temp_script <script.py>` 执行，避免 Windows 命令长度限制。
11. 用户已明确授权使用 sub-agent；在交付 HTML 前，默认按 `references/review-subagent.md` 启动 sub-agent 审查。
12. 记录 sub-agent 审查结论到 `reviews/review-notes.md`。
13. 审查不通过时，根据意见修改报告。最多进行两轮完整修正；剩余问题很窄时，可以用本地质量门禁做定点复核并记录结果。

sub-agent 的审查结果只能写入 `reviews/review-notes.md` 或作为修正输入，不能替代 `reviews/site/`。最终 HTML 必须始终是功能实现审查报告，而不是质量门禁问题列表。

## 脚本限制

允许脚本做：

- 文件格式读写。
- JSON schema 或必填字段校验。
- HTML 静态资源复制。
- 编码、链接、文件存在性检查。
- hash 校验、依赖完整性校验、页面拆分和固定流程渲染。
- 从 docx、md、txt 或已抽平 JSON 中按文档结构提取 `source_fragments.json` 和 `requirement_points.json`。
- 安装 HTML 评论静态资源、导入用户导出的评论、生成 `reviews/accepted-comments.json` 和 `requested_change_manifest.json` 骨架。
- 检查需求点是否能追溯到 `source_fragments.json`。
- 检查 `depends_on_artifacts` 和 `depends_on.artifact_ids` 是否引用了本功能点自己创建的 artifact。
- 检查依赖原因是否过短或泛化。
- 检查公开 HTML 是否暴露生成过程字样或编码异常。

禁止脚本做：

- 用规则合并需求点。
- 用规则决定功能块。
- 生成具体功能实现描述。
- 从需求文本、功能点标题、`planned_change` 或项目路径中提取关键词，再写入功能点、功能块或实现结构。
- 根据关键词判断多人同步、客户端/服务器职责、协议字段、配置字段或实现顺序。
- 把一句摘要扩写成“函数内部怎么改”的模板步骤。
- 把某个具体业务的修复规则写入 skill。
- 根据 HTML 评论内容自动字符串替换需求点或功能点语义。

如果需要自动化，只能自动化格式稳定性，不能自动化语义理解。

测试验证必须包含脚本边界检查：

- 检查生成脚本中是否存在语义模板写入函数或固定话术。
- 检查所有 `implementation_steps.detail_source` 是否为 `agent` 或明确的 `missing_agent`。
- 检查 `missing_agent` 是否会让质量门禁失败。
- 检查报告中是否残留由脚本扩写的模板句式。
- 检查 `implementation_logic`、`data_contract`、`callers`、`callees`、`failure_handling` 是否由 agent 写出具体内容，而不是脚本固定写入的一句话或通用兜底句。
- 检查每个待定位项是否在 JSON 和 HTML 中同时展示待定位原因、下一步查找方向和建议关键词。
- 检查最终 HTML 是否仍是功能实现审查报告，而不是 P0/P1/P2 问题列表或 sub-agent 审查结果页面。
- 检查动态实现展示方向是否由 agent 填写：`implementation_sections.detail_source` 必须为 `agent`，UI 功能必须包含管理器数据权限和刷新时机，非 UI 功能必须包含数据结构或数据更新方式。
- 检查输出目录是否包含当前数据契约要求的 JSON 产物；缺少核心 JSON 时不得用 docx、md 或 HTML 问题列表替代。
- 该检查失败时，不允许把报告视为通过。

## 输出边界

用户可以要求改变本次输出的文件、报告布局、字段展示或描述风格。所有这类变化只写入本次输出目录。

除非用户明确要求维护 skill 本身，否则不要把本次需求里的具体功能名、协议名、配置名、界面名、项目模块名或业务规则写回 `skills/feature-plan/`。

## 功能块级 planner sub-agent 流程

本 skill 的实现规划阶段必须使用 `references/planner-subagent.md`。

- 功能块划分必须早于实现规划。
- 功能块划分必须晚于功能点合并；不得从原始需求点直接按关键词切片生成 planner 输入。
- 进入 planner 前，每个功能点必须已经有稳定 `id`、`title`、`summary`、`source_requirement_ids` 和基本 `user_visible_behavior`。
- 主 session 只做编排、状态推进和结构合并，不批量读取项目代码作为候选上下文。
- 同时最多 3 个 planner sub-agent；性能确认足够时最多 4 个。
- 每个 planner sub-agent 固定绑定一个功能块，一次只处理该功能块中的一个功能点。
- planner sub-agent 自行查找项目代码、候选文件、函数、配置、协议和事件，并返回结构化 JSON。
- planner sub-agent 的输入是单个已合并功能点及其关联需求片段，不是原始需求点集合。
- 主 session 校验结构后才写入对应功能点 JSON，然后派发同功能块下一个功能点。
- 功能块完成后必须关闭对应 planner sub-agent；下一个功能块创建新的 planner sub-agent。
- planner sub-agent 不能替代最终 review sub-agent。

`planner_state.json` 由 `python -m feature_plan_tools.planner_state` 管理。该工具只检查队列状态和结果形状，不判断语义。

## Sub-agent 强制门禁

`AGENTS.md` 已经对本仓库本地 skill 使用 sub-agent 给出显式授权。`feature-plan` 不得退回主 session 自审。

- 最终 HTML 交付前必须启动 `references/review-subagent.md` 定义的 review sub-agent。
- 如果当前环境无法启动 review sub-agent，必须停止交付，并把 `feature_plan.meta.json.status` 标为 `blocked-no-subagent`。
- 不得把本地 validator 通过当作最终审查通过。
- `review-ready` 或 `review-passed` 状态必须满足 `review_rounds >= 1`，并且 `reviews/review-notes.md` 不能记录“未启动 sub-agent 审查”。

## Windows 执行链路

执行本 skill 时必须遵守 `references/windows-execution.md`：

- 固定从 ny-harness 根目录执行工具。
- 固定设置 `$env:PYTHONPATH = "skills/feature-plan/src"`。
- PowerShell 不解析大型 JSON，不用复杂管道修改 JSON。
- 长 Python 逻辑必须落盘为 UTF-8 `.py`，再通过 `python -m feature_plan_tools.run_temp_script` 执行。
- PowerShell 控制台中文乱码不能直接作为产物乱码结论；必须用 Python `Path(...).read_text(encoding="utf-8")` 复核文件内容。
- 同一命令失败后最多重试一次，且重试必须改变策略。

## 进度汇报边界

执行 `feature-plan` 时，主 session 的进度汇报必须收窄到关键阶段。不要把每次文件读取、每次 `rg`、每次 sub-agent 内部搜索、每次脚本临时输出都汇报给用户。

允许汇报的节点只有：

1. 需求点抽取完成：
   - `脚本已收集完所有需求点，共 <N> 个；接下来开始执行功能点合并。`
2. 功能点合并完成：
   - `已完成功能点合并，共 <N> 个；接下来按合并后的功能点规划功能块。`
3. 功能块规划完成：
   - `已完成功能块规划，共 <N> 个功能块：<block-1>、<block-2>、<block-3>。接下来启用 sub-agent 进行功能块实现规划。`
4. 功能块 planner sub-agent 启动：
   - `已启动 <M> 个 planner sub-agent，按功能块分批规划实现；主 session 只负责派发功能点和接收结构化结果。`
5. 单个功能块完成：
   - `功能块 <block-title> 实现规划完成（<done>/<total>）。`
6. 所有功能块完成：
   - `所有功能块实现规划完成；接下来汇总依赖、生成 HTML 汇报页面。`
7. HTML 和审查完成：
   - `HTML 汇报页面已生成并通过本地校验；接下来启动最终 sub-agent 审查。`
   - `最终 sub-agent 审查完成：<passed|failed>。`

遇到阻塞时只汇报可行动的阻塞摘要：

- `功能块 <block-title> 暂停：<原因>。需要 <下一步动作>。`
- `本地工具链暂停：<命令或阶段> 失败，已按规范重试一次，下一步改用 <替代策略>。`

禁止汇报：

- sub-agent 的逐条搜索过程。
- 候选文件的长列表，除非用户要求查看。
- PowerShell 控制台乱码原文。
- 临时脚本内容。
- validator 的完整冗长输出；只汇报错误数量、关键错误码和下一步。
- “正在读取/正在检查/正在分析”这类无法形成状态增量的重复消息。

如果用户要求查看细节，才输出对应阶段的摘要或指定产物内容。默认最终回答只包含产物路径、通过/失败状态、核心计数和未解决问题。

## 脚本语义边界

脚本不得污染 agent 的语义职责：

- 脚本不得生成、扩写或修复 `implementation_steps`、`implementation_sections`、`file_changes.planned_change`、`implementation_logic`、`data_contract`、`callers`、`callees`、`failure_handling` 的业务内容。
- 脚本缺少 agent 明细时只能写 `detail_source: "missing_agent"`、`missing_agent_detail` 或 `pending_resolution`。
- 脚本不得把自己生成的内容标记为 `detail_source: "agent"`。
- `scratch/repair_*.py` 只能作为一次性排查材料，不能进入正式 feature-plan 生成链路。

## 质量门槛

交付前必须检查：

- 需求点是否覆盖原文直接需求。
- 输出目录是否包含 `requirement_points.json`、`feature_points/*.json`、`feature_point_index.json`、`feature_blocks.json`、`feature_dependencies.json` 和 `artifact_registry.json`。
- 功能点是否能追溯到需求点。
- 功能点粒度是否可实现、可审查、不过大也不过碎。
- 功能块是否符合业务审查视角。
- 每个功能点是否有真实项目证据，或明确标记缺少项目依据。
- 代码路径、函数名、配置路径、协议位置和参照实现是否有中文说明。
- 功能点依赖关系是否记录清楚，依赖新文件或新函数时是否标明创建者。
- 所有 `depends_on_artifacts` 和 `depends_on.artifact_ids` 是否已写入 `artifact_registry.json` 与 `feature_dependencies.json`。
- 每个需求点是否来自 `source_fragments.json`，未转成需求点的片段是否在 `ignored_fragments` 中有原因。
- 是否运行 `$env:PYTHONPATH='skills/feature-plan/src'; python -m feature_plan_tools.validator <output-dir>` 且通过；失败时不能交付为通过状态。
- 是否不存在功能点把自己创建的 artifact 写成自己的前置依赖。
- 依赖原因是否写清具体字段、状态、ID、配置或产物，而不是泛写“依赖前置功能”。
- HTML 是否能让用户看懂 AI 的实现方式。
- HTML 主页是否是功能实现拆解入口，而不是需求问题分级列表。
- 函数级实现草案是否足够具体：读写字段、判断分支、请求/回包、UI 刷新、失败处理、调用关系都不能只写泛化话术。
- 功能点的实现关注点是否匹配功能类型：界面功能要展示数据权限和刷新时机；非界面功能要展示数据结构、更新方式或状态流转；不相关的展示方向不要硬凑。
- 程序字段是否都有中文说明。
- 页面是否没有暴露 agent 内部内容。
- 公开 HTML 是否没有“内部流程”“第一轮审查”“第二轮审查”“修正生成器”“不再发起第三轮”等生成过程字样。
- 中文是否无乱码，所有产物是否按 UTF-8 输出。
- 如启用 HTML 评论能力，`reviews/site/assets/review-comments.js` 和 `review-comments.css` 是否存在，功能点页是否带 `data-feature-point-id`。
- 主页是否以跳转为主，左侧导航、上一条和下一条是否可用。
- 页面是否没有超长单列滚动和过量文本。
- sub-agent 审查是否通过，或是否记录了未通过原因。
