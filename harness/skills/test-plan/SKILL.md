---
name: test-plan
description: 在用户通过 task-plan 的 plan.html 后使用；从已批准方案或已定位 bug 根因中生成单元测试、流程测试和回归验证计划。
---

# test-plan

## 职责

`test-plan` 是测试设计 skill。它把 `task-plan` 的设计产物转成具体测试计划，回答“这个方案要证明哪些事情才可信”。

它不替代 `task-plan`。如果设计里缺少业务阶段、变量、协议或文件职责，应先回到 `task-plan` 修正方案。

它也不负责最终任务编排。`test-plan.json` 应交给 `planning-pipeline`，由 `planning-pipeline` 绑定 subTask、测试用例和交付门禁。

## 临时 sub-agent 执行规则

为了避免测试矩阵、覆盖映射和质量闸门分析占用主 session，上层 harness 默认应把本 skill 的完整流程交给 sub-agent、子会话或编辑器等价的隔离 worker 执行。

- 用户对本 harness 的强制偏好是：`test-plan` 作为一个整体由 sub-agent 执行，而不是只把某个测试矩阵或检查步骤交给 sub-agent。
- 主 session 只负责确认 `plan.html` 已通过、当前 Task / SubTask 状态允许进入测试设计，以及在派发后读取落盘 artifact 的路径、质量闸门、阻塞项和摘要。
- sub-agent 负责读取完整方案产物，自由生成测试计划、覆盖分析、阻塞项和补充说明；不要因为固定返回字段过窄而省略重要测试风险。
- sub-agent 必须把可消费结果落盘为 `test-plan.json` 和 `test-plan.md`，也可以额外输出辅助检查文件。
- 主 session 只读取 `quality_gate`、`blockers`、`plan_feedback`、P0 用例摘要和产物路径，再决定是否进入 `planning-pipeline`。
- 如果当前平台要求“本轮对话显式授权”但用户尚未明确授权，主 session 必须先询问用户是否允许本轮 `test-plan` 使用 sub-agent；得到明确同意后再派发。
- 如果平台没有 sub-agent 能力，可以降级为当前 session 执行，但必须明确说明降级，并尽量只保留落盘 artifact 和简短摘要，不要把完整测试设计过程写进聊天。

## 使用时机

适用场景：

- `task-plan` 已生成 `plan.html`，且用户已经通过方案评审，下一步要设计测试。
- 用户认为现有测试计划太弱或覆盖不足。
- 功能包含业务阶段、核心变量、协议消息、UI 状态、配置读取、红点、引导或客户端服务端同步。
- 实现已完成或接近完成，需要准备完整流程测试。
- 需要在 Unity 或完整运行时前，用轻量 harness 验证局部逻辑。
- `search-bug` 已经给出闭环根因，需要为 bug 修复补充回归和验证用例。
- 开发过程中用户临时新增逻辑，`task-plan` 已给出最小改动分析，需要补充新增功能测试和原功能影响测试。

注意：本 skill 只负责设计测试计划，不直接执行 UnityMCP、`test-lua`、`test-unity` 或真实服务器流程。实际执行必须进入 testing subTask，或由用户明确授权一次性执行测试。

不要从 `task-executor` 内部触发本 skill。开发前测试计划应在 `plan.html` 通过后由 `planning-pipeline` 编排；bug 修复测试计划应在 `search-bug` 得出根因后由 `planning-pipeline bugfix` 写入任务。

## 输入

优先读取 `task-plan` 产物：

- `plan.json`：主要来源。
- `plan.md` 或 `plan.html`：用于补充人类可读上下文。
- task-manager 的当前 Task / SubTask：用于确认任务范围和权限。

需要保留的设计元素：

- 需求标题、单号、范围、默认假设、风险和未解决问题。
- 业务阶段及阶段进入 / 退出规则。
- 核心变量、初始来源、存储位置、修改点、使用点、显示点、同步方式和风险点。
- 文件级职责、字段、方法和依赖关系。
- 协议建议，包括方向、时机、变化变量、纠正或同步行为。
- 说明状态变化的图表或时序描述。

开发中新增逻辑时，还必须读取：

