from __future__ import annotations

import argparse
import html
import json
import shutil
from pathlib import Path
from typing import Any


class SiteRenderError(ValueError):
    pass


SIDE_LABELS = {
    "client": "客户端",
    "shared": "共享",
    "unknown": "待确认",
}

ASPECT_LABELS = {
    "manager_data_permission": "界面对管理器数据的操作权限",
    "refresh_timing": "界面刷新时机",
    "ui_region_rendering": "界面区域渲染",
    "player_interaction": "玩家交互链路",
    "request_response_sync": "请求和回包同步",
    "data_structure": "交互数据结构和配置预处理",
    "data_update_mode": "数据更新方式和影响",
    "state_flow": "状态流转",
    "dependency_contract": "对其他功能点提供的能力",
    "failure_handling": "异常和失败处理",
}


def load_json(path: Path) -> Any:
    if not path.is_file():
        raise SiteRenderError(f"缺少当前数据契约文件：{path}")
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def feature_point_files(output_dir: Path) -> list[Path]:
    index = load_json(output_dir / "feature_point_index.json")
    points = index.get("points")
    if not isinstance(points, list) or not points:
        raise SiteRenderError("feature_point_index.json 必须包含非空 points 列表。")
    files: list[Path] = []
    for item in points:
        rel = item.get("file")
        if not rel:
            raise SiteRenderError(f"功能点索引缺少 file 字段：{item}")
        candidate = output_dir / rel
        if not candidate.is_file():
            raise SiteRenderError(f"功能点索引引用的文件不存在：{rel}")
        files.append(candidate)
    return files


def load_feature_points(output_dir: Path) -> list[dict[str, Any]]:
    points = [load_json(path) for path in feature_point_files(output_dir)]
    for point in points:
        if not point.get("id"):
            raise SiteRenderError("feature_points/*.json 必须包含 id。")
        if "implementation_draft" not in point:
            raise SiteRenderError(f"{point.get('id')} 缺少 implementation_draft，不能按新版拆页结构渲染。")
        steps = point["implementation_draft"].get("implementation_steps")
        if not isinstance(steps, list):
            raise SiteRenderError(f"{point.get('id')} 的 implementation_draft.implementation_steps 必须是列表。")
        for step in steps:
            if not step.get("step_id"):
                raise SiteRenderError(f"{point.get('id')} 存在缺少 step_id 的实现步骤。")
    return sorted(points, key=lambda item: str(item.get("id") or item.get("title") or ""))


def reject_old_artifacts(output_dir: Path) -> None:
    meta_path = output_dir / "feature_plan.meta.json"
    if meta_path.is_file():
        meta = load_json(meta_path)
        schema_version = str(meta.get("schema_version") or "")
        if schema_version and schema_version != "feature-plan.v3":
            raise SiteRenderError(f"发现旧版或未知 schema_version：{schema_version}")
    old_files = [
        "derived_blocks.json",
        "dependency_graph.json",
        "implementation_units.json",
        "implementation_flow.json",
    ]
    for rel in old_files:
        if (output_dir / rel).exists():
            raise SiteRenderError(f"发现旧版产物 {rel}，请删除后按当前数据契约重新生成。")
    if (output_dir / "reviews" / "site" / "blocks").exists():
        raise SiteRenderError("发现旧版 reviews/site/blocks 页面目录，请删除后按当前拆页结构重新生成。")


def text(value: Any, fallback: str = "未填写") -> str:
    if value is None:
        return fallback
    if isinstance(value, str):
        value = value.strip()
        return value or fallback
    if isinstance(value, list):
        items = [text(item, "") for item in value]
        items = [item for item in items if item]
        return "；".join(items) if items else fallback
    if isinstance(value, dict):
        parts = []
        for key, item in value.items():
            if item in (None, "", [], {}):
                continue
            parts.append(f"{key}：{text(item, '')}")
        return "；".join(parts) if parts else fallback
    return str(value)


def esc(value: Any, fallback: str = "未填写") -> str:
    return html.escape(text(value, fallback))


def href(path: str) -> str:
    return html.escape(path, quote=True)


def short_path(value: Any) -> str:
    raw = text(value, "pending")
    if raw == "pending":
        return "待定位"
    normalized = raw.replace("\\", "/")
    parts = normalized.split("/")
    return "/".join(parts[-4:]) if len(parts) > 4 else normalized


