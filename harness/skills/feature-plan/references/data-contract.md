# Data Contract

## 旧版结构处理

当前 skill 只接受本文档定义的数据契约。发现以下任一情况必须失败：

- `schema_version` 为 `feature-plan.v2` 或其他旧版本。
- 只有 `derived_blocks.json`、`dependency_graph.json`、`implementation_units`、`implementation_flow` 等旧字段，缺少当前 `feature_blocks.json`、`feature_dependencies.json`、`implementation_draft`。
- `reviews/site/` 仍使用旧版 `blocks/` 页面、表格式主页或旧版内联 CSS。

不要写兼容转换器，不要把旧结构防御性渲染成新版页面。应删除旧产物并按当前数据契约重新生成。

## 输出目录

推荐目录：

```text
<ny-harness-root>/output/feature-plan-<case>/
  feature_plan.meta.json
  source_fragments.json
  requirement_points.json
  artifact_registry.json
  feature_point_index.json
  feature_dependencies.json
  change_manifest.json
  feature_blocks.json
  feature_points/
    fp-<stable-id>.json
  reviews/
    report.html
    site/
      index.html
      assets/
        review-comments.js
        review-comments.css
      feature-points/
        <feature-point-id>.html
    accepted-comments.json
    review-notes.md
  requested_change_manifest.json
```

以上是最小有效产物。只有 docx、md、txt 或单个 HTML 问题报告时，不构成有效的 `feature-plan` 输出。

`feature-plan` 不把 P0/P1/P2 需求问题列表作为主数据结构。需求矛盾、缺失字段和规则冲突应挂到相关功能点的 `confirmation_needed`、`risk_notes`、`edge_cases` 或 `reviews/review-notes.md` 中，不能替代 `requirement_points.json`、`feature_points/*.json` 和 `feature_blocks.json`。

`<ny-harness-root>` 必须是 feature-plan skill 所在的 ny-harness 仓库根目录，而不是被分析项目的根目录。即使用户从目标项目目录发起分析，也要把报告写到 ny-harness 的 `output/` 下。

如果 ny-harness 通过符号链接挂载到项目内，例如：

```text
C:/NuoYaIdle/Client/AI/skills/ny-harness -> E:/Data/Project/ny-harness
```

则输出目录应表现为：

```text
C:/NuoYaIdle/Client/AI/skills/ny-harness/output/feature-plan-<case>/
```

禁止默认写入：

```text
C:/NuoYaIdle/Client/output/feature-plan-<case>/
```

## source_fragments.json

记录脚本从需求文档中按结构拆出的源片段。它是正式需求点的来源，不参与功能点合并。

字段：

- `schema_version`：固定为 `feature-plan.source-fragments.v1`。
- `source`：来源文件。
- `fragments`：源片段列表。
- `tables`：可选，脚本识别出的表格编号、名称、段落范围和原文行。

`fragments` 每项包含：

- `id`：稳定片段 ID，例如 `sf-0001`。
- `source`：来源文件。
- `source_path`：标题、章节、表格项、分支或冒号项路径。
- `paragraph_range`：源文档段落范围或抽平后的行号范围。
- `text`：片段正文。
- `structure_type`：结构类型，例如 `key_value_rule`、`direct_rule`、`child_rule`、`branch_child_rule`、`branch`、`topic`。
- `previous_fragment_id` / `next_fragment_id`：相邻片段，便于 agent 回看上下文。

脚本必须尽量完整保留文档结构，不在这里判断功能点、实现职责、客户端/服务器边界或实现顺序。

## requirement_points.json

记录脚本从源片段中提取出的直接需求。它是 agent 合并功能点的输入。

字段：

