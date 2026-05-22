# Planner Sub-agent Flow

## 目标

`feature-plan` 的实现规划阶段必须隔离主 session 和项目代码上下文。主 session 只做编排、状态推进和结构合并；具体功能点的项目代码检索、候选文件定位、函数级实现草案填写由功能块级 planner sub-agent 完成。

## 标准流程

1. 先生成 `requirement_points.json`。
2. 再由 agent 把需求点合并成稳定的 `feature_points/*.json` 基础字段。
3. 检查每个功能点的 `source_requirement_ids`、标题、摘要和用户可见行为已经成型；没有完成这一步时，不得进入功能块规划。
4. 在任何实现规划前，先基于已合并功能点生成 `feature_blocks.json`。
5. 基于 `feature_blocks.json` 初始化 `planner_state.json`。
6. 同时最多启动 3 个 planner sub-agent；性能确认足够时最多 4 个。
7. 每个 planner sub-agent 固定绑定一个功能块。
8. 主 session 每次只向 planner sub-agent 派发同一功能块中的一个功能点。
9. planner sub-agent 完成该功能点实现规划后，返回结构化 JSON。
10. 主 session 校验返回结构，写入对应 `feature_points/*.json`，再派发该功能块下一个功能点。
11. 功能块全部功能点完成后，主 session 关闭该 planner sub-agent。
12. 所有功能块完成后，再汇总 `artifact_registry.json`、`feature_dependencies.json`、HTML 和最终 review sub-agent 门禁。

禁止把原始 `requirement_points.json` 按关键词、标题或章节直接切片后交给 planner sub-agent。planner sub-agent 的输入必须是“已合并功能点 + 该功能点关联需求片段”，不是大批原始需求点。

## 主 Session 边界

主 session 只能保留轻量上下文：

- 功能点 ID、标题、摘要和关联需求点。
- 功能块 ID、标题、目的和功能点列表。
- planner sub-agent 返回的结构化结果摘要。
- 全局 artifact、依赖和完成状态。

主 session 不得批量读取项目代码作为候选上下文，不得把多个功能点的大段实现细节放进自身上下文，不得替 planner sub-agent 填写 `implementation_steps`、`implementation_sections` 或 `file_changes` 的语义内容。
主 session 也不得用脚本按关键词从原始需求点临时构造 planner 输入；功能点合并是 agent 语义步骤，必须先完成并写入 `feature_points/*.json`。

## 进度汇报

planner sub-agent 流程的用户可见汇报只能发生在功能块边界：

- 启动时汇报本轮 planner sub-agent 数量和功能块总数。
- 单个功能块全部功能点规划完成后，汇报 `功能块 <block-title> 实现规划完成（<done>/<total>）。`
- 所有功能块完成后，汇报即将汇总依赖并生成 HTML。
- 功能块阻塞时，汇报阻塞原因和下一步动作。

不得向用户汇报单个功能点内部的 `rg` 关键词、读取文件、工具报错重试或草案字段细节。此类信息必须写入 planner 结果 JSON 的 `searched_keywords`、`read_files_summary`、`project_evidence_summary` 或执行日志，只有用户点名要求查看时才展示。

## Planner Sub-agent 边界

planner sub-agent 必须自行检索项目代码：

- 优先使用 `rg` 定位入口、UI、Mgr、EventID、协议、配置和同类实现。
- 必要时使用 `CodeInspect` 或局部文件读取定位函数职责。
- 必要时查询 `memoryDB`，但低相关结果不能作为证据。
- 一次只处理主 session 派发的一个功能点。
- 只读取与当前功能点和当前功能块相关的代码。
- 输出必须列出检索关键词和读取文件摘要，便于主 session 审计成本。

planner sub-agent 不得把通用模板写成实现逻辑；证据不足时必须返回 `blocked_missing_evidence` 或在具体步骤内标记 `pending_resolution`。

## 输入包

主 session 给 planner sub-agent 的每次输入只包含：

- `block_id`
- `block_title`
- `block_purpose`
- `feature_point_id`
- `feature_point_title`
- `feature_point_summary`
- `source_requirement_ids`
- 只属于当前功能点的相关需求原文片段
- 当前功能块内已规划完成的功能点摘要
- 输出 JSON contract
- 检索预算：默认最多 8 个全文文件、20 个函数或符号摘要

不要传入完整需求文档、完整 HTML、完整历史对话、完整项目文件或其他功能块的实现细节。
不要传入未合并的大批需求点列表。若某功能点关联需求过多，主 session 应先重新评估功能点粒度，而不是把大量需求点直接塞给 planner sub-agent。

## 输出 JSON

planner sub-agent 每个功能点必须返回 JSON：

```json
{
  "feature_point_id": "fp-example",
  "status": "planned",
  "implementation_draft": {},
  "project_evidence_summary": [],
  "pending_questions": [],
  "artifact_changes": [],
  "searched_keywords": [],
  "read_files_summary": []
}
```

`status` 只能是 `planned` 或 `blocked_missing_evidence`。`planned` 状态必须包含 `implementation_draft`；`blocked_missing_evidence` 必须在 `pending_questions` 中写明缺少哪些证据和下一步查找方向。

## 队列工具

从 ny-harness 根目录执行：

```powershell
$env:PYTHONPATH = "skills/feature-plan/src"
python -m feature_plan_tools.planner_state init <output-dir> --max-active-blocks 3
python -m feature_plan_tools.planner_state validate <output-dir>
python -m feature_plan_tools.planner_state activate-block <output-dir> <block-id> <planner-agent-id>
python -m feature_plan_tools.planner_state next-feature <output-dir> <block-id>
python -m feature_plan_tools.planner_state accept-result <output-dir> <planner-result.json>
```

该工具只管理队列状态和结果形状，不判断实现语义。

## 销毁规则

功能块状态达到 `completed` 或 `blocked` 后，主 session 必须关闭对应 planner sub-agent。下一个功能块必须创建新的 planner sub-agent，不能复用旧功能块上下文。

## 最终审查

planner sub-agent 只负责生成单功能点实现草案。它不能替代最终 review sub-agent。最终 HTML 交付前仍必须按 `references/review-subagent.md` 执行质量门禁。