def as_items(value: Any) -> list[Any]:
    if value in (None, "", [], {}):
        return []
    if isinstance(value, list):
        return value
    return [value]


def paragraph(value: Any) -> str:
    items = as_items(value)
    if not items:
        return "<p>未填写</p>"
    if len(items) == 1 and not isinstance(items[0], dict):
        return f"<p>{esc(items[0])}</p>"
    rows = []
    for item in items:
        rows.append(f"<li>{esc(item)}</li>")
    return "<ul>" + "".join(rows) + "</ul>"


def technical_terms_html(feature: dict[str, Any]) -> str:
    terms = feature.get("technical_terms") or []
    if isinstance(terms, dict):
        terms = [{"name": key, "description": value} for key, value in terms.items()]
    rows = []
    for item in as_items(terms):
        if isinstance(item, dict):
            name = item.get("name") or item.get("term") or item.get("field") or item.get("canonical_name")
            desc = item.get("description") or item.get("purpose") or item.get("meaning")
            rows.append(f"<li><code>{esc(name)}</code>：{esc(desc)}</li>")
        else:
            rows.append(f"<li>{esc(item)}</li>")
    if not rows:
        return "<p>本功能点暂无额外程序字段说明。</p>"
    return "<ul class=\"term-list\">" + "".join(rows) + "</ul>"


def pending_html(data: dict[str, Any]) -> str:
    resolution = data.get("pending_resolution") or {}
    if not resolution and not any(data.get(key) for key in ("pending_reason", "next_locator", "locator_keywords")):
        return ""
    keywords = data.get("locator_keywords") or resolution.get("locator_keywords")
    if isinstance(keywords, list):
        keywords = "、".join(str(item) for item in keywords)
    return (
        "<div class=\"pending-box\">"
        "<strong>待定位说明</strong>"
        f"<p>原因：{esc(data.get('pending_reason') or resolution.get('pending_reason'))}</p>"
        f"<p>下一步：{esc(data.get('next_locator') or resolution.get('next_locator') or resolution.get('needs_confirmation'))}</p>"
        f"<p>建议关键词：{esc(keywords)}</p>"
        "</div>"
    )


def render_nav(features: list[dict[str, Any]], current_id: str | None = None, prefix: str = "") -> str:
    links = [f"<a class=\"nav-link\" href=\"{href(prefix)}index.html\">主页</a>"]
    for feature in features:
        fp_id = str(feature.get("id") or "")
        active = " active" if fp_id == current_id else ""
        links.append(
            f"<a class=\"nav-link{active}\" href=\"{href(prefix)}feature-points/{href(fp_id)}.html\">"
            f"{esc(feature.get('title') or fp_id)}</a>"
        )
    return "<aside><h1>功能实现审查</h1><nav>" + "".join(links) + "</nav></aside>"


def render_shell(title: str, body: str, features: list[dict[str, Any]], current_id: str | None = None, prefix: str = "") -> str:
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(title)}</title>
  <link rel="stylesheet" href="{href(prefix)}assets/site.css">
</head>
<body>
  <div class="layout">
    {render_nav(features, current_id, prefix)}
    {body}
  </div>