- `id`：稳定 ID，例如 `rp-001`。
- `source`：来源文件、文档链接或用户消息摘要。
- `source_fragment_ids`：需求点来自哪些 `source_fragments.json.fragments`。
- `source_path`：从源片段继承的可读路径。
- `paragraph_range`：源文档段落范围或抽平后的行号范围。
- `text`：需求点正文，来自源片段原文，不做语义改写。
- `structure_type`：从源片段继承的结构类型，例如 `key_value_rule`、`direct_rule`、`child_rule`、`branch_child_rule`。

`ignored_fragments` 记录脚本没有转成需求点的源片段，每项包含：

- `source_fragment_id`：被忽略的源片段 ID。
- `reason`：忽略原因，例如“结构节点，不单独作为需求点”。
- `text`：片段正文。

所有源片段必须要么被需求点通过 `source_fragment_ids` 引用，要么出现在 `ignored_fragments` 中。脚本可以识别纯标题、表头和结构分支并写入 `ignored_fragments`；不得用关键词合并功能点或生成实现草案。

## feature_points/*.json

每个功能点一个文件。功能点必须是最小可实现单元。

字段：

- `id`：稳定 ID，例如 `fp-plan-time-submit`。后续变更优先复用。
- `title`：短标题，面向用户。
- `summary`：一句话说明该功能点解决什么问题。
- `source_requirement_ids`：来源需求点 ID 列表。
- `user_visible_behavior`：用户能感知到的行为变化。
- `implementation_plan`：预期详细实现，短段落或短列表。
- `implementation_draft`：合并功能点后形成的可重建实现草案，包含文件、函数、新建产物和依赖。
- `technical_terms`：程序字段、协议、配置、文件或变量的中文解释。
- `project_evidence`：项目 derive 证据，包含参照实现、候选修改路径、命名习惯和待确认项。
- `edge_cases`：失败分支、边界条件或异常处理。
- `confirmation_needed`：需要用户确认的问题；没有则为空数组。
- `change_history`：变更记录，至少包含创建记录。

`implementation_plan` 要写具体实现逻辑，但不能假装已经验证真实代码。没有项目依据时，用“预计在...”或“需要先确认...”表达。

`implementation_draft` 必须在功能点合并后生成，不是 HTML 渲染时临时补充。它用于支持可重建性。

结构：

- `feature_kind`：功能点类型，由 agent 判断，取值建议为 `ui`、`data`、`protocol`、`config`、`state_machine` 或 `mixed`。
- `selected_display_aspects`：本功能点实际选择展示的实现关注点。脚本只校验结构，不得根据关键词自动选择。
- `implementation_sections`：按展示方向展开的实现说明，用于 HTML 报告的“实现关注点”区域。
- `implementation_steps`：按开发顺序排列的代码实现步骤，供 HTML 报告展示。
- `file_changes`：文件级和函数级修改草案。
- `created_artifacts`：本功能点会创建的新文件、新函数、新配置、新协议、新资源或测试。
- `depends_on`：本功能点依赖的功能点和 artifact。
- `manual_asset_notes`：当前工具无法直接修改的资源、prefab、外部素材或人工处理项；这些内容不得进入 `file_changes`。
- `sync_flows`：涉及多人同步、请求、邀请、推送、广播或双方确认时的参与方分支。是否建立该结构由 agent 阅读语义判断，脚本只能检查结构完整性。
- `rebuild_notes`：重建该功能点时必须保留的说明。

动态展示方向规则：
- 界面功能通常选择 `manager_data_permission`、`refresh_timing`、`ui_region_rendering`、`player_interaction`、`request_response_sync`。
- 非界面功能通常选择 `data_structure`、`data_update_mode`、`state_flow`、`dependency_contract`、`failure_handling`。
- `state_flow` 只在存在阶段、订单、活动状态、支付确认、巡游流程、双方确认等明确状态流转时展示；没有状态概念时不要硬凑。
- `selected_display_aspects` 必须只包含 agent 实际展开的方向。不要为了满足模板把无关方向写进去。
- `implementation_sections` 必须与 `selected_display_aspects` 对应，每个已选择方向至少有一段具体说明。

