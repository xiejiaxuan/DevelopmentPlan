# Project Derive

## 目标

把需求拆解结果接入真实项目，让功能点文件本身就能说明“预计改哪里、改哪个函数、参考谁、命名怎么跟项目一致”。

derive 不是关键词脚本。它由 agent 阅读项目后判断归属，脚本最多用于搜索、列文件和格式检查。

## 输入

需要明确项目根目录。若用户没有给出项目目录，先使用当前工作区；如果当前工作区不是目标项目，只能生成“缺少项目依据”的报告，不得伪造代码路径。

## 推荐读取顺序

1. 项目结构
   - 读取根目录、主要源码目录、配置目录、协议目录、资源目录、UI 目录。
   - 记录命名风格，例如 View、Panel、Mgr、Model、Config、Protocol、Controller 等后缀习惯。
2. 同类功能
   - 按需求语义找相近系统，不只按关键词找。
   - 优先找入口相近、状态相近、流程相近、配置相近或玩法形态相近的实现。
   - 记录参照文件路径和可借鉴职责。
3. 协议和数据
   - 查找现有请求、响应、事件、消息、状态枚举和错误码习惯。
   - 没有协议定义时，记录“需要新增协议”，并说明原因。
4. 配置和外部资源
   - 查找配置表、常量、规则说明、道具、奖励、邮件、地图、UI 资源等现有放置方式。
   - 记录候选配置路径和字段命名习惯。
   - 当前工具不能直接修改的 prefab、资源和外部素材只能进入 `manual_asset_notes`，不得写入 `implementation_draft.file_changes`。
5. 修改位置归属
   - 为每个功能点列出候选前端文件、后端文件、配置文件、协议文件或资源文件。
   - 每个路径都要有中文职责说明。
   - 区分“确定参照”“候选修改”“待确认”。
6. 函数级实现草案
   - 打开候选文件，寻找可复用或应修改的函数。
   - 能定位函数时记录函数名、当前职责、预计修改内容。
   - 需要新增函数时记录建议函数名、所属文件、输入输出和调用方。
   - 需要新增文件时记录由哪个功能点创建，后续哪些功能点依赖它。
   - 所有 `create_file`、`create_function`、`create_protocol` 必须先做复用检查：搜索同名文件、同职责函数、注册表、同类协议和同级目录。
   - 未通过复用检查时，操作只能写为 `locate_existing_or_create` 或保持 pending，不能直接假设新建。

7. 命名 profile
   - 为每个 pending 新建项记录 `naming_profile`：匹配到的模块根目录、同级文件、注册表、命名模式和备选名称。
   - 推荐路径必须从 `naming_profile` 推导，禁止写死某个具体业务目录。

## 功能点必须补充的项目字段

每个 `feature_points/*.json` 应补充：

- `project_evidence.references`：可参照实现列表。
- `project_evidence.candidate_changes`：候选修改位置。
- `project_evidence.naming_notes`：命名习惯和建议命名。
- `project_evidence.open_questions`：项目证据不足导致的待确认项。
- `implementation_draft.file_changes`：代码文件级和函数级修改草案，不包含 prefab、资源或外部素材。
- `implementation_draft.created_artifacts`：本功能点会创建的新文件、新函数、新配置或新协议。
- `implementation_draft.depends_on`：依赖的其他功能点或外部条件。
- `implementation_draft.manual_asset_notes`：需要人工处理的资源、prefab 或外部素材说明。

每条 `references` 包含：

- `path`：真实路径。
- `role`：该文件在项目中的职责。
- `why_relevant`：为什么可作为参照。

每条 `candidate_changes` 包含：

- `path`：候选修改路径；未知时写 `pending`。
- `change_type`：`frontend`、`backend`、`config`、`protocol`、`test`。`asset` 不进入代码实现草案。
- `description`：要改什么。
- `confidence`：`high`、`medium`、`low`。

每条 `implementation_draft.file_changes` 包含：

- `path`：候选文件路径；未知时写 `pending`。
- `operation`：`modify_function`、`modify_file`、`create_function`、`create_file`、`create_protocol`、`extend_file`、`delete_file`。
- `target_symbol`：函数、类、表、配置字段或协议名；未知时写 `pending`。
- `current_role`：当前职责；新建时写“新建”。
- `planned_change`：计划改什么。
- `depends_on_artifacts`：依赖的新文件、新函数、新协议或新配置。
- `confidence`：`high`、`medium`、`low`。
- `reuse_check`：`create_*` 操作必填，包含 `searched_paths`、`searched_symbols`、`existing_match`、`reuse_decision`、`duplicate_risk`。

每条 `implementation_draft.created_artifacts` 包含：

- `artifact_id`：稳定 ID，例如 `art-feature-state-api`。
- `artifact_type`：`file`、`function`、`config`、`protocol`、`asset`、`test`。
- `path`：预计创建路径；未知时写 `pending`。
- `owner_feature_point_id`：负责创建它的功能点 ID。
- `purpose`：它提供什么能力。

`implementation_draft.depends_on` 包含：

- `feature_point_ids`：依赖的功能点。
- `artifact_ids`：依赖的 artifact。
- `reason`：为什么必须先有这些内容。

## 禁止行为

- 不得把文档里的功能名直接编造成代码路径。
- 不得因为文件名相似就认定是修改点。
- 不得编造函数名；如果只能确定文件，函数写 `pending` 并说明下一步如何定位。
- 不得把某次业务的具体路径规则写回 skill。
- 不得用脚本规则替代 agent 对同类实现的判断。

## 局部需求变更

当用户修改、删除或补充部分需求时，derive 阶段必须先判断影响范围，再更新功能点：