- 原 Task / SubTask 的目标、验收标准和当前执行位置。
- 新增逻辑的最小改动范围。
- 原功能可能被影响的变量、流程、协议、UI 和持久化点。

## 输出契约

测试计划必须包含：

- 单元测试用例。
- 流程测试用例。
- 测试环境检查。
- 每个用例的具体断言。
- 到阶段、变量、协议消息、文件和验收信号的覆盖映射。
- 信息不足时的“未覆盖 / 待确认”项。
- 可供 `planning-pipeline` 消费的 `plan_feedback`，用于反向修订 `task-plan`。

强制落盘规则：

- 只要存在 task-manager 或 `task-plan` 上下文，测试计划必须落盘。
- 如果来源是已落盘的 `task-plan` 目录，结果必须保存到同目录：
  - `test-plan.md`
  - `test-plan.json`
- 如果没有来源目录，但有标题、单号或任务上下文，应在仓库根目录 `output/<ticket-or-title>/` 下创建标准输出目录。
- 聊天回复只能给摘要和文件路径，不能作为唯一测试计划产物。
- 只有用户明确要求“只在聊天中草拟”时，才允许不落盘；此时必须声明该结果不可被下游 harness 稳定消费。

### `test-plan.json` Schema

结构化产物必须至少包含以下字段：

```json
{
  "schema_version": "1.0",
  "source": {
    "plan_json": "output/<id>/plan.json",
    "plan_md": "output/<id>/plan.md",
    "task_id": "",
    "subtask_id": "",
    "ticket": "",
    "title": ""
  },
  "summary": {
    "scope": "",
    "risk_level": "low|medium|high",
    "execution_gate": "design_only|ready_for_unit|ready_for_flow|blocked",
    "notes": []
  },
  "environment_checks": [],
  "unit_cases": [],
  "flow_cases": [],
  "coverage_map": [],
  "blockers": [],
  "not_covered": [],
  "plan_feedback": [],
  "quality_gate": {
    "passed": false,
    "failed_items": [],
    "blocking_failures": []
  }
}
```

`environment_checks` 条目字段：

- `id`
- `priority`: `P0` / `P1` / `P2`
- `target`
- `check`
- `expected`
- `tool`
- `blocking`: `true` / `false`

`unit_cases` 条目字段：

- `id`
- `priority`: `P0` / `P1` / `P2`
- `target`
- `design_refs`
- `preconditions`
- `input_event`
- `steps`
- `assertions`
- `stub_list`
- `sandbox`
- `execution_skill`: `test-lua` / `pytest` / `custom` / `manual`
- `target_file`
- `suggested_command`
- `artifacts`
- `failure_meaning`

`flow_cases` 条目字段：

- `id`
- `priority`: `P0` / `P1` / `P2`
- `flow`
- `design_refs`
- `execution_gate`
- `environment_prerequisites`
- `startup_path`
- `steps`
- `observable_results`
- `assertions`
- `tool`: `UnityMCP` / `test-unity` / `manual` / `custom`
- `suggested_command`
- `artifacts`
- `cleanup`
- `failure_meaning`

`coverage_map` 条目字段：

- `source_type`: `phase` / `variable` / `protocol` / `file` / `ui` / `config` / `risk` / `acceptance`
- `source_name`
- `covered_by`
- `coverage_level`: `required` / `risk` / `optional` / `not_covered`
- `notes`

`plan_feedback` 条目字段：

- `id`
- `severity`: `blocking` / `warning` / `info`
- `source`
- `issue`
- `required_plan_fix`
- `affected_cases`

## 单元测试

单元测试用于在完整运行时流程可用前验证局部逻辑。

可使用：

- 纯脚本测试。
- Lua sandbox 或 `test-lua`。
- Python 或其他本地测试 harness。
- UI、网络、配置、计时器、事件和服务端回包的轻量 stub。

不应依赖：

- 完整 Unity 场景启动。
- 真实服务器连接。
- 真实玩家账号，除非需求明确要求。
- 只靠视觉渲染作为断言。

相关时必须覆盖：

