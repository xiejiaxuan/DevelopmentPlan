---
name: use-harness
description: 当开发任务可使用 ny-harness 时使用；指导 agent 在任务查询、需求评审、任务管理、执行、测试规划和问题排查中主动使用对应 skill。新需求分析默认使用 requirement-map，不再默认使用 feature-plan 或 task-plan。
---

# use-harness

## 目标

当 agent 处理开发任务时，应优先使用 `ny-harness` 提供的 skill 管理需求分析、任务状态、执行过程、测试规划和问题排查。

`ny-harness` 的目标是让开发过程可追踪、可恢复、权限明确、可评审。凡是任务需要持久状态、阶段推进或跨会话恢复时，不要只依赖当前聊天上下文。

## 自动触发策略

在 ny-harness 项目内，用户不需要记忆或说出固定触发词。agent 应根据请求内容自动判断是否进入 harness 流程。

必须自动进入 ny-harness 的场景：

- 用户提出开发、实现、修改、修复、测试代码、配置或资源变更请求。
- 用户给出 Redmine 单号、任务编号、父子单号，或询问某个任务的进度和状态。
- 用户给出一段需求、bug 描述、口头方案、文档路径、长文本、XMind/DOCX/云文档导出等需求来源。
- 用户要求继续、推进、回看、检视、验收或补充某个已有开发任务。

入口判断规则：

- 开发/修复/测试/配置/资源变更：先通过 task-manager 查找或创建 Task，绑定当前对话任务。
- 明确单号：优先按单号索引 task-manager Task；未找到时说明没有记录，再根据输入创建或分析。
- 小型需求或明确 bug：自动走轻量设计/修复方案，不要求用户说“轻量流程”。
- 较长文档、较多需求点、多页面/多系统流程、复杂状态流转或需要原文追溯：自动启用 `requirement-map`，不要求用户点名。
- 大型需求的粗粒度到细粒度推进：根据用户的自然反馈推进，例如认可分块、选择某个 block、追问某块实现、要求先做某部分；不要要求固定口令。
- `requirement-map` 分析完成后：必须生成 HTML 报告给用户审查；主 session 只提供报告路径、简短摘要和确认问题，不能用聊天正文替代报告。
- 功能块对用户展示时：优先使用 `功能块-<职责标题>`，不要只说 `block-001`；`block_id` 只作为内部编号、文件名和 metadata。
- 进度查询：自动读取 task-manager 当前 Task/SubTask、权限、关联任务和 outline，再用中文总结。

只有当用户明确表示“不要使用 ny-harness / 不要创建任务 / 只做临时回答 / 只做代码片段说明”时，才可以跳过默认入口；跳过时应说明这意味着不会记录任务状态。

## 用户询问如何使用时的回答

当用户询问“如何使用 ny-harness”、“ny-harness 怎么开始”、“我该怎么进入流程”或类似问题时，优先说明：正常使用不需要记触发词，项目内开发/修复/需求分析请求会自动进入 harness 流程。

回答应覆盖这些要点：

- 如何开始：用户只要描述要开发/修复/分析的内容，或给出 Redmine 单号/文档/需求片段。
- 如何进入流程：agent 自动先绑定 task-manager Task；无匹配任务时创建新 Task；多个候选时才让用户选择。
- 小型功能或明确 bug：agent 自动给出轻量设计/修复方案和候选 subTask；用户自然确认后写入开发 subTask，并进入开发/检视。
- 大型需求或文档：agent 自动使用 `requirement-map` 做粗粒度分块、细粒度分析、待确认点处理和候选 subTask 生成；用户确认后进入开发执行。
- 如何推进下一步：用户可以自然回复“可以”“按推荐方案”“先看这一块”“这块先做”“继续”“只记录暂不执行”“现在到哪了”等，不要求固定口令。
- 关键节点：`requirement-review` 阶段不写代码；候选 subTask 经用户确认后默认可以执行；`delivery-test` 阶段等待用户验收或反馈。

可直接参考并复述仓库文档 [docs/ny-harness-usage.md](../../docs/ny-harness-usage.md)。如果用户只需要简短答案，先给“最省事的用法”：直接描述需求或给出单号即可；agent 会自动查找/创建任务、判断走轻量方案还是 requirement-map，并提示需要用户确认的下一步。

## 当前入口策略

新需求分析和方案评审的默认入口是 `requirement-map`。

暂时不要使用 `task-plan` 作为新需求分析入口。`task-plan` 只保留为旧产物、旧流程或历史测试的兼容能力。

`feature-plan` 已封存，不建议作为新需求默认入口；仅在读取旧产物、对比旧流程或用户明确要求时使用。

`requirement-map` 的职责是：

- 从需求文档中做 agent-authored 粗粒度功能分块；
- 每个 block 保留对应需求原文，避免细粒度分析时重复导入完整文档；
- 对单个 block 做细粒度分析，结合真实项目代码给出目标实现方式、当前进展、差距检查和实施拆解；
- 记录并逐项询问待确认点；
- 待确认点处理完成后，把 task-manager 候选 subTask 列表写入 HTML 报告，用户最终确认后才允许写入 task-manager。
- 每次粗粒度或细粒度分析都必须生成 HTML 审查报告；用户审查以 HTML 为准，主 session 不得用大段文字直接承载分析结果。
- 面向用户引用功能块时必须使用可读名称，例如 `功能块-代码骨架和状态流转`；内部仍使用 `block-001` 作为稳定 ID。