界面功能的最低展示要求：
- `feature_kind=ui` 或 `mixed` 且该功能点包含界面职责时，必须展示 `manager_data_permission` 和 `refresh_timing`。
- `manager_data_permission` 说明界面对管理器、缓存或协议数据的操作权限，例如只读、读写、只提交请求不本地写缓存。
- `refresh_timing` 说明界面在打开、切页、回包事件、重新请求、外部状态变化时分别刷新哪些区域。

非界面功能的最低展示要求：
- `feature_kind=data`、`protocol`、`config`、`state_machine` 或非界面 `mixed` 时，必须至少展示 `data_structure` 或 `data_update_mode`。
- `data_structure` 说明交互数据结构、配置索引、缓存字段或协议字段。
- `data_update_mode` 说明数据是全量覆盖还是增量更新，是否抛事件，会影响哪些消费者。
- 有明确生命周期或流程阶段时，必须展示 `state_flow`；没有状态流转时可以不展示。

`implementation_sections` 每项包含：
- `aspect`：展示方向 ID，必须存在于 `selected_display_aspects`。
- `title`：面向用户可读的标题。
- `reason`：为什么本功能点需要展示这个方向。
- `content`：具体实现方案，必须写清数据读写、刷新触发、状态影响或异常处理之一。
- `target_files`：相关文件路径；未知时为空数组或写待定位说明。
- `target_symbols`：相关函数、事件、缓存、配置或协议名。
- `done_when`：完成标准。
- `detail_source`：实现细节来源，必须为 `agent`；脚本缺少 agent 明细时只能写 `missing_agent` 并让质量门禁失败。

`implementation_steps` 每项包含：

- `step_id`：稳定步骤 ID，例如 `step-01`。
- `order`：实现顺序，从 1 开始。
- `group`：步骤分组，例如“数据结构和状态”“协议读写”“UI 刷新”“异常处理”。
- `side`：职责侧，取值为 `client`、`shared` 或 `unknown`。面向客户端审查的报告只展示【客户端】和【共享】步骤；服务器内部步骤不得进入函数级实现草案。
- `title`：面向用户可读的步骤标题。
- `path`：候选文件路径，未知时为 `pending`。
- `target_symbol`：函数、类、表、配置字段或协议名。
- `operation`：细分操作，例如 `modify_function`、`create_function`、`create_file`、`create_protocol`。
- `why_first`：该步骤的作用；不要解释排序理由，排序关系放在 `depends_on_steps`。
- `implementation_logic`：函数内部怎么改，必须是具体代码逻辑，不写用户可见效果。
- `data_contract`：新增或修改的字段、字段作用、字段来源。
- `callers`：谁会调用或读取这一步的结果。
- `callees`：这一步会调用谁。
- `failure_handling`：失败、缺配置、旧回包、状态不匹配时如何处理。
- `depends_on_steps`：依赖的前置步骤 ID。
- `pending_resolution`：当 `path` 或符号仍未定位时的推荐命名和路径。
- `detail_source`：实现细节来源。必须为 `agent`。如果为 `missing_agent`，表示脚本拒绝编造实现细节，该功能点不能通过质量门禁。

实现细节来源规则：
- `implementation_steps` 必须由 agent 阅读需求和项目代码后填写。
- 脚本不得把 `file_changes.planned_change` 自动扩写成“函数内部怎么改”。
- 脚本只能做结构校验、渲染和阻塞标记；缺少 agent 明细时生成 `missing_agent_detail`，不得生成看似完整的模板步骤。
- `detail_source != agent` 的功能点必须被 sub-agent 判为阻塞问题。