- 核心变量生命周期：初始值、修改点、缓存 / 写回、重置、失效和展示消费。
- 业务阶段流转：允许流转、禁止流转、重复流转、回滚 / 纠正、超时 / 过期、完成状态。
- 消息处理：请求参数、回包解析、服务端推送、纠正推送、错误回包、重复回包、乱序回包、缺字段回退。
- 配置读取：正常行、缺失行、边界值、功能开关、排序 / 过滤、客户端缓存。
- UI 逻辑：按钮启用、红点状态、引导可见性、文本格式、列表刷新、错误提示。
- 持久化和清理：进入功能、离开功能、重连、切号 / 切角色、重新打开界面。

每个单元测试用例应包含：

- 用例 ID。
- 优先级：`P0` / `P1` / `P2`。
- 测试目标。
- 关联设计来源。
- 前置条件。
- 输入或事件。
- 步骤。
- 断言。
- stub 或 sandbox 需求。
- 下游执行字段：`execution_skill`、`target_file`、`suggested_command`、`stub_list`。
- 产物采集。
- 失败含义。

单元测试交接规则：

- 能用 `test-lua` 执行的 Lua 逻辑，`execution_skill` 写 `test-lua`，并给出目标文件、stub 列表和建议命令。
- 能用 Python/pytest 执行的 harness 逻辑，`execution_skill` 写 `pytest`，并给出建议命令。
- 暂时只能人工验证的单块逻辑，`execution_skill` 写 `manual`，同时说明为什么不能自动化。
- 不允许只写自然语言用例而不给下游执行字段。

## 流程测试

流程测试用于验证完整玩家可感知路径。

Unity 项目优先使用 UnityMCP 或 `test-unity`。服务端相关流程应说明使用 mock server、staging server、本地 server 还是消息回放。

执行门禁：

- `test-plan` 阶段只生成流程测试用例，不直接运行流程测试。
- 流程测试实际运行必须满足以下任一条件：
  - 当前 task-manager subTask 是 `testing`，且有效权限允许测试执行。
  - `code-develop` 已完成，用户明确授权现在执行流程测试。
  - 用户明确要求一次性验证，并接受可能修改运行时状态或测试账号数据。
- 如果门禁不满足，`flow_cases[*].execution_gate` 必须写 `blocked` 或 `design_only`，并在 `blockers` 中说明原因。
- 使用 UnityMCP 前必须先设计 MCP smoke check，但不得在本 skill 中擅自执行。

流程测试必须先列环境检查：

- 项目路径、分支和构建目标。
- 依赖、测试工具和运行时是否可用。
- 需要 Unity 时，确认 Unity Editor 或运行时可达。
- 使用 UnityMCP 时，先做 MCP 连通和基础命令 smoke check。
- 账号、角色、场景、服务器、配置和测试数据前置条件。
- 日志、截图或结构化结果采集。
- 持久化玩家数据的清理或回滚策略。

流程应从启动开始描述：

- 启动 editor / runtime。
- 进入 Play 模式或启动客户端。
- 到达登录或初始场景。
- 登录或注入授权会话。
- 选择 / 创建角色。
- 进入目标场景或系统入口。
- 打开目标功能。
- 执行主流程和关键分支。
- 验证结果、UI 刷新、变量、服务端同步和日志。
- 退出并重新打开功能验证持久化。
- 停止运行时并收集产物。

每个流程测试用例应包含：

- 用例 ID。
- 优先级：`P0` / `P1` / `P2`。
- 流程名称。
- 关联设计来源。
- 执行门禁。
- 环境前置。
- 启动路径。
- 步骤。
- 可观察结果。
- 断言。
- 所需工具。
- 建议命令或执行入口。
- 产物采集。
- 清理。
- 失败含义。

## 覆盖要求

测试覆盖必须分级，避免生成不可执行的巨型计划。

优先级定义：

- `P0`：阻塞验收的最小必测集。失败则功能不能交付。
- `P1`：高风险或高频路径。失败通常需要修复后再交付。
- `P2`：补充覆盖、低频边界、探索性验证。可按风险和时间选择执行。

最小必测集必须包含：

- 每个主业务阶段至少一个正向断言。
- 每个阶段变量的初始、修改、显示 / 使用、同步断言。
- 每个会改变核心变量的协议建议至少一个解析或处理断言。
- 主流程成功路径的完整流程测试设计。
- 至少一个主流程失败或拒绝路径。
- 每个阻塞风险或默认假设的验证项或待确认项。

