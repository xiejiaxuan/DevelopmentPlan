---
name: requirement-map
description: 启发式需求分析；将用户文本、本地文件、DOCX/XMind 类导出或云文档内容拆成可恢复的粗粒度功能块，保留对应原文，再按单个 block 生成 HTML 细粒度需求审查报告、待确认点和 task-manager 候选 subTask 列表。
---

# requirement-map

## 职责

`requirement-map` 用于把需求整理成可审查、可恢复、可逐块细化的功能地图。

它负责：

- 一次性读取需求文档并归档 source units。
- 由 agent 启发式拆分粗粒度功能块。
- 每个 block 独立保存对应原文摘录，避免细粒度分析时重复导入完整需求文档。
- 为粗粒度 block 生成用户可读的需求理解、粗略设计和候选影响范围。
- 按单个 block 做细粒度分析，结合真实项目代码给出目标实现方式、当前进展、差距检查、建议动作和实施拆解。
- 记录并逐项询问待确认点。
- 待确认点完成后，把 task-manager 候选 subTask 列表写入 HTML 报告，等待用户最终确认。
- 为每次粗粒度或细粒度需求分析生成 HTML 审查报告，作为用户审视需求分析结果的唯一正式入口。

它不负责：

- 直接执行代码开发。
- 在用户确认前写入具体开发 subTask。
- 用脚本自动决定功能块。
- 用历史 feature-plan、task-plan、scratch 报告替代真实项目代码分析。
- 在主 session 中用大段文字分析替代 HTML 报告，让用户直接审视聊天正文中的需求分析结果。

## HTML 审查报告硬规则

`requirement-map` 的需求分析结果必须以 HTML 报告形式交付给用户审查。

- 粗粒度分析完成后，必须生成或更新 `overview.html`，并保证每个 block 有可打开的 HTML 页面。
- 细粒度分析完成后，必须生成或更新对应 `details/<block-id>-detail.html`，并在页面中展示目标实现方式、当前进展、差距检查、实施拆解、待确认点和候选 subTask。
- 如果分析内容被用户反馈修改，必须先更新 JSON/HTML artifact，再让用户继续审查。
- 主 session 不能把完整粗粒度或细粒度分析正文直接粘贴给用户作为审查材料。
- 主 session 只能提供 HTML 路径、极简摘要、待用户确认的问题和下一步选项；摘要不能替代 HTML 报告。
- 如果 HTML 渲染失败，必须先修复产物或明确阻塞，不能退化为聊天正文审查。

## 功能块用户显示规则

内部数据继续使用稳定 `block_id`，例如 `block-001`、`block-002`。但面向用户时，不要只用 `block-001` 称呼功能块。

- HTML、Markdown、task-manager group、主 session 简短提示和用户确认问题中，应优先使用 `功能块-<用户可读标题>`，例如 `功能块-代码骨架和状态流转`。
- `block_id` 只能作为辅助元信息展示，例如 `内部编号：block-001`，用于技术定位、文件名和 metadata。
- 当用户说“先看代码骨架和状态流转这块”“宴会流程那块”时，agent 应按用户可读标题匹配对应 block，不要求用户记住 `block-001`。
- `agent-blocks.json` 和 block/detail JSON 中仍然必须保留稳定 `block_id`；不要把 `block_id` 改成中文标题。
- 派生 block 同样遵守该规则：内部使用稳定 ID，用户侧展示 `功能块-<派生职责标题>`。

## 粗粒度分析规则

粗粒度 block 必须由当前 agent 或分析 sub-agent 判断。脚本只能用于提取文本、校验 schema、渲染 HTML、物化 agent-authored blocks；不允许 fallback 成脚本硬切分。

推荐流程：

1. 运行 `prepare-source` 读取 DOCX/text 输入，生成 `source.index.json` 和 `source.md`。
2. agent 读取 `source.md` 或 `source.index.json`。
3. agent 编写 `agent-blocks.json`。
4. 运行 `materialize` 或 `overview --blocks-json` 物化 block 文件和总览页面。
5. 校验 `overview.html` 和 block HTML 页面存在后，主 session 才能请求用户审查粗粒度分块。

粗粒度 block 应贴近用户理解，而不是按文字篇幅切分。大型系统的第一块通常应覆盖功能骨架、架构入口和整体状态流转，避免把第一块做成抽象业务目标或外部影响汇总。

不要设置固定 block 数上限。应按架构、页面流程、生命周期、玩法流程、协议/配置/NPC 等责任边界拆分。若后续细粒度分析发现某个 block 过大，可以生成 `derived_blocks` 补回总览。

