"""Plan persistence helpers."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Optional

from plan_models import Plan, VariableCard
from storage.layout import OutputLayout


class PlanWriter:
    """Persist block-based plans as markdown, HTML, and machine-readable artifacts."""

    def __init__(self, base_dir: Optional[str] = None):
        self.project_root = Path(__file__).resolve().parents[3]
        default_base_dir = self.project_root / "output"
        self.base_dir = Path(base_dir) if base_dir else default_base_dir
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.layout = OutputLayout(self.base_dir)

    def save(self, plan: Plan, output_dir: Optional[str] = None) -> dict[str, str]:
        target_dir = Path(output_dir) if output_dir else self.layout.build_requirement_dir(plan)
        blocks_dir = target_dir / "blocks"
        blocks_dir.mkdir(parents=True, exist_ok=True)

        ir_path = target_dir / "requirement.ir.json"
        index_path = target_dir / "plan.index.json"
        legacy_index_path = target_dir / "plan.json"
        markdown_path = target_dir / "plan.md"
        html_path = target_dir / "plan.html"

        public_ir_path = self._public_path(ir_path)
        public_index_path = self._public_path(index_path)
        public_legacy_index_path = self._public_path(legacy_index_path)
        public_markdown_path = self._public_path(markdown_path)
        public_html_path = self._public_path(html_path)
        public_output_dir = self._public_path(target_dir)

        block_refs = []
        plan.block_paths = {}
        summary_by_id = {
            str(item.get("block_id", "")): item
            for item in (plan.document.block_summaries if plan.document else [])
            if isinstance(item, dict)
        }
        for block in plan.blocks:
            block_path = blocks_dir / f"{block.block_id}.json"
            block_html_path = blocks_dir / f"{block.block_id}.html"
            block_markdown_path = blocks_dir / f"{block.block_id}.md"
            block_rendered = json.dumps(block.to_dict(), ensure_ascii=False, indent=2)
            public_block_path = self._public_path(block_path)
            public_block_html_path = self._public_path(block_html_path)
            public_block_markdown_path = self._public_path(block_markdown_path)
            plan.block_paths[block.block_id] = public_block_path
            summary = summary_by_id.get(block.block_id, {})
            if summary is not None:
                summary["detail_html"] = f"blocks/{block.block_id}.html"
                summary["detail_markdown"] = f"blocks/{block.block_id}.md"
                summary["detail_json"] = f"blocks/{block.block_id}.json"
            block_html_rendered = self._build_block_html(plan, block, summary)
            block_markdown_rendered = self._build_block_markdown(plan, block, summary)
            self._assert_not_encoding_polluted(str(block_path), block_rendered)
            self._assert_not_encoding_polluted(str(block_html_path), block_html_rendered)
            self._assert_not_encoding_polluted(str(block_markdown_path), block_markdown_rendered)
            self._write_text(block_path, block_rendered)
            self._write_text(block_html_path, block_html_rendered)
            self._write_text(block_markdown_path, block_markdown_rendered)
            block_refs.append(
                {
                    "block_id": block.block_id,
                    "name": block.name,
                    "file": public_block_path,
                    "html": public_block_html_path,
                    "markdown": public_block_markdown_path,
                }
            )

        if plan.ir:
            self._write_text(ir_path, json.dumps(plan.ir.to_dict(), ensure_ascii=False, indent=2))

        index_payload = {
            "schema_version": "task-plan.v2",
            "objective": plan.objective,
            "complexity": plan.complexity,
            "reasoning": plan.reasoning,
            "files": plan.files,
            "total_steps": plan.total_steps,
            "requirement_input": plan.requirement_input.to_dict() if plan.requirement_input else None,
            "requirement_source": plan.requirement_source.to_dict() if plan.requirement_source else None,
            "document": plan.document.to_dict() if plan.document else None,
            "subtasks": [item.to_dict() for item in plan.subtasks],
            "confirmation_required": plan.confirmation_required,
            "confirmed": plan.confirmed,
            "stage": plan.stage,
            "corrections": plan.corrections.to_dict(),
            "artifacts": {
                "requirement_ir": public_ir_path,
                "blocks": block_refs,
                "markdown": public_markdown_path,
                "html": public_html_path,
            },
        }

        index_rendered = json.dumps(index_payload, ensure_ascii=False, indent=2)
        markdown_rendered = plan.to_markdown()
        html_rendered = self._build_html(plan)
        self._assert_not_encoding_polluted(str(index_path), index_rendered)
        self._assert_not_encoding_polluted(str(markdown_path), markdown_rendered)
        self._assert_not_encoding_polluted(str(html_path), html_rendered)
        self._write_text(index_path, index_rendered)
        self._write_text(legacy_index_path, index_rendered)

        plan.plan_doc_path = public_markdown_path
        plan.plan_html_path = public_html_path
        plan.plan_json_path = public_legacy_index_path
        plan.plan_index_path = public_index_path
        plan.output_dir = public_output_dir
        plan.ir_path = public_ir_path

        self._write_text(markdown_path, markdown_rendered)
        self._write_text(html_path, html_rendered)

        return {
            "markdown_path": public_markdown_path,
            "html_path": public_html_path,
            "json_path": public_legacy_index_path,
            "index_json_path": public_index_path,
            "ir_path": public_ir_path,
            "blocks_dir": self._public_path(blocks_dir),
        }

    def load(self, json_path: str) -> Plan:
        path = Path(json_path)
        if not path.is_absolute():
            path = self.project_root / path
        data = json.loads(path.read_text(encoding="utf-8"))
        artifacts = data.get("artifacts", {})
        if artifacts:
            ir_path = self._resolve(artifacts.get("requirement_ir", ""), path.parent)
            ir_data = json.loads(ir_path.read_text(encoding="utf-8")) if ir_path.exists() else None
            block_items = []
            block_paths = {}
            for item in artifacts.get("blocks", []):
                block_path = self._resolve(item.get("file", ""), path.parent)
                if block_path.exists():
                    block_items.append(json.loads(block_path.read_text(encoding="utf-8")))
                    block_paths[item.get("block_id", "")] = item.get("file", "")
            data["requirement_ir"] = ir_data
            data["blocks"] = block_items
            data["ir_path"] = artifacts.get("requirement_ir", "")
            data["plan_index_path"] = self._public_path(path if path.name == "plan.index.json" else path.parent / "plan.index.json")
            data["plan_json_path"] = self._public_path(path if path.name == "plan.json" else path.parent / "plan.json")
            data["block_paths"] = block_paths
            data["plan_doc_path"] = artifacts.get("markdown", "")
            data["plan_html_path"] = artifacts.get("html", "")
            data["output_dir"] = self._public_path(path.parent)
        return Plan.from_dict(data)

    def _assert_not_encoding_polluted(self, label: str, text: str) -> None:
        if "\ufffd" in text or "????" in text:
            raise ValueError(
                f"{label} appears to contain encoding pollution. "
                "Do not pass Chinese IL/JSON/Python snippets through PowerShell pipes; "
                "write UTF-8 files and rerun materialize."
            )

    def _write_text(self, path: Path, text: str) -> None:
        data = text.encode("utf-8")
        if data.startswith(b"\xef\xbb\xbf"):
            raise ValueError(f"{path} would be written with a UTF-8 BOM.")
        path.write_bytes(data)

    def _public_path(self, path: Path) -> str:
        resolved = path.resolve()
        try:
            return resolved.relative_to(self.project_root).as_posix()
        except ValueError:
            return str(resolved)

    def _resolve(self, value: str, base_dir: Path) -> Path:
        candidate = Path(value)
        if candidate.is_absolute():
            return candidate
        project_candidate = self.project_root / value
        if project_candidate.exists():
            return project_candidate
        return base_dir / value

    def _build_html(self, plan: Plan) -> str:
        document = plan.document
        if document is None:
            return self._wrap_html(plan.objective, "<p>尚未生成评审内容。</p>")

        title = (
            (plan.requirement_input.title if plan.requirement_input else "")
            or (plan.requirement_source.title if plan.requirement_source else "")
            or document.feature_goal
            or plan.objective
        )
        metrics = {
            "复杂度": plan.complexity,
            "交付块": str(len(plan.blocks)),
            "候选文件": str(len(document.file_changes)),
            "待确认": str(len(document.open_questions)),
            "风险": str(len(document.risks)),
        }
        sections = [
            self._hero(title, document.feature_goal or document.business_goal or plan.objective, metrics, document.trigger_entry),
            self._section("文档信息", self._info_grid(document.info_items)) if document.info_items else "",
            self._section("需求摘要", self._summary_grid(document)),
            self._section("轻量交付计划", self._block_cards(document.block_summaries)),
            self._section("候选文件改动", self._file_cards(document.file_changes)),
            self._section("关键影响", self._impact_grid(document.impact_analysis)),
            self._section("风险与待确认", self._risk_panels(document)),
        ]
        return self._wrap_html(title, "".join(section for section in sections if section))

    def _wrap_html(self, title: str, body: str) -> str:
        return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(title)}</title>
  <style>
    :root {{
      --bg: #f6f1e8; --panel: #fffdf8; --ink: #1d1b18; --muted: #6b6258; --line: #d8cfc2; --accent: #8d5b2b; --accent-soft: #f3e3ce; --shadow: 0 10px 30px rgba(77, 58, 35, 0.08);
    }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; background: radial-gradient(circle at top right, rgba(141, 91, 43, 0.09), transparent 24%), linear-gradient(180deg, #fbf7f1 0%, var(--bg) 100%); color: var(--ink); font: 15px/1.6 "Microsoft YaHei", "PingFang SC", "Segoe UI", sans-serif; }}
    .page {{ width: min(1480px, calc(100vw - 40px)); margin: 24px auto 48px; }}
    .hero, .panel, .card, .diagram, table {{ background: var(--panel); border: 1px solid var(--line); border-radius: 18px; box-shadow: var(--shadow); }}
    .hero {{ padding: 28px; }}
    .hero h1 {{ margin: 0 0 10px; font-size: 30px; line-height: 1.2; }}
    .hero p {{ margin: 0; color: var(--muted); }}
    .metrics, .grid, .impact-grid, .hero-grid {{ display: grid; gap: 16px; }}
    .hero-grid {{ grid-template-columns: 1.6fr 1fr; }}
    .metrics {{ grid-template-columns: repeat(5, minmax(0, 1fr)); margin-top: 18px; }}
    .metric, .meta-card {{ padding: 16px; border-radius: 14px; background: linear-gradient(180deg, #fffdfa 0%, #f9f1e6 100%); border: 1px solid var(--line); }}
    .metric span, .meta-card span {{ display: block; color: var(--muted); font-size: 12px; margin-bottom: 6px; }}
    .metric strong, .meta-card strong {{ font-size: 18px; word-break: break-word; }}
    section {{ margin-top: 18px; }}
    .panel {{ padding: 18px; }}
    h2 {{ margin: 0 0 12px; font-size: 20px; }}
    h3 {{ margin: 0 0 10px; font-size: 16px; }}
    .grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
    .impact-grid {{ grid-template-columns: repeat(4, minmax(0, 1fr)); }}
    .card-grid {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }}
    .card, .diagram {{ padding: 16px; }}
    a {{ color: var(--accent); font-weight: 700; text-decoration: none; }}
    a:hover {{ text-decoration: underline; }}
    .actions {{ margin-top: 14px; display: flex; gap: 10px; flex-wrap: wrap; }}
    .button-link {{ display: inline-flex; align-items: center; justify-content: center; min-height: 34px; padding: 6px 12px; border-radius: 8px; border: 1px solid var(--accent); background: #fff7ee; color: var(--accent); }}
    .badge {{ display: inline-flex; align-items: center; padding: 3px 10px; border-radius: 999px; font-size: 12px; font-weight: 700; background: var(--accent-soft); color: var(--accent); margin-right: 8px; margin-bottom: 6px; }}
    .muted {{ color: var(--muted); }}
    ul {{ margin: 0; padding-left: 18px; }}
    li + li {{ margin-top: 6px; }}
    table {{ width: 100%; border-collapse: collapse; overflow: hidden; }}
    th, td {{ text-align: left; padding: 12px 14px; border-bottom: 1px solid var(--line); vertical-align: top; }}
    th {{ background: #f2e7da; font-size: 13px; }}
    tr:last-child td {{ border-bottom: none; }}
    .kv {{ display: grid; gap: 10px; margin-top: 10px; }}
    .kv strong {{ display: block; margin-bottom: 4px; font-size: 13px; }}
    .diagram {{ position: relative; width: 100%; max-width: 100%; min-width: 0; height: min(620px, 72vh); overflow: auto; cursor: grab; user-select: none; overscroll-behavior: contain; }}
    .grid > .diagram {{ min-width: 0; }}
    .diagram.dragging {{ cursor: grabbing; }}
    .diagram-tools {{ position: sticky; top: 0; left: 0; z-index: 3; display: inline-flex; align-items: center; gap: 6px; margin-bottom: 10px; padding: 6px; border: 1px solid var(--line); border-radius: 10px; background: rgba(255, 253, 248, 0.94); box-shadow: var(--shadow); cursor: default; }}
    .diagram-tools button {{ width: 32px; height: 30px; border: 1px solid var(--line); border-radius: 8px; background: #fff7ee; color: var(--accent); font-size: 18px; font-weight: 700; line-height: 1; cursor: pointer; }}
    .diagram-tools span {{ min-width: 48px; text-align: center; color: var(--muted); font-size: 12px; font-weight: 700; }}
    .diagram pre.mermaid {{ margin: 0; width: max-content; min-width: 1120px; min-height: 420px; background: #fcfaf6; border: 1px solid #eadfce; border-radius: 14px; padding: 16px; transform-origin: top left; }}
    .diagram pre.mermaid svg {{ max-width: none !important; min-width: 1120px; height: auto; }}
    .file-uml {{ height: min(760px, 78vh); }}
    .uml-board {{ position: relative; width: max-content; min-width: 1180px; display: grid; grid-auto-flow: column; grid-auto-columns: 340px; align-items: start; gap: 32px; padding: 18px; transform-origin: top left; }}
    .uml-layer {{ position: relative; z-index: 2; display: flex; flex-direction: column; gap: 18px; }}
    .uml-layer-title {{ width: 320px; text-align: center; color: var(--muted); font-size: 13px; font-weight: 800; }}
    .uml-class {{ width: 320px; min-height: 188px; background: #f7e4cf; border: 1.5px solid var(--accent); color: #1d1b18; box-shadow: 0 10px 18px rgba(77, 58, 35, 0.08); }}
    .uml-title {{ padding: 12px 14px; border-bottom: 1.5px solid var(--accent); text-align: center; font-size: 16px; font-weight: 800; }}
    .uml-section {{ min-height: 44px; padding: 10px 12px; border-bottom: 1.5px solid var(--accent); }}
    .uml-section:last-child {{ border-bottom: none; }}
    .uml-line {{ margin: 0; font-size: 14px; line-height: 1.45; word-break: break-word; }}
    .uml-line + .uml-line {{ margin-top: 7px; }}
    .uml-empty {{ color: var(--muted); }}
    .uml-edges {{ position: absolute; inset: 0; z-index: 1; width: 100%; height: 100%; pointer-events: none; overflow: visible; }}
    .uml-edge {{ stroke: var(--accent); stroke-width: 1.6; fill: none; opacity: 0.82; }}
    .uml-edge-label {{ fill: #5f4125; font-size: 13px; font-weight: 700; paint-order: stroke; stroke: #fff8ed; stroke-width: 4px; stroke-linejoin: round; }}
    .note {{ margin-bottom: 14px; padding: 14px 16px; background: #fffaf2; border: 1px solid var(--line); border-radius: 10px; color: var(--muted); }}
    @media (max-width: 1100px) {{ .hero-grid, .metrics, .grid, .impact-grid, .card-grid {{ grid-template-columns: 1fr; }} }}
  </style>
  <script type="module">
    import mermaid from 'https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.esm.min.mjs';
    mermaid.initialize({{ startOnLoad: true, theme: 'base', themeVariables: {{ primaryColor: '#f5e3cf', primaryTextColor: '#1d1b18', primaryBorderColor: '#8d5b2b', lineColor: '#8d5b2b', secondaryColor: '#fff9f2', tertiaryColor: '#fbf4ea', fontFamily: 'Microsoft YaHei, PingFang SC, Segoe UI, sans-serif', fontSize: '17px' }} }});
    const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
    const applyZoom = (pane, nextScale) => {{
      const scale = clamp(nextScale, 0.6, 2.4);
      pane.dataset.scale = String(scale);
      const pre = pane.querySelector('.diagram-content, pre.mermaid');
      const label = pane.querySelector('[data-zoom-label]');
      if (pre) pre.style.zoom = String(scale);
      if (label) label.textContent = `${{Math.round(scale * 100)}}%`;
      requestAnimationFrame(drawUmlEdges);
    }};
    const drawUmlEdges = () => {{
      for (const board of document.querySelectorAll('.uml-board')) {{
        const svg = board.querySelector('.uml-edges');
        if (!svg) continue;
        const boardRect = board.getBoundingClientRect();
        const scale = Number(board.closest('.diagram')?.dataset.scale || 1) || 1;
        const width = Math.max(board.scrollWidth, boardRect.width / scale);
        const height = Math.max(board.scrollHeight, boardRect.height / scale);
        svg.setAttribute('viewBox', `0 0 ${{width}} ${{height}}`);
        svg.innerHTML = "<defs><marker id='arrow' markerWidth='8' markerHeight='8' refX='7' refY='4' orient='auto' markerUnits='strokeWidth'><path d='M0,0 L8,4 L0,8 z' fill='#8d5b2b' /></marker></defs>";
        for (const edge of board.querySelectorAll('.uml-edge-data')) {{
          const from = board.querySelector(`[data-file-index="${{edge.dataset.from}}"]`);
          const to = board.querySelector(`[data-file-index="${{edge.dataset.to}}"]`);
          if (!from || !to) continue;
          const fr = from.getBoundingClientRect();
          const tr = to.getBoundingClientRect();
          const x1 = (fr.left - boardRect.left + fr.width) / scale;
          const y1 = (fr.top - boardRect.top + fr.height / 2) / scale;
          const x2 = (tr.left - boardRect.left) / scale;
          const y2 = (tr.top - boardRect.top + tr.height / 2) / scale;
          const midX = (x1 + x2) / 2;
          const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
          path.setAttribute('class', 'uml-edge');
          path.setAttribute('marker-end', 'url(#arrow)');
          path.setAttribute('d', `M${{x1}},${{y1}} C${{midX}},${{y1}} ${{midX}},${{y2}} ${{x2}},${{y2}}`);
          svg.appendChild(path);
          const label = document.createElementNS('http://www.w3.org/2000/svg', 'text');
          label.setAttribute('class', 'uml-edge-label');
          label.setAttribute('x', String((x1 + x2) / 2));
          label.setAttribute('y', String((y1 + y2) / 2 - 8));
          label.setAttribute('text-anchor', 'middle');
          label.textContent = edge.dataset.label || '依赖';
          svg.appendChild(label);
        }}
      }}
    }};
    window.addEventListener('load', drawUmlEdges);
    window.addEventListener('resize', drawUmlEdges);
    for (const pane of document.querySelectorAll('.diagram')) {{
      let active = false, startX = 0, startY = 0, left = 0, top = 0;
      applyZoom(pane, 1);
      pane.querySelector('[data-zoom-in]')?.addEventListener('click', (event) => {{
        event.stopPropagation();
        applyZoom(pane, Number(pane.dataset.scale || 1) + 0.15);
      }});
      pane.querySelector('[data-zoom-out]')?.addEventListener('click', (event) => {{
        event.stopPropagation();
        applyZoom(pane, Number(pane.dataset.scale || 1) - 0.15);
      }});
      pane.querySelector('[data-zoom-reset]')?.addEventListener('click', (event) => {{
        event.stopPropagation();
        applyZoom(pane, 1);
      }});
      pane.addEventListener('wheel', (event) => {{
        if (!event.ctrlKey && !event.metaKey) return;
        event.preventDefault();
        const delta = event.deltaY < 0 ? 0.1 : -0.1;
        applyZoom(pane, Number(pane.dataset.scale || 1) + delta);
      }}, {{ passive: false }});
      pane.addEventListener('pointerdown', (event) => {{
        if (event.target.closest('.diagram-tools')) return;
        active = true; pane.classList.add('dragging'); pane.setPointerCapture(event.pointerId);
        startX = event.clientX; startY = event.clientY; left = pane.scrollLeft; top = pane.scrollTop;
      }});
      pane.addEventListener('pointermove', (event) => {{
        if (!active) return;
        pane.scrollLeft = left - (event.clientX - startX);
        pane.scrollTop = top - (event.clientY - startY);
      }});
      const end = () => {{ active = false; pane.classList.remove('dragging'); }};
      pane.addEventListener('pointerup', end);
      pane.addEventListener('pointercancel', end);
      pane.addEventListener('pointerleave', end);
    }}
  </script>
</head>
<body><div class="page">{body}</div></body>
</html>"""

    def _build_block_html(self, plan: Plan, block, summary: dict) -> str:
        document = plan.document
        title = f"{block.name} - 交付计划"
        summary = summary or {}
        variable_names = set(summary.get("variable_names", []))
        stage_names = set(summary.get("stage_names", []))
        block_refs = set(block.requirement_refs or summary.get("requirement_refs", []))
        variables = self._related_variables(plan, block, variable_names, block_refs)
        ui_items = self._related_ui_items(plan, summary, stage_names, block_refs)
        code_items = self._related_code_items(plan, block)
        protocols = self._related_protocol_items(plan, block, variables)
        configs = self._related_config_items(plan, block, block_refs)
        redpoints = self._related_redpoint_items(plan, summary, block_refs)
        file_changes = block.file_changes
        impact = block.impact_analysis
        metrics = {
            "原文覆盖": str(len(block.requirement_refs)),
            "文件": str(len(file_changes)),
            "风险": str(len(block.risks)),
            "待确认": str(len(summary.get("open_questions", []))),
        }
        sections = [
            self._block_nav(),
            self._hero(title, block.goal or block.summary or plan.objective, metrics, ""),
            self._section("Block 目标与边界", self._block_scope_panel(block, summary)),
            self._section("交付说明", self._block_detail_section_panel(block.detail_sections)),
            self._section("涉及文件", self._file_cards(file_changes)),
            self._section("旧功能影响", self._impact_grid(impact)) if impact else "",
            self._section("风险、假设与验证重点", self._block_risk_panel(block)),
        ]
        return self._wrap_html(title, "".join(section for section in sections if section))

    def _build_block_markdown(self, plan: Plan, block, summary: dict) -> str:
        summary = summary or {}
        variable_names = set(summary.get("variable_names", []))
        stage_names = set(summary.get("stage_names", []))
        block_refs = set(block.requirement_refs or summary.get("requirement_refs", []))
        variables = self._related_variables(plan, block, variable_names, block_refs)
        ui_items = self._related_ui_items(plan, summary, stage_names, block_refs)
        code_items = self._related_code_items(plan, block)
        protocols = self._related_protocol_items(plan, block, variables)
        configs = self._related_config_items(plan, block, block_refs)
        file_changes = block.file_changes
        lines = [
            f"# {block.name} - 交付计划",
            "",
            f"- Block ID: `{block.block_id}`",
            f"- 目标: {block.goal}",
            f"- 摘要: {block.summary or summary.get('summary', '')}",
            f"- 原文覆盖: {len(block.requirement_refs)} 条",
            "",
            "## 范围",
            *[f"- {item}" for item in block.scope],
            "",
            "## 非范围",
            *[f"- {item}" for item in block.out_of_scope],
            "",
            "## 交付说明",
            *self._block_detail_section_markdown(block.detail_sections),
            "",
            "## 涉及文件",
            *[f"- `{self._file_display_name(item)}`: {item.responsibility}" for item in file_changes],
            "",
            "## 风险",
            *[f"- {item}" for item in block.risks],
            "",
        ]
        lines.extend(
            [
                "",
                "## 风险、假设与验证重点",
                *[f"- 风险: {item}" for item in block.risks],
                *[f"- 待确认: {item}" for item in block.open_questions],
                *[f"- 默认假设: {item}" for item in block.default_assumptions],
                *[f"- 测试关注: {getattr(item, 'description', str(item))}" for item in block.test_concerns],
                "",
            ]
        )
        return "\n".join(lines)

    def _block_nav(self) -> str:
        return "<div class='note'><a href='../plan.html'>返回整体 Plan</a></div>"

    def _block_scope_panel(self, block, summary: dict) -> str:
        return (
            "<div class='grid'>"
            f"<div class='card'><h3>目标</h3><p>{html.escape(block.goal)}</p></div>"
            f"<div class='card'><h3>摘要</h3><p>{html.escape(block.summary or str(summary.get('summary', '')))}</p></div>"
            f"<div class='card'><h3>原文覆盖</h3><p>{len(block.requirement_refs)} 条需求事实已映射到该 block。</p></div>"
            f"<div class='card'><h3>原文章节</h3>{self._list(block.section_titles)}</div>"
            f"<div class='card'><h3>范围</h3>{self._list(block.scope)}</div>"
            f"<div class='card'><h3>非范围</h3>{self._list(block.out_of_scope)}</div>"
            "</div>"
        )

    def _block_design_panel(self, block, summary: dict) -> str:
        return "<div class='card-grid'>" + "".join(
            f"<article class='card'><h3>{html.escape(title)}</h3>{self._list(values)}</article>"
            for title, values in [
                ("关键动作", summary.get("key_actions", [])),
                ("依赖关系", block.dependencies),
                ("旧功能影响", block.affected_existing_behavior),
            ]
        ) + "</div>"

    def _block_detail_section_panel(self, sections: list[dict]) -> str:
        if not sections:
            return "<p class='muted'>该 block 未提供细节编排。需要在 IL 第三步补充 detail_sections，避免只剩摘要。</p>"
        rendered = []
        for section in sections:
            if not isinstance(section, dict):
                continue
            items = []
            for item in section.get("items", []):
                if isinstance(item, dict):
                    text = str(item.get("text", "")).strip()
                else:
                    text = str(item).strip()
                if text:
                    items.append(text)
            notes = [str(item).strip() for item in section.get("design_notes", []) if str(item).strip()]
            checks = [str(item).strip() for item in section.get("acceptance_checks", []) if str(item).strip()]
            rendered.append(
                "<article class='card'>"
                f"<div class='badge'>{html.escape(str(section.get('section_type', 'detail')))}</div>"
                f"<h3>{html.escape(str(section.get('title', '未命名细节')))}</h3>"
                f"<div class='kv'><div><strong>需求事实</strong>{self._list(items)}</div>"
                f"<div><strong>设计备注</strong>{self._list(notes)}</div>"
                f"<div><strong>验收关注</strong>{self._list(checks)}</div></div>"
                "</article>"
            )
        return "<div class='note'>这里展示第三步对第二步候选信号和原子需求的 block 内编排。每条需求事实应保持独立，不用摘要替代。</div><div class='card-grid'>" + "".join(rendered) + "</div>"

    def _block_detail_section_markdown(self, sections: list[dict]) -> list[str]:
        if not sections:
            return ["- 未提供 detail_sections；需要在 IL 第三步补充细节编排。"]
        lines: list[str] = []
        for section in sections:
            if not isinstance(section, dict):
                continue
            lines.append(f"### {section.get('title', '未命名细节')}")
            for item in section.get("items", []):
                text = item.get("text", "") if isinstance(item, dict) else str(item)
                if str(text).strip():
                    lines.append(f"- {text}")
            for note in section.get("design_notes", []):
                if str(note).strip():
                    lines.append(f"- 设计备注：{note}")
            for check in section.get("acceptance_checks", []):
                if str(check).strip():
                    lines.append(f"- 验收关注：{check}")
            lines.append("")
        return lines

    def _block_design_lines(self, block, summary: dict) -> list[str]:
        names = summary.get("variable_names", [])
        ui_units = summary.get("ui_units", [])
        stages = summary.get("stage_names", [])
        lines = []
        if block.scope:
            lines.append("先按范围项拆出玩家可感知流程，再把非范围项作为实现边界，避免把未确认内容写进开发目标。")
        if stages:
            lines.append(f"以 {', '.join(stages)} 作为本 block 的主流程状态锚点，进入、退出和展示都围绕这些状态组织。")
        if names:
            lines.append(f"以 {', '.join(names)} 作为数据建模核心，分别确认初始化来源、变化点、用途和展示点。")
        if ui_units:
            lines.append(f"界面层优先落到 {', '.join(ui_units)}，保证入口、反馈和可操作项与状态一致。")
        if block.file_changes:
            lines.append("文件职责按数据、逻辑、界面和配置分层落点，详情见涉及文件与代码职责。")
        if block.affected_existing_behavior:
            lines.append("实现前需要先检查旧入口、旧红点、旧协议或旧引导，避免新状态覆盖已有行为。")
        return lines or ["围绕该 block 的目标、范围、变量和界面入口建立实现顺序，先收敛数据状态，再补齐 UI 与协议联动。"]

    def _block_stage_table(self, block) -> str:
        if not block.stage_decisions:
            return "<p class='muted'>该 block 未提炼独立状态。</p>"
        rows = "".join(
            "<tr>"
            f"<td>{html.escape(item.name)}</td>"
            f"<td>{html.escape(item.stage_type)}</td>"
            f"<td>{html.escape(item.enter_condition or '未提炼')}</td>"
            f"<td>{html.escape(item.exit_condition or '未提炼')}</td>"
            f"<td>{html.escape(item.player_signal or item.reason)}</td>"
            "</tr>"
            for item in block.stage_decisions
        )
        return f"<table><thead><tr><th>状态</th><th>类型</th><th>进入条件</th><th>退出条件</th><th>玩家感知</th></tr></thead><tbody>{rows}</tbody></table>"

    def _protocol_config_panel(self, protocols, configs) -> str:
        def field_lines(fields) -> list[str]:
            rendered = []
            for field in fields or []:
                if isinstance(field, dict):
                    name = str(field.get("name", "")).strip()
                    ftype = str(field.get("type", "")).strip()
                    purpose = str(field.get("purpose", "")).strip()
                    default = str(field.get("default_or_source", "") or field.get("source", "")).strip()
                    rendered.append(" / ".join(part for part in [name, ftype, purpose, default] if part))
                else:
                    rendered.append(str(field))
            return rendered

        protocol_cards = "".join(
            "<article class='card'>"
            f"<h3>{html.escape(item.name)}</h3>"
            f"<div class='badge'>{html.escape(item.direction)}</div>"
            f"<p>{html.escape(item.description)}</p>"
            f"<div class='kv'><div><strong>触发</strong><p>{html.escape(item.trigger)}</p></div>"
            f"<div><strong>变更变量</strong>{self._list(item.changed_variables)}</div>"
            f"<div><strong>Request Fields</strong>{self._list(field_lines(item.request_fields))}</div>"
            f"<div><strong>Response Fields</strong>{self._list(field_lines(item.response_fields))}</div>"
            f"<div><strong>Push Fields</strong>{self._list(field_lines(item.push_fields))}</div>"
            f"<div><strong>Handlers</strong>{self._list(item.handlers)}</div>"
            f"<div><strong>Error States</strong>{self._list(item.error_states)}</div></div>"
            "</article>"
            for item in protocols
        )
        config_cards = "".join(
            "<article class='card'>"
            f"<h3>{html.escape(str(item.get('name', item.get('table', '配置项'))))}</h3>"
            f"<p>{html.escape(str(item.get('purpose', item.get('description', ''))))}</p>"
            f"<div class='kv'><div><strong>Owner Blocks</strong>{self._list(item.get('owner_blocks', []))}</div>"
            f"<div><strong>Fields</strong>{self._list(field_lines(item.get('fields', item.get('columns', []))))}</div>"
            f"<div><strong>Validation</strong>{self._list(item.get('validation_notes', []))}</div></div>"
            "</article>"
            for item in configs
            if isinstance(item, dict)
        )
        if not protocol_cards and not config_cards:
            return "<p class='muted'>该 block 未提炼独立协议或配置项。</p>"
        return "<div class='card-grid'>" + protocol_cards + config_cards + "</div>"

    def _block_risk_panel(self, block) -> str:
        tests = []
        for item in block.test_concerns:
            if hasattr(item, "to_dict"):
                data = item.to_dict()
                tests.append(f"{data.get('target', data.get('name', '测试项'))}: {data.get('description', data.get('concern', ''))}")
            else:
                tests.append(str(item))
        return "<div class='grid'>" + "".join(
            f"<div class='card'><h3>{html.escape(title)}</h3>{self._list(values)}</div>"
            for title, values in [
                ("风险", block.risks),
                ("待确认", block.open_questions),
                ("默认假设", block.default_assumptions),
                ("测试关注", tests),
            ]
        ) + "</div>"

    def _block_diagram_panel(self, block) -> str:
        diagrams = [
            ("业务流程", block.diagrams.business_flow),
            ("文件职责", block.diagrams.file_structure),
            ("变量时序", block.diagrams.variable_sequence),
        ]
        rendered = [
            f"<article class='diagram'><h3>{html.escape(title)}</h3>{self._diagram_toolbar()}<pre class='mermaid'>{html.escape(body)}</pre></article>"
            for title, body in diagrams
            if body
        ]
        return "<p class='muted'>该 block 未生成独立图。</p>" if not rendered else "<div class='grid'>" + "".join(rendered) + "</div>"

    def _related_variables(self, plan: Plan, block, variable_names: set[str], block_refs: set[str]) -> list[VariableCard]:
        candidates = list(block.variable_cards)
        if plan.document:
            candidates.extend(plan.document.variable_cards)
        seen = set()
        related = []
        for card in candidates:
            if card.name in seen:
                continue
            if card in block.variable_cards or card.name in variable_names:
                related.append(card)
                seen.add(card.name)
        return related

    def _related_ui_items(self, plan: Plan, summary: dict, stage_names: set[str], block_refs: set[str]) -> list[dict]:
        if not plan.document:
            return []
        ui_names = set(summary.get("ui_units", []))
        related = []
        for item in plan.document.ui_plan:
            if not isinstance(item, dict):
                continue
            related_blocks = set(item.get("related_blocks", []) or item.get("owner_blocks", []))
            if item.get("name") in ui_names or related_blocks.intersection({summary.get("block_id", ""), summary.get("name", "")}):
                related.append(item)
        return related

    def _related_code_items(self, plan: Plan, block) -> list[dict]:
        if not plan.document:
            return []
        block_id = block.block_id
        block_name = block.name
        related = []
        for item in plan.document.code_file_plan:
            if not isinstance(item, dict):
                continue
            related_blocks = item.get("related_blocks", [])
            if block_id in related_blocks or block_name in related_blocks:
                related.append(item)
        if related:
            return related
        file_paths = {item.path for item in block.file_changes}
        return [
            item
            for item in plan.document.code_file_plan
            if isinstance(item, dict) and (item.get("path") in file_paths or item.get("name") in file_paths)
        ]

    def _related_protocol_items(self, plan: Plan, block, variables: list[VariableCard]):
        if not plan.document:
            return []
        related = []
        block_keys = {block.block_id, block.name}
        local_protocols = list(block.protocol_recommendations)
        for item in plan.document.protocol_recommendations:
            related_blocks = set(getattr(item, "related_blocks", []) or [])
            if related_blocks.intersection(block_keys):
                related.append(item)
        if local_protocols:
            for item in local_protocols:
                if all(existing.name != item.name for existing in related):
                    related.append(item)
        return related

    def _related_config_items(self, plan: Plan, block, block_refs: set[str]) -> list[dict]:
        if not plan.document:
            return []
        related = []
        block_keys = {block.block_id, block.name}
        for item in plan.document.recommended_configs:
            if not isinstance(item, dict):
                continue
            owner_blocks = set(item.get("owner_blocks", []) or item.get("related_blocks", []))
            if owner_blocks.intersection(block_keys):
                related.append(item)
        return related

    def _related_redpoint_items(self, plan: Plan, summary: dict, block_refs: set[str]) -> list[dict]:
        if not plan.document:
            return []
        variable_names = set(summary.get("variable_names", []))
        ui_names = set(summary.get("ui_units", []))
        related = []
        for item in plan.document.redpoint_cards:
            if not isinstance(item, dict):
                continue
            refs = set(item.get("requirement_refs", []))
            affected_ui = set(item.get("affected_ui", []))
            related_rules = set(item.get("related_rules", []))
            if refs.intersection(block_refs) or affected_ui.intersection(ui_names) or related_rules.intersection(variable_names):
                related.append(item)
        return related

    def _hero(self, title: str, subtitle: str, metrics: dict[str, str], trigger_entry: str) -> str:
        metric_cards = "".join(f"<div class='metric'><span>{html.escape(label)}</span><strong>{html.escape(value)}</strong></div>" for label, value in metrics.items())
        meta_cards = "".join(
            f"<div class='meta-card'><span>{html.escape(label)}</span><strong>{html.escape(value)}</strong></div>"
            for label, value in [("入口", trigger_entry or "待确认"), ("审查对象", "最终需求规划结果")]
        )
        return f"<section class='hero'><div class='hero-grid'><div><h1>{html.escape(title)}</h1><p>{html.escape(subtitle)}</p></div><div class='grid'>{meta_cards}</div></div><div class='metrics'>{metric_cards}</div></section>"

    def _section(self, title: str, body: str) -> str:
        return f"<section><div class='panel'><h2>{html.escape(title)}</h2>{body}</div></section>"

    def _list(self, items) -> str:
        values = [str(item) for item in list(items or []) if str(item).strip()]
        return "<p class='muted'>无</p>" if not values else "<ul>" + "".join(f"<li>{html.escape(item)}</li>" for item in values) + "</ul>"

    def _info_grid(self, items) -> str:
        values = list(items or [])
        if not values:
            return "<p class='muted'>无文档信息。</p>"
        cards = []
        for item in values:
            cards.append(
                "<div class='card'>"
                f"<h3>{html.escape(str(item.get('label', '信息')))}</h3>"
                f"<p>{html.escape(str(item.get('value', '')))}</p>"
                "</div>"
            )
        return "<div class='grid'>" + "".join(cards) + "</div>"

    def _summary_grid(self, document) -> str:
        cards = [
            ("已明确需求", self._list(document.structured_requirement.explicit_requirements)),
            ("AI 推测", self._list(document.structured_requirement.inferred_requirements + document.structured_requirement.default_assumptions)),
            ("待确认项", self._list(document.open_questions)),
            ("默认假设", self._list(document.default_assumptions)),
        ]
        return "<div class='grid'>" + "".join(f"<div class='card'><h3>{html.escape(title)}</h3>{body}</div>" for title, body in cards) + "</div>"

    def _trace_panel(self, document) -> str:
        report = document.trace_report or {}
        missing_items = report.get("missing_trace_items", [])[:20]
        missing_list = [
            f"{item.get('label', 'item')}：{item.get('text', '')}"
            for item in missing_items
            if isinstance(item, dict)
        ]
        cards = [
            ("已校验项", [str(report.get("validated_count", 0))]),
            ("AI 推测项", [str(report.get("inferred_count", 0))]),
            ("缺少明文追溯项", [str(report.get("missing_trace_count", 0))]),
            ("追溯策略", [str(report.get("policy", ""))]),
        ]
        return (
            "<div class='note'>缺少有效需求引用、且不能在原文中精确匹配的展示内容只进入内部追溯校验；[AI推测] 仅表示 agent 明确补充的策划缺口推断。</div>"
            "<div class='grid'>"
            + "".join(f"<div class='card'><h3>{html.escape(title)}</h3>{self._list(values)}</div>" for title, values in cards)
            + f"<div class='card'><h3>需补证据</h3>{self._list(missing_list)}</div>"
            + "</div>"
        )

    def _block_cards(self, block_summaries) -> str:
        if not block_summaries:
            return "<p class='muted'>无功能块。</p>"
        cards = []
        for block in block_summaries:
            stages = "".join(f"<span class='badge'>{html.escape(item)}</span>" for item in block.get("stage_names", []))
            variables = "".join(f"<span class='badge'>{html.escape(item)}</span>" for item in block.get("variable_names", []))
            stages_html = stages or "<span class='muted'>未提炼</span>"
            variables_html = variables or "<span class='muted'>未提炼</span>"
            summary = str(block.get("summary", "")).strip()
            detail_html = str(block.get("detail_html", "")).strip()
            detail_markdown = str(block.get("detail_markdown", "")).strip()
            files = [
                self._file_summary_line(item)
                for item in block.get("file_changes", [])
                if isinstance(item, dict)
            ]
            links = ""
            if detail_html:
                links += f"<a class='button-link' href='{html.escape(detail_html)}'>查看交付计划</a>"
            if detail_markdown:
                links += f"<a class='button-link' href='{html.escape(detail_markdown)}'>Markdown</a>"
            cards.append(
                "<div class='card'>"
                f"<div class='badge'>{html.escape(str(block.get('block_id', 'block')))}</div>"
                f"<h3>{html.escape(str(block.get('name', '未命名功能块')))}</h3>"
                f"<p>{html.escape(summary or str(block.get('goal', '')))}</p>"
                "<div class='kv'>"
                f"<div><strong>关键动作</strong>{self._list(block.get('key_actions', []))}</div>"
                f"<div><strong>候选职责/文件</strong>{self._list(files)}</div>"
                f"<div><strong>风险</strong>{self._list(block.get('risks', []))}</div>"
                f"</div><div class='actions'>{links}</div></div>"
            )
        return "<div class='note'>首页只保留需求理解、交付块、候选文件、风险和待确认项；更细的状态、变量、协议、配置不再作为默认审查要求。</div><div class='grid'>" + "".join(cards) + "</div>"

    def _block_detail_cards(self, block_summaries) -> str:
        if not block_summaries:
            return "<p class='muted'>无功能块详细规划。</p>"
        cards = []
        for block in block_summaries:
            files = [
                self._file_summary_line(item)
                for item in block.get("file_changes", [])
                if isinstance(item, dict)
            ]
            cards.append(
                "<article class='card'>"
                f"<div class='badge'>{html.escape(str(block.get('block_id', 'block')))}</div>"
                f"<h3>{html.escape(str(block.get('name', '未命名功能块')))}</h3>"
                f"<p>{html.escape(str(block.get('goal', '')))}</p>"
                "<div class='kv'>"
                f"<div><strong>原文覆盖</strong><p>{len(block.get('requirement_refs', []))} 条需求事实已映射到该 block。</p></div>"
                f"<div><strong>范围</strong>{self._list(block.get('scope', []))}</div>"
                f"<div><strong>非范围</strong>{self._list(block.get('out_of_scope', []))}</div>"
                f"<div><strong>关联界面</strong>{self._list(block.get('ui_units', []))}</div>"
                f"<div><strong>关联状态</strong>{self._list(block.get('stage_names', []))}</div>"
                f"<div><strong>关联变量</strong>{self._list(block.get('variable_names', []))}</div>"
                f"<div><strong>旧功能影响</strong>{self._list(block.get('affected_existing_behavior', []))}</div>"
                f"<div><strong>候选职责/文件</strong>{self._list(files)}</div>"
                f"<div><strong>风险</strong>{self._list(block.get('risks', []))}</div>"
                "</div></article>"
            )
        return "<div class='note'>这里按功能块展开细节，便于审查每个块的需求范围、界面/变量关系、旧功能影响和候选落点。</div><div class='card-grid'>" + "".join(cards) + "</div>"

    def _stage_table(self, document) -> str:
        decisions = document.stage_decisions
        merge_rules = document.state_merge_rules
        if not decisions:
            return "<p class='muted'>未生成主状态机。</p>"
        merge_note = ""
        if merge_rules:
            merge_note = "<div class='note'>" + "".join(
                f"状态合并规则：{html.escape(rule.get('merged_state', ''))} 由 {html.escape('、'.join(rule.get('source_candidates', [])))} 合并而来，原因是 {html.escape(rule.get('reason', ''))}。"
                for rule in merge_rules
            ) + "</div>"
        rows = "".join(
            f"<tr><td>{html.escape(item.name)}</td><td>{html.escape(item.reason or item.player_signal)}</td><td>{html.escape(item.player_signal or item.reason)}</td></tr>"
            for item in decisions
        )
        diagram = f"<article class='diagram'><h3>主状态流转图</h3><pre class='mermaid'>{html.escape(document.diagrams.business_flow)}</pre></article>"
        return merge_note + "<div class='note'>上方用状态图看主流程，下方用阶段表汇总进入该状态后产生的变量、条件和可操作项变化。</div>" + diagram + f"<table><thead><tr><th>主状态</th><th>进入后效果或变更</th><th>玩家可感知信号</th></tr></thead><tbody>{rows}</tbody></table>"

    def _variable_cards(self, cards: list[VariableCard]) -> str:
        if not cards:
            return "<p class='muted'>未生成变量追踪。</p>"
        rendered = []
        for card in cards:
            rendered.append(
                f"<article class='card'><h3>{html.escape(card.name)}</h3><div class='badge'>{html.escape(card.variable_type)}</div><p>{html.escape(card.description or card.name)}</p><div class='kv'><div><strong>原文覆盖</strong><p>{len(card.requirement_refs)} 条需求事实。</p></div><div><strong>初始化来源</strong><p>{html.escape(card.initial_source)}</p></div><div><strong>变化点</strong>{self._list(card.modify_points)}</div><div><strong>用途</strong>{self._list(card.use_points)}</div><div><strong>展示点</strong>{self._list(card.display_points)}</div></div></article>"
            )
        return "<div class='note'>变量追踪压成更紧凑的审查卡片，只保留概念、初始化来源、变化点、用途和展示点。默认按“服务端存档 / 客户端展示”来理解数据来源。</div><div class='grid'>" + "".join(rendered) + "</div>"

    def _redpoint_cards(self, cards) -> str:
        if not cards:
            return "<p class='muted'>未提炼出独立红点规则。</p>"
        rendered = []
        for card in cards:
            rendered.append(
                f"<article class='card'><h3>{html.escape(card.get('name', '红点项'))}</h3><p><strong>概念</strong> {html.escape(card.get('concept', ''))}</p><p><strong>初始化来源</strong> {html.escape(card.get('initial_source', ''))}</p><div class='kv'><div><strong>点亮条件</strong>{self._list(card.get('on_conditions', []))}</div><div><strong>熄灭条件</strong>{self._list(card.get('off_conditions', []))}</div><div><strong>影响界面</strong>{self._list(card.get('affected_ui', []))}</div><div><strong>关联规则</strong>{self._list(card.get('related_rules', []))}</div></div></article>"
            )
        return "<div class='note'>红点独立成区，避免和业务变量混在一起。</div><div class='card-grid'>" + "".join(rendered) + "</div>"

    def _ui_plan_cards(self, plans) -> str:
        if not plans:
            return "<p class='muted'>未形成界面规划。</p>"
        return "<div class='card-grid'>" + "".join(
            f"<article class='card'><h3>{html.escape(item.get('name', '未命名界面'))}</h3><p>{html.escape(item.get('purpose', ''))}</p><div class='kv'><div><strong>关键动作</strong>{self._list(item.get('key_actions', []))}</div><div><strong>关联状态</strong>{self._list(item.get('related_states', []))}</div><div><strong>入口</strong>{self._list(item.get('entry_points', []))}</div></div></article>"
            for item in plans
        ) + "</div>"

    def _code_file_cards(self, plans) -> str:
        if not plans:
            return "<p class='muted'>未形成代码职责规划。</p>"
        def function_lines(item: dict) -> list[str]:
            lines = []
            for function in item.get("planned_functions", []) or item.get("functions", []):
                if isinstance(function, dict):
                    lines.append(
                        " / ".join(
                            part
                            for part in [
                                str(function.get("name", "")).strip(),
                                str(function.get("purpose", "")).strip(),
                                str(function.get("trigger_or_caller", "")).strip(),
                            ]
                            if part
                        )
                    )
                else:
                    lines.append(str(function))
            return lines

        return "<div class='note'>代码职责需要落到项目模块、文件和函数级别；如果仍是占位模块，应在正式接入项目前补齐项目映射。</div><div class='card-grid'>" + "".join(
            f"<article class='card'><h3>{html.escape(self._display_file_name(item.get('path') or item.get('name', '未命名模块')))}</h3><p>{html.escape(item.get('responsibility', ''))}</p><div class='kv'><div><strong>Related Blocks</strong>{self._list(item.get('related_blocks', []))}</div><div><strong>Functions</strong>{self._list(function_lines(item))}</div><div><strong>Fields</strong>{self._list(item.get('planned_fields', []))}</div><div><strong>Notes</strong><p>{html.escape(item.get('notes', ''))}</p></div></div></article>"
            for item in plans
        ) + "</div>"

    def _impact_grid(self, impact) -> str:
        items = [
            ("旧 Lua UI", [self._display_file_name(item) for item in impact.lua_ui]),
            ("旧 Lua 逻辑", [self._display_file_name(item) for item in impact.lua_logic]),
            ("旧配置 / 协议", [self._display_file_name(item) for item in impact.config_tables + impact.protocols]),
            ("旧入口 / 红点 / 引导", [self._display_file_name(item) for item in impact.guide_redpoint_telemetry]),
        ]
        panels = [f"<div class='card'><h3>{html.escape(title)}</h3>{self._list(values)}</div>" for title, values in items if values]
        return "<p class='muted'>未识别到旧功能影响。</p>" if not panels else "<div class='note'>这里只展示新功能对旧功能的影响面，不展示新功能内部各模块之间的相互依赖。</div><div class='impact-grid'>" + "".join(panels) + "</div>"

    def _file_cards(self, changes) -> str:
        if not changes:
            return "<p class='muted'>当前阶段不展示文件改动。</p>"
        return (
            "<div class='note'>"
            "文件落点以 UML 类图展示。每张类卡片只描述一个文件，按标题/职责、核心变量、核心函数三段展示。"
            "</div>"
            f"<article class='diagram file-uml'>{self._diagram_toolbar()}<div class='uml-board diagram-content'>{self._file_uml_cards(changes)}</div></article>"
        )

    def _file_uml_cards(self, changes) -> str:
        layers = self._group_file_changes(changes)
        cards = ["<svg class='uml-edges'></svg>"]
        index_by_item = {id(item): str(index) for index, item in enumerate(changes)}
        for layer, items in layers.items():
            cards.append(f"<div class='uml-layer'><div class='uml-layer-title'>{html.escape(layer)}</div>")
            for item in items:
                index = index_by_item[id(item)]
                cards.append(self._file_uml_card(item, index))
            cards.append("</div>")
        cards.extend(self._file_edge_data(changes, index_by_item))
        return "".join(cards)

    def _file_uml_card(self, item, index: str) -> str:
            status = self._file_status_label(item)
            display_name = self._file_display_name(item)
            uncertain = self._is_uncertain_old_change(item)
            fields = [] if uncertain else self._meaningful_items(item.core_fields)
            methods = [] if uncertain else self._meaningful_items(item.core_methods)
            field_lines = [
                self._uml_line(self._join_uml_parts(field, self._field_detail(field, item.core_field_details.get(field, ""))))
                for field in fields[:8]
            ]
            method_lines = []
            for method in methods[:10]:
                detail = item.core_method_details.get(method, "") or self._fallback_method_detail(method)
                method_name = method if "(" in method else f"{method}()"
                method_lines.append(self._uml_line(self._join_uml_parts(method_name, detail)))
            if uncertain or (not field_lines and not method_lines):
                method_lines.append(self._uml_line("暂未确认具体变量或函数，先确认旧代码入口和影响点", empty=True))
            return (
                f"<section class='uml-class' data-file-index='{html.escape(index)}'>"
                f"<div class='uml-title'>{html.escape(status)} {html.escape(display_name)}</div>"
                f"<div class='uml-section'>{self._uml_line(item.responsibility or '待补充文件职责')}</div>"
                f"<div class='uml-section'>{''.join(field_lines) if field_lines else self._uml_line('暂无明确核心变量', empty=True)}</div>"
                f"<div class='uml-section'>{''.join(method_lines) if method_lines else self._uml_line('暂无明确核心函数', empty=True)}</div>"
                "</section>"
            )

    def _group_file_changes(self, changes) -> dict:
        layer_order = ["Config", "Protocol", "Core Logic", "UI", "Existing Touchpoints"]
        grouped = {layer: [] for layer in layer_order}
        for item in changes:
            grouped[self._file_layer(item)].append(item)
        return {layer: grouped[layer] for layer in layer_order if grouped[layer]}

    def _file_layer(self, item) -> str:
        path = str(item.path or "").lower()
        responsibility = str(item.responsibility or "")
        if "csv" in path or "/csv/" in path or any(word in responsibility for word in ["配置", "基础表", "文案"]):
            return "Config"
        if "proto" in path or "protocol" in path or "协议" in responsibility:
            return "Protocol"
        if any(word in path for word in ["/ui", "/gui/"]) or any(word in responsibility for word in ["界面", "弹窗", "页签", "展示"]):
            return "UI"
        if self._file_status_label(item) == "修改":
            return "Existing Touchpoints"
        return "Core Logic"

    def _file_edge_data(self, changes, index_by_item: dict) -> list[str]:
        edges: list[str] = []
        for source_index, item in enumerate(changes):
            for dependency in item.dependencies:
                target_index, label = self._resolve_dependency(dependency, changes, source_index)
                if target_index is None:
                    continue
                edges.append(
                    "<span class='uml-edge-data' hidden "
                    f"data-from='{html.escape(str(source_index))}' "
                    f"data-to='{html.escape(str(target_index))}' "
                    f"data-label='{html.escape(label)}'></span>"
                )
        return edges

    def _resolve_dependency(self, dependency: str, changes, source_index: int) -> tuple[int | None, str]:
        text = str(dependency).strip()
        if not text:
            return None, ""
        if "|" in text:
            target, label = [part.strip() for part in text.split("|", 1)]
        else:
            target, label = text, self._dependency_label(text)
        target_lower = target.replace("\\", "/").lower()
        for index, candidate in enumerate(changes):
            if index == source_index:
                continue
            path = candidate.path.replace("\\", "/")
            basename = path.rstrip("/").split("/")[-1]
            display = self._file_display_name(candidate)
            if (
                target_lower in path.lower()
                or target_lower in basename.lower()
                or target_lower in display.lower()
                or basename.lower() in target_lower
            ):
                return index, label or self._dependency_label(text)
        return None, label or self._dependency_label(text)

    def _dependency_label(self, value: str) -> str:
        text = str(value)
        if "Csv" in text or "csv" in text or "配置" in text:
            return "读取配置"
        if "proto" in text.lower() or "protocol" in text.lower() or "协议" in text:
            return "协议交互"
        if "RedPoint" in text or "红点" in text:
            return "刷新红点"
        if "UI" in text or "View" in text or "界面" in text:
            return "驱动界面"
        return "调用"

    def _diagram_toolbar(self) -> str:
        return (
            "<div class='diagram-tools'>"
            "<button type='button' data-zoom-out title='缩小'>-</button>"
            "<span data-zoom-label>100%</span>"
            "<button type='button' data-zoom-in title='放大'>+</button>"
            "<button type='button' data-zoom-reset title='重置'>1:1</button>"
            "</div>"
        )

    def _file_status_label(self, item) -> str:
        status = (item.change_status or "").strip()
        path = (item.path or "").lower()
        if status in {"pending-review", "create", "new", "add"} or "pending-review" in path:
            return "新增"
        if status in {"modify", "update", "edit"}:
            return "修改"
        return status or "修改"

    def _file_display_name(self, item) -> str:
        path = (item.path or "").strip() or "未命名文件"
        file_name = path.replace("\\", "/").rstrip("/").split("/")[-1] or path
        if self._file_status_label(item) == "新增":
            if file_name == "pending-review":
                file_name = self._derive_new_file_name(item)
            return file_name
        return file_name

    def _display_file_name(self, value: str) -> str:
        text = str(value or "").strip()
        if not text:
            return ""
        if "|" in text:
            target, label = [part.strip() for part in text.split("|", 1)]
            return f"{self._display_file_name(target)}|{label}"
        normalized = text.replace("\\", "/").rstrip("/")
        return normalized.split("/")[-1] or text

    def _file_summary_line(self, item: dict) -> str:
        name = self._display_file_name(str(item.get("path", "")))
        if name == "pending-review":
            name = self._display_file_name(str(item.get("name", ""))) or "pending-review"
        responsibility = str(item.get("responsibility", "")).strip()
        return f"{name} - {responsibility}" if responsibility else name

    def _derive_new_file_name(self, item) -> str:
        text = " ".join(
            [
                str(item.responsibility or ""),
                " ".join(str(value) for value in item.core_fields),
                " ".join(str(value) for value in item.core_methods),
            ]
        ).lower()
        chinese_text = str(item.responsibility or "")
        candidates = [
            ("MarryWeddingPlanView.lua", ["筹划", "五个页签", "婚礼筹划", "selectedtitle"]),
            ("MarryInviteView.lua", ["邀请", "请柬", "宾客", "invite"]),
            ("MarryRelationLevelMgr.lua", ["情缘", "同心", "relationlevel"]),
            ("MarryBanquetMgr.lua", ["婚宴", "副本", "小游戏", "banquet"]),
            ("MarryDataMgr.lua", ["数据管理", "协议", "marriagestatus", "partnerinfo"]),
            ("MarryConfig.lua", ["配置", "基础表", "文案", "functionopen"]),
            ("MarryParadeMgr.lua", ["巡游", "婚车", "paradestage"]),
        ]
        for name, keywords in candidates:
            if any(keyword.lower() in text or keyword in chinese_text for keyword in keywords):
                return name
        parent = item.path.replace("\\", "/").rstrip("/").split("/")[-2:-1]
        module = parent[0] if parent else "Feature"
        return f"{module}Feature.lua"

    def _meaningful_items(self, values) -> list[str]:
        placeholders = {"", "pending-review", "todo", "tbd", "待确认"}
        return [str(item).strip() for item in values if str(item).strip().lower() not in placeholders]

    def _is_uncertain_old_change(self, item) -> bool:
        if self._file_status_label(item) == "新增":
            return False
        responsibility = str(item.responsibility or "")
        return any(marker in responsibility for marker in ["暂未确认", "未确认", "待确认", "暂未确定", "未确定"])

    def _join_uml_parts(self, name: str, detail: str) -> str:
        name = str(name).strip()
        detail = str(detail).strip()
        return f"{name} {detail}" if detail else name

    def _field_detail(self, field: str, explicit_detail: str) -> str:
        return explicit_detail or self._fallback_field_detail(field)

    def _fallback_field_detail(self, field: str) -> str:
        key = str(field).strip().lower()
        details = {
            "marriagestatus": "婚姻状态",
            "partnerinfo": "伴侣信息",
            "functionopen": "功能开放配置",
            "selectedtitle": "已选择的婚礼主题",
            "vehicleid": "婚车配置编号",
            "lovevalue": "情缘值",
            "relationlevel": "情缘等级",
            "invitationstate": "请柬发送状态",
            "paradestage": "巡游阶段",
        }
        return details.get(key, "")

    def _fallback_method_detail(self, method: str) -> str:
        key = str(method).strip().lower().removesuffix("()")
        details = {
            "requestengage": "婚礼定制请求",
            "startparade": "开始巡游",
            "playweddinganimation": "播放结婚动画",
            "refreshplanningstate": "刷新婚礼筹划状态",
            "openconfirmlist": "打开确认列表",
            "openinvitationsend": "打开请柬发送界面",
            "bindblockevents": "绑定界面操作事件",
            "refreshblockview": "刷新界面展示状态",
            "requestinviteguest": "发送宾客邀请",
            "handleparadestagesync": "处理巡游阶段同步",
            "requestclaimrelationreward": "领取情缘等级奖励",
        }
        return details.get(key, "")

    def _safe_uml_line(self, value: str, max_len: int = 96) -> str:
        text = str(value).replace("\r", " ").replace("\n", " ").strip()
        text = text.replace("{", "(").replace("}", ")").replace("<", "(").replace(">", ")")
        if len(text) > max_len:
            return text[: max_len - 1].rstrip() + "..."
        return text or "未命名"

    def _uml_line(self, value: str, empty: bool = False) -> str:
        prefix = "" if empty else "+ "
        classes = "uml-line uml-empty" if empty else "uml-line"
        return f"<p class='{classes}'>{html.escape(prefix + self._safe_uml_line(value, max_len=120))}</p>"

    def _safe_class_label(self, value: str, max_len: int = 72) -> str:
        text = self._safe_uml_line(value, max_len=max_len)
        return text.replace('"', "'")

    def _match_file_dependency(self, dependency: str, changes, source_index: int) -> str:
        dep = str(dependency).replace("\\", "/").lower()
        if not dep:
            return ""
        for index, candidate in enumerate(changes):
            if index == source_index:
                continue
            path = candidate.path.replace("\\", "/")
            basename = path.rstrip("/").split("/")[-1]
            if path.lower() in dep or basename.lower() in dep or dep in path.lower():
                return f"File{index + 1}"
        return ""

    def _supporting_diagram_cards(self, document) -> str:
        return "<div class='grid'>" + f"<article class='diagram'><h3>职责落点图</h3>{self._diagram_toolbar()}<pre class='mermaid'>{html.escape(document.diagrams.file_structure)}</pre></article>" + f"<article class='diagram'><h3>变量交互图</h3>{self._diagram_toolbar()}<pre class='mermaid'>{html.escape(document.diagrams.variable_sequence)}</pre></article>" + "</div>"

    def _risk_panels(self, document) -> str:
        return "<div class='grid'>" + f"<div class='card'><h3>风险</h3>{self._list(document.risks)}</div>" + f"<div class='card'><h3>待确认项</h3>{self._list(document.open_questions)}</div>" + "</div>"