实现步骤细节密度规则：
- `implementation_logic`、`data_contract`、`callers`、`callees`、`failure_handling` 必须是 agent 写出的具体内容，不得由脚本写成固定字符串。
- `implementation_logic` 不允许只是一句话概括。每个步骤至少要写清 3 类具体动作，例如读取哪些字段、写入哪个缓存或状态、增加哪个判断分支、发送哪个请求、处理哪个回包、触发哪个 UI 刷新、失败时保留哪些用户选择。
- `data_contract` 必须列出本步骤涉及的具体字段、枚举、缓存、配置或协议占位，并说明读写方向。不能写“复用现有缓存、配置或等待协议字段确认”这类无法重建的泛化话术。
- `callers` 和 `callees` 必须写具体入口、事件、按钮回调、回包处理函数或被调用模块。不能写“界面按钮、NPC 对话、服务端回包或状态推送”这类枚举式兜底话术。
- `failure_handling` 必须对应本步骤的真实失败分支，例如配置缺失、回包失败、状态过期、并发点击、关系变化、选项被占用。不能只写“失败时提示并保持状态”。
- 如果 agent 只能确认候选位置但无法确认具体字段或分支，必须把该步骤标为待定位，并补充 `pending_reason`、`next_locator`、`locator_keywords`。不得用通用句子冒充已定位实现。
- 子步骤可以用数组、分段文本或短列表存储；HTML 渲染时应按可读段落展示，而不是压成一行。

职责侧划分规则：
- `client`：界面展示、按钮交互、本地草稿、红点、提示、列表刷新、弹窗状态。客户端步骤必须进入函数级实现草案。
- `shared`：客户端依赖的协议字段、配置字段、状态枚举、事件名、公共 artifact。共享步骤必须进入函数级实现草案。
- 服务器职责只能作为依赖背景由 agent 理解，不进入面向用户的函数级实现草案，也不展示服务器函数、服务器文件或服务器内部步骤。

`sync_flows` 每项包含：
- `flow_id`：稳定 ID。
- `title`：同步流程名称。
- `actors`：客户端可见参与方，例如发起方、接收方、邀请方、受邀方。
- `branches`：每个参与方的行为分支。

`branches` 每项包含：
- `side`：`client` 或 `shared`。
- `actor`：该分支对应的参与方。
- `steps`：该参与方会经历的具体处理步骤。

多人同步建模规则：
- agent 必须根据需求语义判断是否需要 `sync_flows`，不得只靠脚本关键词识别。
- 脚本和 sub-agent 可以把“邀请、申请、确认、对方、双方、成员、队伍、广播、同步、推送”等词作为漏检提醒，但不能代替 agent 的语义判断。
- 涉及向他人发请求、他人确认/拒绝或多人可见结果时，报告只展示客户端能处理的发起方和接收方视角。服务器只作为协议结果、推送来源或待联调依赖出现。

## artifact_registry.json

记录全局变量、协议、配置、文件、函数、事件和状态字段的统一占位。它在功能点合并阶段生成，不允许等到 HTML 阶段再补。

字段：
- `entries`：统一 artifact 列表。
- `rules`：复用和命名规则。

`entries` 每项包含：
- `artifact_id`：稳定 ID。
- `artifact_type`：`protocol`、`config`、`file`、`function`、`state_field`、`event`、`cache`、`server_api`、`test`。
- `canonical_name`：统一名称。后续功能点只能引用它，不得重复生成同义名字。
- `aliases`：项目中可能存在的别名或候选名。
- `path`：候选路径，未知时为 `pending`。
- `owner_feature_point_id`：负责创建或维护该 artifact 的功能点。
- `used_by_feature_point_ids`：读取或依赖该 artifact 的功能点。
- `purpose`：该 artifact 的作用。
- `status`：`located`、`pending` 或 `needs_confirmation`。

注册规则：
- 第一次遇到某个协议、配置、文件、函数、事件或状态字段时，先注册 artifact。
- 后续步骤发现相同作用内容时，必须引用已有 `artifact_id` 和 `canonical_name`。
- 如果名称需要调整，只修改 registry，并同步所有引用。
- 功能点 B 依赖功能点 A 创建的新文件、新函数或新协议时，B 只能引用 A 的 artifact，不得重新命名。