## agent-blocks.json 要求

`agent-blocks.json` 必须由 agent 写入，schema 示例：

```json
{
  "schema_version": "requirement-map.agent-blocks.v1",
  "blocks": [
    {
      "block_id": "block-001",
      "sort_id": "01",
      "display_order": 10,
      "title": "功能骨架与状态流转",
      "category": "flow",
      "responsibility": "确认结婚系统的入口、生命周期状态和基础数据流。",
      "source_refs": ["P0001", "P0002", "P0008-P0012"],
      "source_summary": [
        "用户可读的需求摘要，不是原始表格单元格堆叠。"
      ],
      "coarse_design": {
        "main_flow": [],
        "key_states": [],
        "data_dependencies": [],
        "implementation_notes": []
      },
      "impact_files": {
        "likely": [],
        "possible": [],
        "unknown_roles": []
      },
      "risk_notes": [],
      "open_questions": []
    }
  ]
}
```

每个 block 必须包含：

- 稳定 `block_id`。
- `sort_id` 或 `display_order`，用于总览排序。
- 用户可读标题和职责；标题应描述职责，例如 `代码骨架和状态流转`，面向用户展示时会渲染为 `功能块-代码骨架和状态流转`。
- `source_refs`，指向 source units。
- `source_summary`，用于用户理解需求。
- `coarse_design`，用于展示粗略需求设计分析。
- 候选影响文件范围。
- 风险和待确认方向。

## 用户页面

HTML 默认面向用户，全中文显示，不展示内部审查意见、调试说明或 agent 过程。

总览页应展示：

- 功能块列表。
- 每块职责、粗略需求设计、候选文件影响、风险和待确认方向。
- 每块到细粒度页面的链接；未执行细粒度前，细粒度页面显示粗粒度内容。

block 页面应展示：

- 粗粒度阶段：粗略设计和整理后的需求摘要，原文摘录仅作为追溯材料。
- 细粒度阶段：按功能点合并展示目标实现方式、当前进展、差距检查、实施拆解、建议动作、证据文件和折叠的原文摘录。
- 页面顶部必须能返回 `../overview.html`。

## 细粒度分析规则

细粒度分析一次只处理一个 block。

输入应优先使用：

- 该 block 文件中的 `source_excerpt` 原文。
- 用户对该 block 的补充说明。
- 真实项目代码文件。

禁止使用：

- 旧 `feature-plan` 导出结果。
- 旧 `task-plan` 导出结果。
- 历史 scratch 报告。
- 仅基于聊天记忆的推断。

细粒度分析必须先从需求文本推导“目标实现方式”，再查看当前项目代码进展，最后做差距检查和实施拆解。不要从当前实现出发照搬代码现状。

完整 JSON 和页面结构见 [DETAIL_REPORT_CONTRACT.md](DETAIL_REPORT_CONTRACT.md)。

细粒度分析完成后，必须渲染对应 HTML 页面。用户审查细粒度分析、待确认点和候选 subTask 时，以该 HTML 页面为准；主 session 不得用聊天正文直接承载完整细粒度报告。

## 待确认点

初版细粒度分析完成后，如果存在 `open_questions`，不得直接导出 task-manager。

待确认点用于确认：

- 需求不明确点。
- 需求歧义。
- 关键数据结构。
- 协议或数据归属。
- 整体流程流转。
- 范围决策。
- 资源或 UI 依赖。

每个待确认点必须包含：

- `question`
- `impact`
- `recommendation`

agent 必须先向用户给出完整待确认点列表，再按顺序逐项询问。每次询问应提供推荐方案；用户跳过或不回答时，按推荐方案记录。

如果当前环境支持 Plan mode 和选项工具，优先使用选项工具：推荐方案、跳过并使用推荐方案、自定义回答。Skill 不能强制切换 Plan mode；不可用时用文字选项。

每次用户回答后，应更新细粒度报告中的确认结论，并立即询问下一个未确认问题，直到全部回答或跳过。

## block 调整和派生

细粒度分析可能发现粗粒度 block 需要调整：

- 如果当前 block 过大，应生成 `derived_blocks`。
- 原 block 的 `block_id` 保持不变。
- 新 block 使用独立 `block_id`、`sort_id` 和 `display_order`。
- 运行 `integrate-detail` 后，派生 block 应补回 `overview.html`。

如果用户修改了已有 block 的职责或范围，应生成 `block_updates`：

