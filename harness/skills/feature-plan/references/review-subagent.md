# Review Subagent

## 使用前提

用户已明确授权 `feature-plan` 在交付 HTML 前使用 sub-agent 做质量门禁。生成 HTML 后，默认启动 sub-agent 模拟用户审查页面，不需要每次重复请求授权。

## 审查输入

给 sub-agent 的输入只包含：

- `reviews/report.html`
- `reviews/site/index.html`
- 必要的 `feature_blocks.json`
- 必要的 `feature_point_index.json`
- 必要的 `feature_dependencies.json`
- 必要的功能点 JSON 文件
- 必要的 `project_derive.json`

不要把本 skill 的错误总结、你的修改意图、预期答案或内部推理传给 sub-agent。

## 审查任务

通用 prompt 模板见 `references/review-subagent-prompt.md`。使用时只填路径占位符，不得添加具体业务功能清单。

让 sub-agent 以普通用户和初级程序员视角审查页面，并输出：

- `pass`: true 或 false。
- `blocking_issues`：必须修改的问题。
- `readability_issues`：可读性问题。
- `missing_explanations`：没有中文解释的程序字段、协议、配置或文件职责。
- `overexposed_internal_content`：暴露给用户的 agent 内部内容。
- `too_much_content`：过长、过密或不适合单页展示的位置。
- `implementation_rebuild_issues`：影响可重建性的实现草案问题。
- `dependency_issues`：功能点依赖、新建文件、新建函数或实现顺序问题。
- `suggested_changes`：具体修改建议。

## 固定审查标准

必须检查：

- 用户能否在 3 分钟内看懂整体实现拆分。
- 功能块是否像业务模块，而不是文档标题或字段集合。
- 功能点是否说明了触发入口、数据变化、成功表现和失败分支。
- 功能点是否展示到具体文件、函数或明确标记函数待定位。
- 文件、函数、配置、协议是否说明作用。
- `implementation_draft` 是否足以重建该功能点。
- 依赖新文件、新函数、新配置或新协议时，是否有 `created_artifacts` 和 `feature_dependencies.json` 记录。
- 功能点 B 依赖功能点 A 创建的产物时，是否说明依赖原因和建议实现顺序。
- 所有技术字段是否都有中文说明。
- 是否存在不符合字段作用的解释。
- 是否展示了 prompt、agent 内部推理、审查 prompt 或中间 JSON。
- 页面是否过长、列表是否过密、是否需要折叠或摘要。
- 是否有需求遗漏、明显合并错误或粒度失控。

## 通过标准

只有满足以下条件才能视为通过：

- 没有阻塞问题。
- 没有未解释的关键技术字段。
- 没有暴露内部内容。
- 页面主要内容可在合理时间读完。
- 功能点实现描述具体，不是模板话。
- 关键功能点至少到文件级和函数级；无法到函数级时必须说明下一步定位方式。
- 新建文件、新建函数、新配置、新协议及其依赖关系可重建。

## 失败处理

审查不通过时：

1. 根据 `blocking_issues` 和 `suggested_changes` 修改 HTML 和必要的功能点描述。
2. 记录修改到 `reviews/review-notes.md`。
3. 最多重审两轮。
4. 两轮后仍不通过，停止重跑，向用户交付失败原因和当前报告路径。

## 禁止替代最终报告

sub-agent 的输出是质量门禁结果，不是用户最终报告。

禁止：

- 将 `blocking_issues`、`readability_issues`、`implementation_detail_gaps` 等审查结果生成 docx、md 或 HTML 后当作 `feature-plan` 交付。
- 用 P0/P1/P2 问题列表替代功能点页面。
- 因为审查发现需求矛盾，就跳过需求点、功能点、功能块和实现草案。

正确处理方式：

- 审查问题写入 `reviews/review-notes.md`。
- 可修正的问题回写到功能点 JSON 和 HTML。
- 需求矛盾转成相关功能点的待确认项。
- 最终 `reviews/site/` 仍然必须是功能实现审查报告。