`pending_resolution` 包含：

- `recommended_name`：建议新建文件、函数、配置或协议名。
- `recommended_path`：建议路径。
- `naming_basis`：命名依据，必须来自项目命名习惯或同类实现。
- `fallback_names`：备选命名。
- `needs_confirmation`：真正写代码前还需要确认的项目注册点或资源绑定。

`pending_resolution` 不能写死某个业务目录。推荐路径必须来自项目 derive 阶段的 `naming_profile`、同级文件、注册表、模块根目录或同类实现。

`file_changes` 每项包含：

- `path`：候选文件路径，未知时为 `pending`。
- `operation`：使用可重建的细分操作，例如 `modify_function`、`modify_file`、`create_function`、`create_file`、`create_protocol`、`extend_file`、`delete_file`。
- `target_symbol`：函数、类、表、配置字段或协议名，未知时为 `pending`。
- `current_role`：当前职责，新建时写“新建”。
- `planned_change`：计划改动。
- `depends_on_artifacts`：依赖的新文件、新函数、新配置或协议。
- `confidence`：`high`、`medium`、`low`。
- `reuse_check`：当 `operation` 是 `create_file`、`create_function` 或 `create_protocol` 时必填。

`reuse_check` 包含：

- `searched_paths`：检查过的路径或目录。
- `searched_symbols`：检查过的函数、类、协议或配置名。
- `existing_match`：已存在匹配；没有则为 `null`。
- `reuse_decision`：`reuse_existing_symbol`、`create_in_existing_file_after_symbol_check` 或 `locate_existing_or_create`。
- `duplicate_risk`：重复创建风险。

没有 `reuse_check` 的 `create_*` 不允许进入 HTML 报告。

当 `path` 或 `target_symbol` 为 `pending` 时，还必须补充：

- `pending_reason`：为什么现在不能定位到具体文件或函数。
- `next_locator`：下一步应该如何在项目中继续定位，包含搜索方向或读取链路。
- `locator_keywords`：建议搜索的关键词。

这些待定位信息必须同时出现在功能点 JSON 和 HTML 功能点页中。HTML 不能只显示“待定位”，必须告诉用户下一步怎么找。

`created_artifacts` 每项包含：

- `artifact_id`：稳定 ID。
- `artifact_type`：`file`、`function`、`config`、`protocol`、`asset`、`test`。
- `path`：预计创建路径，未知时为 `pending`。
- `owner_feature_point_id`：负责创建它的功能点 ID。
- `purpose`：该产物提供的能力。

当 `path` 为 `pending` 时，还必须补充：

- `pending_reason`：为什么暂时没有稳定路径。
- `possible_locations`：下一步可搜索的目录或配置域。
- `locator_keywords`：建议搜索关键词。
- `maintainer`：预期维护方。
- `reader`：预期读取方或调用方。
- `field_notes`：协议、配置、资源或函数的关键字段/语义说明。

`depends_on` 包含：

- `feature_point_ids`：依赖的功能点 ID。
- `artifact_ids`：依赖的 artifact ID。
- `reason`：依赖原因。

## change_manifest.json

记录本轮需求变更的影响范围，避免局部需求变更时重写无关功能点。

字段：

- `updated_at`：更新时间。
- `change_scope`：本轮更新范围。
- `affected_requirement_point_ids`：受影响需求点。
- `affected_feature_point_ids`：受影响功能点。
- `affected_artifact_ids`：受影响产物。
- `affected_block_ids`：受影响功能块。
- `unchanged_feature_point_ids`：本轮必须保持不变的功能点。
- `hashes_before` / `hashes_after`：功能点文件更新前后的 hash。

增量更新规则：