- 更新该 block 的标题、职责、source scope、摘要或影响范围。
- 将不再属于该 block 的旧范围移动到其他 block 或新 derived block。
- 不要把旧范围对应的待确认点、影响文件或 source refs 留在已修改 block 内。

## 候选 subTask 列表

所有待确认点处理完成后，agent 必须先把 task-manager 候选 subTask 列表写入细粒度 JSON 并渲染到对应 HTML 页面，供用户最终确认。

该列表只用于审阅，不能直接写入 task-manager。

候选列表需要包含：

- 稳定任务名。
- 目标。
- 已确认的需求口径或约束。
- 验收关注点。

任务名必须描述需求能力，不要描述当前实现缺口。

推荐：

- `社交入口与结婚页签`
- `婚前主界面状态展示`
- `婚后主页面基础展示`

避免：

- `修复 XXX`
- `补齐 XXX`
- `完善当前实现`
- `requirement-confirm`

默认不追加单独检视 subTask。整体检视属于 `task-executor` 的职责。

候选列表的确认语义必须在 HTML 页面和主 session 的简短提示中说清楚：用户确认该列表后，agent 可以把这些 subTask 写入 task-manager，并直接把同一 block 的开发任务包交给 `task-executor` 进入开发流程；不需要再追加一次“是否开始开发”的确认。

主 session 可以用极简文字提示用户“请审查 HTML 中的候选 subTask”，也可以列出候选任务名便于定位，但不得用聊天正文中的完整候选列表替代 HTML 审查。

## 写入 task-manager

粗粒度分析完成后，基础 block group 可以先写入 task-manager，作为需求分析分组。每个 group 至少包含一个 `requirement-detail` 入口任务。

`requirement-detail` 入口任务需要：

- `metadata.recommended_skill = "requirement-map"`
- `metadata.entry_mode = "detail"`
- `metadata.block_id`
- `metadata.block_artifact`
- `is_group_entry = true`

只有用户明确确认某个 block 的候选 subTask 列表后，才允许把该 block 的具体开发 subTask 写入同一 group。新增开发 subTask 应位于该 group 的 `requirement-detail` 入口之后，并保持 `delivery-test` 仍在整个 Task 末尾。写入后默认直接进入该 block 的 task-executor 开发流程，不再追加一次“是否开始开发”的确认；若用户只想写入任务但暂不执行，必须在确认候选列表时明确说明“先不执行”。

## 常用命令

在 ny-harness 仓库根目录运行。

读取需求源：

```bash
python skills/requirement-map/src/requirement_map/cli.py prepare-source \
  --objective-file input/objective.txt \
  --document-path path/to/requirement.docx \
  --output-dir output/requirement-map-demo
```

物化 agent-authored blocks：

```bash
python skills/requirement-map/src/requirement_map/cli.py materialize \
  --source-index output/requirement-map-demo/source.index.json \
  --blocks-json output/requirement-map-demo/agent-blocks.json \
  --output-dir output/requirement-map-demo
```

生成单个 block 的细粒度骨架：

```bash
python skills/requirement-map/src/requirement_map/cli.py detail \
  --block-file output/requirement-map-demo/blocks/block-001.json \
  --output-dir output/requirement-map-demo
```

从已有 JSON 重新渲染 HTML：

```bash
python skills/requirement-map/src/requirement_map/cli.py render-html \
  --output-dir output/requirement-map-demo
```

合并细粒度派生 block 或 block 更新：

```bash
python skills/requirement-map/src/requirement_map/cli.py integrate-detail \
  --output-dir output/requirement-map-demo \
  --detail-file output/requirement-map-demo/details/block-001-detail.json
```

校验产物：

```bash
python skills/requirement-map/src/requirement_map/cli.py validate output/requirement-map-demo
```

## 输出

- `source.index.json`：source units 归档。
- `source.md`：供 agent 阅读的人类可读 source units。
- `agent-blocks.json`：agent 编写的粗粒度功能块。
- `overview.json`：总览索引，不包含完整原文。
- `overview.md`：粗粒度分析 Markdown。
- `overview.html`：用户查看的总览页。
- `blocks/block-*.json`：单个 block 文件，包含 source excerpt。
- `blocks/block-*.md`：单个 block 的 Markdown 视图。
- `details/<block-id>-detail.json`：单 block 细粒度报告。
- `details/<block-id>-detail.html`：用户查看的细粒度页面。
- `task-manager/insert-groups.json`：task-manager group 和 group-entry subTask 写入计划。

## 测试

```bash
python -m pytest skills/requirement-map/tests/test_requirement_map.py -q
```