完整流程见仓库文档 [docs/requirement-development-flow.md](../../docs/requirement-development-flow.md)。

小型需求可以不走 `requirement-map`，但仍必须先给出轻量设计方案供用户确认。确认后可以直接写入开发 subTask 并进入 `task-executor`。

轻量设计方案至少包含：需求理解、推荐实现方式、预计影响文件或模块、边界条件和风险、待确认点、候选 subTask 列表。

## 基本规则

- 修改代码前，先判断当前请求是否涉及任务状态、需求规划、执行管理、测试规划或问题排查。
- 请求匹配某个 ny-harness skill 职责时，优先使用对应 skill。
- 不要把某个具体需求的业务细节写进通用 `SKILL.md`；需求事实应保存到该需求自己的 `requirement-map` 产物或 task 上下文中。
- 在项目内进行代码开发、bug 修复、测试代码、配置或资源修改前，必须先通过 `task-manager` 绑定一个相关 Task 作为当前对话任务。
- 绑定规则：先搜索 task-manager；如果有单个高置信相关任务，直接选择它；如果没有相关任务，直接创建新 Task；如果有多个候选任务，先询问用户选择，不要自行猜测。
- 未绑定 task-manager Task 时，不得开始代码编写；已绑定后也必须读取当前 `SubTask` 和有效权限。
- 代码编写或修复必须进入已批准的开发/修复 subTask，并由 `task-executor` 执行；主 session 不应绕过 task-manager/task-executor 直接改代码。
- 写代码、测试、文档、配置或资源前，必须检查当前 `Task` / `SubTask` 的有效权限。
- 复合请求，例如“创建开发任务并分析需求”，应先使用 `task-manager` 判断是创建新任务还是继续已有任务，再根据当前 subTask 进入后续流程。
- 提出修改或需求评审相关内容时，应使用 `requirement-map` 生成审查方案。

## 任务状态查询规则

当用户提出“查看某任务进度 / 情况 / 状态 / 当前进展 / 到哪一步了”等请求时，如果描述中出现 `#12345` 这类单号格式，必须先去 `task-manager` 中查找对应任务。

- 匹配格式包括 `#12345` 和父子单写法 `#12345#67890`。
- 对父子单写法，优先按完整输入查询；如果没有结果，再按最后一个子单号查询，例如 `#12345#67890` 还要查 `#67890`。
- 查到任务后，读取任务详情、当前 subTask、有效权限和关联任务，再回答进度。
- 如果没有查到任务，明确说明 task-manager 中没有对应记录，再根据用户输入做有限推断。
- 不要在出现明确单号时只凭聊天历史回答任务状态。

## 推荐流程

这是推荐流程，不是硬性脚本。用户明确要求更窄操作时，可以只执行必要步骤。

1. 对开发、修复、测试代码、配置或资源修改请求，先调用 task-manager 的开发任务解析流程：单个高置信候选直接绑定；无候选直接创建；多个候选询问用户。
2. 根据绑定结果把选中或新建的 Task 作为当前对话任务；如果需要用户选择候选，停止开发并等待选择。
3. 读取当前 `SubTask` 和有效权限，再决定是否允许实现。
4. 如果当前 subTask 是 `requirement-review`，先判断需求规模：大型文档走 `requirement-map`；小型需求或 bug 走轻量设计方案。该 subTask 内禁止代码编写。
5. 小型需求或 bug 在 `requirement-review` 内给出轻量设计/修复方案；用户确认前不得写入开发/修复 subTask。
6. 用户确认小型方案后，将 `requirement-review` 标记完成，在 `delivery-test` 前插入一个开发/修复 subTask，并立即切换到该 subTask 执行。
7. 大型文档运行 `requirement-map` 生成粗粒度分块和 HTML 总览；不要停留在聊天版需求梳理，也不要用主 session 文字替代审查报告。
8. 粗粒度分析完成且 `overview.html` 可用后，可以把基础 block group 写入 task-manager，并向用户发起粗粒度功能划分审核。
9. 用户认可粗粒度功能划分，或明确开始某个功能块的细粒度分析时，判定默认 `requirement-review` 完成，并进入对应 block 的 `requirement-detail` subTask。
10. 在 `requirement-detail` 内产出可评审的 requirement-map detail JSON 和 HTML artifact。待确认点处理完成、候选 subTask 列表写入 HTML 并由用户最终确认前，不得写入具体开发 subTask。
11. 如果新任务从属于已有任务，创建时使用 `parent_task_id`，或用 `task-manager link --relation child` 建立父子关系；横向关联使用 `related`。
12. 用户确认候选 subTask 列表后，将稳定的开发 subTask 写入 task-manager；新增 subTask 应位于末尾 `delivery-test` 之前。
13. 进入已批准的开发 subTask 后，由 task-manager 将同一功能块 group 内的多个开发 subTask 打包给 `task-executor`。
14. `task-executor` 使用 `package-develop-then-review`：同一个 developer sub-agent 顺序开发全部 work items，然后启动独立 checker sub-agent 做整体检视。
15. task-manager 接收 executor 返回结果并写回每个 subTask 状态和整体执行摘要。
16. 到达 `delivery-test` 时，停止自动推进，等待用户交付测试结论。
17. 对已在开发中的任务，如果 task-manager 状态落后于真实代码进展，先执行反查回补报告，用户确认后再批量写回状态。
18. 开发过程中用户临时提出小型新增逻辑时，优先走轻量设计方案；如果范围扩大，再回到对应 requirement-map block 的细粒度分析或新增 derived block。
19. 如果用户在交付测试中反馈 bug，先使用 `search-bug` 定位根因；根因闭环后按 task-manager 流程插入修复 subTask，并切换为当前任务。
20. 执行中出现失败日志、异常行为或根因不明的问题时，切换到 `search-bug` 排查；不要在 `task-executor` 内部直接触发需求分析或改写任务计划。