</body>
</html>
"""


def render_index(output_dir: Path, features: list[dict[str, Any]]) -> str:
    meta = load_json(output_dir / "feature_plan.meta.json")
    blocks_data = load_json(output_dir / "feature_blocks.json")
    blocks = blocks_data.get("blocks")
    if not isinstance(blocks, list):
        raise SiteRenderError("feature_blocks.json 必须使用当前结构：包含 blocks 列表。")
    feature_by_id = {feature.get("id"): feature for feature in features}

    block_cards = []
    for block in blocks:
        point_links = []
        for fp_id in block.get("feature_point_ids", []):
            feature = feature_by_id.get(fp_id, {"id": fp_id, "title": fp_id})
            point_links.append(f"<a href=\"feature-points/{href(fp_id)}.html\">{esc(feature.get('title') or fp_id)}</a>")
        block_cards.append(
            "<section class=\"block-card\">"
            f"<h3>{esc(block.get('title') or block.get('id'))}</h3>"
            f"<p>{esc(block.get('purpose') or block.get('review_summary'))}</p>"
            f"<div class=\"link-list\">{''.join(point_links)}</div>"
            f"<p class=\"risk\">{esc(block.get('risk_notes'), '')}</p>"
            "</section>"
        )

    confirm_items = []
    for feature in features:
        for item in as_items(feature.get("confirmation_needed")):
            confirm_items.append(f"<li><a href=\"feature-points/{href(str(feature.get('id')))}.html\">{esc(feature.get('title'))}</a>：{esc(item)}</li>")
    confirm_html = "<p>暂无需要优先确认的问题。</p>" if not confirm_items else "<ul>" + "".join(confirm_items[:8]) + "</ul>"

    feature_links = "".join(
        f"<a class=\"feature-chip\" href=\"feature-points/{href(str(feature.get('id')))}.html\">{esc(feature.get('title') or feature.get('id'))}</a>"
        for feature in features
    )
    body = (
        "<main class=\"content index-page\">"
        f"<header class=\"hero\"><p>功能目标</p><h2>{esc(meta.get('case_name') or '功能实现拆解')}</h2>"
        f"<p>{esc(meta.get('notes') or '请按功能块和功能点逐项审查实现范围、候选修改位置和待确认项。')}</p></header>"
        "<section><h2>功能块总览</h2><div class=\"block-grid\">" + "".join(block_cards) + "</div></section>"
        "<section><h2>优先确认</h2>" + confirm_html + "</section>"
        "<section><h2>功能点入口</h2><div class=\"feature-chips\">" + feature_links + "</div></section>"
        "</main>"
    )
    return render_shell(str(meta.get("case_name") or "功能实现拆解"), body, features)


def render_step(step: dict[str, Any]) -> str:
    step_id = str(step.get("step_id") or f"step-{step.get('order', '')}")
    side = SIDE_LABELS.get(str(step.get("side") or "unknown"), "待确认")
    depends = text(step.get("depends_on_steps"), "无")
    return (
        f"<article class=\"step-card\" id=\"{href(step_id)}\">"
        f"<div class=\"step-meta\"><span>{esc(step.get('order') or step_id)}</span><span>{esc(side)}</span><span>{esc(step.get('operation'))}</span></div>"
        f"<h3>{esc(step.get('title') or step_id)}</h3>"
        f"<p class=\"path\"><code>{esc(short_path(step.get('path')))}</code> / <code>{esc(step.get('target_symbol'))}</code></p>"
        f"<p><strong>步骤作用：</strong>{esc(step.get('why_first'))}</p>"
        f"<p><strong>依赖步骤：</strong>{esc(depends)}</p>"
        "<h4>函数内部怎么改</h4>"
        f"{paragraph(step.get('implementation_logic'))}"
        "<h4>字段变化</h4>"
        f"{paragraph(step.get('data_contract'))}"
        "<details><summary>调用关系和注意事项</summary>"
        f"<p><strong>调用方：</strong>{esc(step.get('callers'))}</p>"
        f"<p><strong>调用对象：</strong>{esc(step.get('callees'))}</p>"
        f"<p><strong>失败处理：</strong>{esc(step.get('failure_handling'))}</p>"
        f"{pending_html(step)}"
        "</details>"
        "</article>"
    )


def render_implementation_sections(feature: dict[str, Any]) -> str:
    draft = feature.get("implementation_draft") or {}
    sections = draft.get("implementation_sections") or []
    selected = draft.get("selected_display_aspects") or []
    if not sections:
        return "<p>暂无动态实现关注点。</p>"
    selected_labels = []
    for aspect in selected:
        selected_labels.append(f"<span>{esc(ASPECT_LABELS.get(str(aspect), str(aspect)))}</span>")
    cards = []
    for section in sections:
        aspect = str(section.get("aspect") or "")
        title = section.get("title") or ASPECT_LABELS.get(aspect) or aspect or "实现关注点"
        files = text(section.get("target_files"), "无")
        symbols = text(section.get("target_symbols"), "无")
        cards.append(
            "<article class=\"aspect-card\">"
            f"<div class=\"aspect-kind\">{esc(ASPECT_LABELS.get(aspect, aspect))}</div>"
            f"<h4>{esc(title)}</h4>"
            f"<p><strong>为什么展示：</strong>{esc(section.get('reason'))}</p>"
            f"{paragraph(section.get('content'))}"
            "<details><summary>相关位置和完成标准</summary>"
            f"<p><strong>相关文件：</strong>{esc(files)}</p>"
            f"<p><strong>相关函数/字段：</strong>{esc(symbols)}</p>"
            f"<p><strong>完成标准：</strong>{esc(section.get('done_when'))}</p>"
            "</details>"
            "</article>"
        )
    chips = "<div class=\"aspect-chips\">" + "".join(selected_labels) + "</div>" if selected_labels else ""
    return chips + "".join(cards)


def render_file_changes(feature: dict[str, Any]) -> str:
    changes = ((feature.get("implementation_draft") or {}).get("file_changes") or [])
    if not changes:
        return "<p>暂无文件级修改草案。</p>"
    rows = []
    for change in changes:
        pending = pending_html(change)
        rows.append(
            "<article class=\"change-card\">"
            f"<h4>{esc(short_path(change.get('path')))} / {esc(change.get('target_symbol'))}</h4>"
            f"<p><strong>操作：</strong>{esc(change.get('operation'))}</p>"
            f"<p><strong>当前职责：</strong>{esc(change.get('current_role'))}</p>"
            f"<p><strong>计划改动：</strong>{esc(change.get('planned_change'))}</p>"
            f"<p><strong>置信度：</strong>{esc(change.get('confidence'))}</p>"
            f"{pending}"
            "</article>"
        )
    return "".join(rows)


def render_feature(feature: dict[str, Any], features: list[dict[str, Any]], index: int) -> str:
    fp_id = str(feature["id"])
    draft = feature.get("implementation_draft") or {}
    steps = [
        step for step in draft.get("implementation_steps", [])
        if str(step.get("side") or "unknown") in {"client", "shared", "unknown"}
    ]
    step_nav = "".join(
        f"<a href=\"#{href(str(step.get('step_id')))}\">{esc(step.get('title') or step.get('step_id'))}</a>"
        for step in steps
    )
    step_cards = "".join(render_step(step) for step in steps) or "<p>暂无函数级实现步骤。</p>"
    prev_feature = features[index - 1] if index > 0 else None
    next_feature = features[index + 1] if index + 1 < len(features) else None
    prev_link = (
        f"<a href=\"{href(str(prev_feature.get('id')))}.html\">上一条：{esc(prev_feature.get('title'))}</a>"
        if prev_feature else "<span>上一条：无</span>"
    )
    next_link = (
        f"<a href=\"{href(str(next_feature.get('id')))}.html\">下一条：{esc(next_feature.get('title'))}</a>"
        if next_feature else "<span>下一条：无</span>"
    )
    body = (
        f"<main class=\"content feature-page\" data-feature-point-id=\"{href(fp_id)}\">"
        f"<header class=\"feature-head\"><p>功能点</p><h2>{esc(feature.get('title') or fp_id)}</h2><p>{esc(feature.get('summary'))}</p></header>"
        "<section><h3>用户可见行为</h3>" + paragraph(feature.get("user_visible_behavior")) + "</section>"
        "<section><h3>实现方式</h3>" + paragraph(feature.get("implementation_plan")) + "</section>"
        "<section><h3>实现关注点</h3>" + render_implementation_sections(feature) + "</section>"
        "<section><h3>候选修改位置</h3>" + render_file_changes(feature) + "</section>"
        "<section><h3>函数级实现草案</h3><div class=\"step-layout\"><div class=\"steps\">" + step_cards + "</div><nav class=\"step-rail\">" + step_nav + "</nav></div></section>"
        "<section><h3>字段和术语说明</h3>" + technical_terms_html(feature) + "</section>"
        "<section><h3>边界情况</h3>" + paragraph(feature.get("edge_cases")) + "</section>"
        "<section><h3>待确认项</h3>" + paragraph(feature.get("confirmation_needed")) + "</section>"
        f"<footer class=\"pager\">{prev_link}{next_link}</footer>"
        "</main>"
    )
    return render_shell(str(feature.get("title") or fp_id), body, features, fp_id, "../")


CSS = """
:root { color-scheme: light; font-family: "Microsoft YaHei", "PingFang SC", Arial, sans-serif; }
* { box-sizing: border-box; }
body { margin: 0; background: #f4f6f8; color: #1f2937; }
a { color: #0f766e; text-decoration: none; }
.layout { display: flex; min-height: 100vh; }
aside { width: 280px; flex: 0 0 280px; background: #17202c; color: #e5edf5; padding: 22px 18px; position: sticky; top: 0; height: 100vh; overflow: auto; }
aside h1 { margin: 0 0 18px; font-size: 18px; }
.nav-link { display: block; padding: 9px 10px; border-radius: 6px; color: #cbd5e1; margin-bottom: 4px; line-height: 1.35; }
.nav-link:hover, .nav-link.active { background: #243244; color: #fff; }
.content { width: min(1120px, calc(100vw - 280px)); padding: 28px 34px 48px; }
.hero, .feature-head, section, .block-card, .step-card, .change-card { background: #fff; border: 1px solid #d9e0e8; border-radius: 8px; }
.hero, .feature-head { padding: 24px; margin-bottom: 18px; }
.hero p, .feature-head p { margin: 0 0 8px; color: #5f6b7a; }
h2 { margin: 0 0 10px; font-size: 26px; }
section { padding: 20px; margin: 16px 0; }
section h2, section h3 { margin-top: 0; }
.block-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 14px; }
.block-card { padding: 16px; }
.link-list, .feature-chips { display: flex; flex-wrap: wrap; gap: 8px; }
.link-list a, .feature-chip { border: 1px solid #cdd7e2; border-radius: 6px; padding: 7px 9px; background: #f8fafc; }
.risk { color: #9a3412; }
.term-list { padding-left: 20px; }
.aspect-chips { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
.aspect-chips span, .aspect-kind { display: inline-block; background: #eef8f7; color: #0f766e; border-radius: 6px; padding: 5px 8px; font-size: 12px; }
.aspect-card { border: 1px solid #d9e0e8; border-radius: 8px; padding: 16px; margin-bottom: 14px; background: #fff; }
.aspect-card h4 { margin: 10px 0 8px; }
.step-layout { display: grid; grid-template-columns: minmax(0, 1fr) 220px; gap: 18px; align-items: start; }
.step-rail { position: sticky; top: 18px; border-left: 3px solid #d7e1ea; padding-left: 12px; }
.step-rail a { display: block; margin: 0 0 10px; font-size: 13px; }
.step-card, .change-card { padding: 16px; margin-bottom: 14px; }
.step-meta { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 8px; }
.step-meta span { background: #e8f5f2; color: #0f766e; border-radius: 6px; padding: 4px 7px; font-size: 12px; }
.path { color: #64748b; word-break: break-all; }
code { background: #eef2f6; padding: 1px 4px; border-radius: 4px; }
details { margin-top: 12px; background: #f8fafc; border-radius: 6px; padding: 10px 12px; }
.pending-box { border-left: 4px solid #f59e0b; background: #fffbeb; padding: 10px 12px; margin-top: 10px; }
.pager { display: flex; justify-content: space-between; gap: 12px; margin-top: 20px; }
.pager a, .pager span { border: 1px solid #cdd7e2; border-radius: 6px; padding: 10px 12px; background: #fff; }
@media (max-width: 900px) {
  .layout { display: block; }
  aside { position: static; width: auto; height: auto; }
  .content { width: auto; padding: 18px; }
  .step-layout { display: block; }
  .step-rail { display: none; }
}
"""


def write_site(output_dir: Path) -> None:
    reject_old_artifacts(output_dir)
    features = load_feature_points(output_dir)
    site_dir = output_dir / "reviews" / "site"
    feature_dir = site_dir / "feature-points"
    if site_dir.exists():
        shutil.rmtree(site_dir)
    feature_dir.mkdir(parents=True, exist_ok=True)
    (site_dir / "assets").mkdir(parents=True, exist_ok=True)
    (site_dir / "assets" / "site.css").write_text(CSS.strip() + "\n", encoding="utf-8")
    (site_dir / "index.html").write_text(render_index(output_dir, features), encoding="utf-8")
    for index, feature in enumerate(features):
        fp_id = str(feature["id"])
        (feature_dir / f"{fp_id}.html").write_text(render_feature(feature, features, index), encoding="utf-8")
    report = '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta http-equiv="refresh" content="0; url=site/index.html"><title>功能实现审查</title></head><body><a href="site/index.html">打开功能实现审查页</a></body></html>\n'
    reviews = output_dir / "reviews"
    reviews.mkdir(parents=True, exist_ok=True)
    (reviews / "report.html").write_text(report, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render feature-plan JSON artifacts into split HTML pages.")
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args(argv)
    try:
        write_site(args.output_dir)
    except SiteRenderError as exc:
        print(f"split_site failed: {exc}")
        return 1
    else:
        print(args.output_dir / "reviews" / "site" / "index.html")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