- 只允许更新 `affected_feature_point_ids` 中的功能点。
- 未受影响功能点的 hash 必须保持不变。
- 如果公共 artifact 字段变化，必须通过 `feature_dependencies.json` 推导下游影响范围。

## requested_change_manifest.json

当用户要求“只修改一部分需求”时，生成流程必须先写入或读取 `requested_change_manifest.json`，再进入功能点合并和实现草案阶段。没有该文件时才允许全量生成。

当用户在 HTML 报告中提交审查意见并要求“接纳意见”时，也必须先生成或读取 `requested_change_manifest.json`。评论本身不是语义修改结果，只是变更输入；agent 必须阅读评论，判断它影响哪些需求点、功能点、artifact 和功能块，再更新对应 JSON 并重建报告。

字段：
- `change_scope`：例如 `partial_requirement_update`。
- `affected_requirement_point_ids`：本次变更直接命中的需求点。
- `affected_feature_point_ids`：允许重写的功能点；不能为空。
- `affected_artifact_ids`：公共配置、协议、工具函数等受影响产物。
- `affected_block_ids`：用户审查页面中需要重建的功能块。
- `reason`：为什么这些功能点会被影响。
- `accepted_comments_file`：可选。被接纳的 HTML 评论输入文件，例如 `reviews/accepted-comments.json`。

局部更新规则：
- 只允许重写 `affected_feature_point_ids` 内的功能点文件。
- 不在影响范围内的功能点必须保持文件 hash 不变。
- 依赖了受影响 artifact 的下游功能点必须显式加入影响范围，不能隐式改写。
- 如果无法判断某个功能点是否受影响，先把它列入待确认项，不得直接改写。
- `change_manifest.json` 必须记录更新前后 hash，用于证明无关功能点没有被修改。

## reviews/accepted-comments.json

记录用户在 HTML 页面选中文本后提交、并被 agent 接纳为变更输入的意见。

字段：

- `schema_version`：固定为 `feature-plan.accepted-comments.v1`。
- `accepted_at`：接纳时间。
- `source_file`：浏览器导出的评论 JSON 路径。
- `comments`：评论列表。
- `agent_instructions`：接纳后的处理步骤说明。

`comments` 每项包含：

- `id`：评论 ID。
- `created_at`：评论创建时间。
- `page`：评论所在 HTML 页面。
- `feature_point_id`：评论所在功能点；主页评论可为 `index`。
- `target_selector`：选中文本所在页面区域的选择器提示。
- `target_text`：用户选中的短文本。
- `comment`：用户填写的意见。
- `status`：`open`、`accepted` 或 `resolved`。

评论接纳规则：

- 脚本只负责记录、归档、生成变更清单骨架和清空评论，不允许用字符串替换自动修改需求语义。
- agent 必须把评论转成明确的需求点、功能点、实现草案或待确认项修改。
- 接纳后必须更新 `requirement_points.json` 或对应 `feature_points/*.json`，并重建 HTML。
- 重建通过校验后，可以归档或清空评论；不能在公开 HTML 中继续展示已经解决的历史评论。

`project_evidence` 结构：

- `references`：可参照实现列表，每项包含 `path`、`role`、`why_relevant`。
- `candidate_changes`：候选修改位置，每项包含 `path`、`change_type`、`target_symbol`、`description`、`next_locator`、`confidence`。
- `naming_notes`：命名习惯和建议命名。
- `open_questions`：缺少项目证据导致的待确认项。

## feature_point_index.json

用于查找、增删改和重建报告。

字段：

- `points`：功能点摘要列表，包含 `id`、`title`、`file`、`block_id`、`source_requirement_ids`。
- `updated_at`：更新时间。

## feature_blocks.json

功能块面向用户审查。

`feature_blocks.json` 必须在 `feature_points/*.json` 基础字段完成后生成。功能块只能引用已存在的功能点 ID；不得由脚本从原始需求点关键词、章节标题或表格行直接生成 planner 输入。

字段：