## Skill 用途

### task-manager

用于持久化和管理开发任务、subTask、当前执行位置、权限、任务历史和任务关联。

适用场景：

- 创建、继续、关闭或删除 `Task`。
- 开发/修复开始前解析当前对话应绑定哪个 Task；高置信单一候选自动选择，无候选自动创建，多候选交给用户选择。
- 查看某个单号或任务的当前进度。
- 在实现前检查当前 `SubTask` 是否允许写代码。
- 记录任务事件、阶段变更、产物路径和权限变化。
- 建立父子任务或相关任务关系。
- 管理开头的 `requirement-review` 和末尾的 `delivery-test` 两个用户确认闸门。
- 当用户要求查看当前任务情况、任务列表或分组进展时，使用 task-manager 的 `outline <task_id>` 做只读导出，再将结构化结果转成中文文本回复；不要为此生成文件。

### requirement-map

用于把自然语言需求、Redmine 单、XMind、DOCX、云文档导出或其他需求文档整理成可恢复的功能块和细粒度需求报告。

硬性要求：分析结果必须渲染为 HTML 报告后再让用户审查。主 session 只能返回报告路径、简短摘要、待确认点和下一步提示；不能直接把完整需求分析正文贴在聊天里替代 HTML 报告。

显示要求：用户可见的功能块名称使用 `功能块-<职责标题>`；不要让用户靠 `block-001` 识别职责。`block_id` 可以在报告中作为“内部编号”展示，并继续用于 JSON、文件名、metadata 和 task-manager group id。

适用场景：

- 需求尚未结构化，需要先做需求解析。
- 用户需要先检查功能分块、影响范围和需求实现口径，再决定是否拆任务。
- 大文档需要减少重复导入，后续细粒度分析直接读取 block 内保存的原文摘录。
- 单个功能块需要结合真实项目代码做目标实现方式、当前进展、差距检查和实施拆解。
- 需求存在歧义、协议未定、数据结构未定或范围决策时，需要逐项询问用户并写回确认结论。
- 待确认点处理完成后，需要把 task-manager 候选 subTask 列表写入 HTML 报告供用户最终确认。

默认输出目录位于仓库根目录 `output/<case>/`，粗粒度分块在 `blocks/*.json`，细粒度报告在 `details/*-detail.json/html`，总览页在 `overview.html`。

### feature-plan

已封存，不建议作为新需求默认入口。

仅在以下场景考虑：

- 读取或兼容历史 `feature-plan` 产物；
- 对比旧版行为；
- 用户明确要求使用旧版 `feature-plan`。

### task-plan

旧版需求分析入口。当前新流程暂时不使用它。

仅在以下场景考虑：

- 读取或兼容历史 `task-plan` 产物；
- 对比旧版行为；
- 用户明确要求使用旧版 `task-plan`。

### test-plan

用于在用户通过需求方案后生成测试计划；也用于 bug 根因闭环后生成回归验证用例。

### planning-pipeline

用于旧流程中合并设计方案和测试计划，生成最终可执行交付计划，并在用户确认后写入 task-manager。新需求默认优先使用 `requirement-map` 的候选 subTask 确认流程。

### task-executor

用于已批准开发任务包的执行。默认使用 `package-develop-then-review`：同一个 developer sub-agent 顺序执行多个 work items，全部完成后由独立 checker sub-agent 做整体检视。项目代码编写和修复必须从 task-manager 中已绑定的 Task/SubTask 进入本流程，不允许绕过 task-executor 直接实现。

### search-bug

用于从日志、堆栈、失败行为或用户 bug 描述中定位根因。

## 边界

这个入口 skill 只列出开发流程和测试规划中默认推荐使用的 harness skill。

`test-plan` 负责设计测试方案。`test-lua` 和 `test-unity` 是更下游的执行辅助，只有在任务已经进入可执行测试阶段时再按需使用。