风险覆盖应包含：

- 非法 / 边界阶段流转。
- 重复、延迟、乱序、纠正、失败和重连同步。
- 配置缺失、边界值、功能开关。
- UI 可见性、可用性、刷新和错误反馈。

可选覆盖可包含：

- 低频分支。
- 纯展示差异。
- 与核心状态无关的文案或弱提示。
- 非阻塞探索性用例。

如果某项覆盖无法生成，必须写入 `not_covered`，说明缺失原因、影响范围和是否阻塞。

## 断言规则

断言必须具体、可观察。

好的断言示例：

- `phase` 只在合法回包处理后从 `未开始` 变为 `进行中`。
- 缓存次数只扣减一次，重复回包不会再次扣减。
- 纠正推送替换本地选择目标，并触发一次 UI 刷新事件。
- 材料不足时提交按钮禁用，材料更新后重新启用。
- UnityMCP 在流程开始前能找到目标 UI 对象。

需要重写的弱断言：

- “检查功能正常”。
- “验证 UI 正常”。
- “确认没有错误”。
- “测试所有边界情况”。
- “验证数据”。

## 推荐结构

1. 测试范围摘要。
2. 来源方案引用。
3. 测试环境和工具检查。
4. 单元测试矩阵。
5. 流程测试矩阵。
6. 详细单元测试用例。
7. 详细流程测试用例。
8. 覆盖映射。
9. 未覆盖 / 待确认。
10. 阻塞项和质量闸门结果。

## 工具选择

Lua 逻辑：

- 纯 Lua 逻辑、数据转换、参数校验、小状态变更和简单调用链优先使用 `test-lua`。
- 需要时 stub `CS`、`UIManager`、`NetManager`、`Timer`、`EventManager`、配置读取和玩家数据。
- Unity 生命周期、渲染、场景切换、真实网络和真实 UI 交互应归入流程测试。

Unity 流程：

- 优先使用 UnityMCP 或 `test-unity`。
- 功能步骤前先做 MCP smoke check。
- 使用 UI 查找、反射点击自定义 `UIButton`、场景检查、文本检查、截图、日志和结构化结果采集。

协议：

- 单元测试验证请求构造和回包 / 推送解析。
- 流程测试验证真实请求回包或 mock-server 回放。
- 覆盖重复、延迟、纠正、失败和重连同步。

## 质量闸门

最终检查：

- 单元测试和流程测试是否分离。
- 是否覆盖变量生命周期。
- 是否覆盖阶段流转。
- 是否覆盖协议消息。
- 流程测试是否从环境检查和启动开始。
- 每个用例是否有具体断言。
- 阶段、变量、协议、UI 状态和风险是否都有映射。
- 不明确需求是否显式标注，而不是擅自补规则。

闸门失败处理：

- 任一 `P0` 用例缺少断言、设计来源、执行字段或覆盖映射时，`quality_gate.passed` 必须为 `false`。
- 任一主阶段、阶段变量、核心协议或阻塞风险未覆盖时，必须写入 `blockers`。
- 信息不足但不阻塞执行的内容写入 `not_covered`，并标记 `coverage_level: not_covered`。
- 能通过重写测试计划修复的问题，应先重写，不得把明显弱断言留到最终产物。
- 只有所有 P0 闸门通过，且 P1/P2 缺口都有 `not_covered` 或风险说明时，才允许 `quality_gate.passed: true`。

## 与 planning-pipeline 联动

`test-plan` 产物不直接写入 task-manager。

联动规则：

- `planning-pipeline compose` 读取 `plan.json` 和 `test-plan.json`，生成 `delivery-plan.json`。
- `plan_feedback` 中的 blocking 项会阻止 `planning-pipeline apply`。
- `unit_cases` 和 `flow_cases` 会被绑定到对应 subTask 的 metadata。
- P0 flow case 会促使 `planning-pipeline` 生成或标记 testing subTask。
- 对 bug 根因生成的测试计划，应交给 `planning-pipeline bugfix`，由它把修复 subTask 插入 `delivery-test` 之前。
- 对开发中新增逻辑生成的测试计划，应交给 `planning-pipeline compose` 形成改动方案；用户确认后由 `planning-pipeline apply-change` 插入现有 Task。