- 先从需求点映射到功能点，生成 `requested_change_manifest.json`。
- 只允许重做 `affected_feature_point_ids` 内的合并、项目 derive 和实现草案。
- 未受影响功能点只能作为依赖上下文读取，不能重新写入。
- 如果受影响功能点修改了公共 artifact，例如协议、配置、公共状态或公共函数，必须沿 `feature_dependencies.json` 追加下游受影响功能点。
- 如果功能点 B 依赖功能点 A 创建的新文件、新函数或新协议，A 不在影响范围时只能读取 A 的既有 `implementation_draft.created_artifacts`；不得重新推断或重命名 A。
- 更新完成后必须生成 `change_manifest.json`，并用 hash 证明未受影响功能点保持不变。

## 报告展示要求

HTML 中每个功能点必须展示：

- 候选修改位置。
- 候选函数或新建函数。
- 可参照实现。
- 命名依据。
- 前置依赖和由谁创建新文件/新函数。
- 缺少项目依据时的待确认说明。

如果某个功能点没有任何项目证据，报告必须显眼标注“缺少项目依据”，不能让用户误以为已经定位到代码。
## 全局 Artifact Registry

功能点合并阶段必须先建立 `artifact_registry.json`，再生成各功能点的函数级实现草案。

- 注册范围包括变量、协议、配置、文件、函数、事件、状态字段、缓存对象和服务器接口。
- 第一次遇到某个实现产物时创建稳定 `artifact_id` 和 `canonical_name`。
- 后续功能点遇到相同作用内容时，只能引用已有 `artifact_id`，不得重新生成同义名称。
- 协议、配置和状态字段必须排在依赖它们的客户端请求、服务器校验、UI 刷新之前。
- 功能点 B 依赖功能点 A 创建的新文件、新函数或新协议时，B 只能引用 A 的 artifact，不得重新推断或重命名 A。

## Agent 填写实现细节

函数级实现草案必须由 agent 填写，脚本不得根据一句 `planned_change` 自动扩写。

- agent 需要逐功能点阅读需求、项目证据和候选代码后，写出 `implementation_steps`。
- agent 需要同时判断功能点类型，写出 `implementation_draft.feature_kind`、`selected_display_aspects` 和 `implementation_sections`。展示方向必须服务于本功能点，不要把所有方向机械套到每个功能点上。
- 界面功能必须说明界面对管理器数据的操作权限和刷新时机。操作权限要明确是只读、读写，还是只发请求并等待回包改缓存；刷新时机要明确打开界面、切页、回包事件、重新请求或外部状态变化分别影响哪些 UI 区域。
- 非界面功能优先说明交互数据结构、配置预处理、数据更新方式、是否抛事件和影响范围。存在订单、支付、巡游、婚宴、活动阶段等状态流转时，必须补充状态流转；不存在状态概念时不要硬凑状态流转。
- 每个步骤必须具体说明字段读写、判断分支、请求/回包、服务器校验、UI 刷新、成功结果和失败处理。
- 每个步骤的“函数内部怎么改”必须能让读者判断 agent 准备如何改函数内部逻辑；只写“读取状态后刷新 UI”“确认现有职责”“接入入口或回包分支”不合格。
- 每个步骤的“字段变化”必须列出具体字段、缓存、配置、协议占位或枚举，并说明读写方向；不能写“复用现有缓存、配置或等待协议字段确认”。
- 调用方、调用对象和失败处理必须绑定当前步骤，不能在多个步骤中重复同一套兜底句。
- `file_changes.planned_change` 只能作为输入摘要，不能直接变成页面上的“函数内部怎么改”。
- 如果 agent 尚未填写，脚本只能输出 `missing_agent_detail`，并让质量门禁失败。
- 禁止用统一模板替代具体实现，例如“读取服务器或配置返回后写入缓存”“成功刷新按钮列表红点”等句式只能在确实匹配具体函数时作为补充，不能作为主要实现方案。

## 脚本边界验证

测试验证必须包含脚本职责限制检查：

- 脚本只能作为固定流程工具：文件读写、需求文档结构化抽取、schema 校验、hash 校验、依赖完整性校验、静态 HTML 渲染和页面拆分。
- 脚本可以按标题、表格、编号、冒号项和分支行提取 `source_fragments.json` 与 `requirement_points.json`。
- 脚本不得从需求文本、功能点标题、`planned_change`、项目路径或文件名中提取关键词来判断功能语义。
- 脚本不得根据关键词决定功能点、功能块、多人同步、职责侧、协议字段、配置字段或实现顺序。
- 脚本不得把摘要或候选修改点扩写为 `implementation_steps`。
- 测试脚本需要扫描生成脚本和功能点 JSON：只允许 `detail_source=agent` 通过；`missing_agent` 必须阻塞；模板句式残留必须失败。

## 职责侧和多人同步

每个实现步骤必须标注 `side`，但面向客户端审查的报告只保留 `client` 和 `shared`：

- `client`：界面展示、按钮交互、本地草稿、提示、红点、列表刷新、弹窗状态。
- `shared`：客户端和服务器共同依赖的协议字段、配置字段、状态枚举、事件名和公共 artifact。
- 服务器内部实现不进入函数级实现草案。agent 可以在分析时理解服务器职责，但报告只保留客户端需要调用、接收或联调的协议和结果。

多人同步必须由 agent 阅读需求语义判断，不得由脚本关键词自动决定。脚本只允许做结构校验：检查已标注的 `sync_flows` 是否包含客户端可见参与方、发起方分支、接收方分支和失败处理。

sub-agent 可以使用通用提示词发现漏检风险，例如邀请、申请、确认、对方、双方、成员、队伍、广播、同步、推送。但这些提示词只能触发“请复查是否需要多人同步建模”，不能直接替代 agent 的语义判断。