- `id`：稳定 ID，例如 `block-plan-entry`。
- `title`：功能块名称。
- `purpose`：这个功能块让用户确认什么。
- `feature_point_ids`：归属功能点 ID。
- `review_summary`：给用户看的简短总结。
- `risk_notes`：局部风险或待确认项。

划分标准：

- 优先按界面、业务流程、系统能力、强相关状态逻辑划分。
- 一个功能块内的功能点应能被用户连续审查。
- 避免生成十几个细碎功能块。
- 不把“字段”“条件”“类型”“是否”这类孤立细节作为功能块。

## feature_dependencies.json

记录功能点之间的实现依赖，便于重建和排序。

字段：

- `artifacts`：全部新建产物索引，来自各功能点的 `created_artifacts`。
- `dependencies`：功能点依赖列表。
- `suggested_order`：建议实现顺序。

`dependencies` 每项包含：

- `feature_point_id`：当前功能点。
- `depends_on_feature_point_ids`：前置功能点。
- `depends_on_artifact_ids`：前置产物。
- `reason`：依赖原因。
- `blocking`：是否阻塞实现。

依赖一致性规则：
- 每个 `file_changes.depends_on_artifacts` 和 `implementation_draft.depends_on.artifact_ids` 中出现的 ID，必须存在于 `artifact_registry.json.entries`。
- 依赖 artifact 也必须出现在 `feature_dependencies.json.artifacts` 或对应依赖项中，不能只写在功能点局部 JSON。
- `artifact_registry.entries.used_by_feature_point_ids` 必须包含实际引用该 artifact 的功能点。
- `requirement_points.json` 中的每个需求点 ID 原则上应至少出现在一个 `feature_points/*.json.source_requirement_ids` 中；没有挂载到功能点的需求点需要由 agent 或 sub-agent 判断是否属于遗漏、废弃输入或待确认范围。
- 脚本只做依赖结构校验；需求点覆盖、功能点归属、依赖原因和实现顺序必须由 agent 判断。

## feature_plan.meta.json

字段：

- `case_name`：本次需求名称。
- `source_documents`：来源材料。
- `created_at`：创建时间。
- `updated_at`：更新时间。
- `status`：`draft`、`review-ready`、`review-passed`、`review-failed`。
- `review_rounds`：sub-agent 审查轮次。
- `notes`：生成范围、缺口或重要假设。

最终状态约束：

- `status` 建议使用 `draft-generated`、`local-validated`、`subagent-reviewed`、`review-ready`、`review-passed`、`review-failed` 或 `blocked-no-subagent`。
- `review-ready` 和 `review-passed` 必须满足 `review_rounds >= 1`。
- `review-ready` 和 `review-passed` 必须包含 `reviews/review-notes.md`。
- `reviews/review-notes.md` 不得记录“未启动 sub-agent 审查”。
- 本地 validator 通过不能替代最终 review sub-agent。

## planner_state.json

`planner_state.json` 记录功能块级 planner sub-agent 队列状态。它是执行状态文件，不是语义产物。

字段：

- `schema_version`：固定为 `feature-plan.planner-state.v1`。
- `max_active_blocks`：并行功能块数，默认 3，最高 4。
- `active_block_ids`：当前正在规划的功能块。
- `blocks`：功能块规划状态列表。

`blocks` 每项包含：

- `block_id`：功能块 ID。
- `planning_status`：`pending`、`active`、`completed` 或 `blocked`。
- `planner_agent_id`：绑定的 planner sub-agent ID。
- `feature_point_ids`：该功能块内功能点。
- `planned_feature_point_ids`：已完成规划的功能点。
- `blocked_feature_point_ids`：因证据不足未完成规划的功能点。
- `active_feature_point_id`：当前派发给 planner sub-agent 的功能点。

该文件可由 `python -m feature_plan_tools.planner_state` 管理。脚本只推进队列状态和校验返回结构，不判断实现语义。
