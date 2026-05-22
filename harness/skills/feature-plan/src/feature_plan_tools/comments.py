from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ASSET_JS = r"""
(function () {
  const STORE_KEY = "featurePlanReviewComments";
  let selectedText = "";
  let selectedTarget = null;

  function loadComments() {
    try {
      return JSON.parse(localStorage.getItem(STORE_KEY) || "[]");
    } catch (_) {
      return [];
    }
  }

  function saveComments(comments) {
    localStorage.setItem(STORE_KEY, JSON.stringify(comments));
    renderPanel();
  }

  function featurePointId() {
    const marker = document.querySelector("[data-feature-point-id]");
    if (marker) return marker.getAttribute("data-feature-point-id");
    const name = location.pathname.split("/").pop() || "index.html";
    return name.replace(/\.html$/, "");
  }

  function ensureButton() {
    let button = document.getElementById("fp-comment-button");
    if (button) return button;
    button = document.createElement("button");
    button.id = "fp-comment-button";
    button.type = "button";
    button.textContent = "评论";
    button.addEventListener("mousedown", (event) => event.preventDefault());
    button.addEventListener("click", addComment);
    document.body.appendChild(button);
    return button;
  }

  function ensurePanel() {
    let panel = document.getElementById("fp-comment-panel");
    if (panel) return panel;
    panel = document.createElement("section");
    panel.id = "fp-comment-panel";
    panel.innerHTML = [
      "<header><strong>审查意见</strong><button type=\"button\" id=\"fp-export-comments\">导出</button></header>",
      "<div id=\"fp-comment-list\"></div>",
      "<p class=\"fp-comment-hint\">选中页面文字后添加意见；导出 JSON 后交给 feature-plan 接纳并重建报告。</p>"
    ].join("");
    document.body.appendChild(panel);
    panel.querySelector("#fp-export-comments").addEventListener("click", exportComments);
    return panel;
  }

  function renderPanel() {
    const panel = ensurePanel();
    const list = panel.querySelector("#fp-comment-list");
    const comments = loadComments();
    list.innerHTML = "";
    if (!comments.length) {
      list.innerHTML = "<p class=\"fp-empty-comments\">暂无意见</p>";
      return;
    }
    comments.forEach((comment, index) => {
      const item = document.createElement("article");
      item.className = "fp-comment-item";
      item.innerHTML = [
        "<p class=\"fp-comment-target\"></p>",
        "<p class=\"fp-comment-text\"></p>",
        "<button type=\"button\">删除</button>"
      ].join("");
      item.querySelector(".fp-comment-target").textContent = comment.target_text;
      item.querySelector(".fp-comment-text").textContent = comment.comment;
      item.querySelector("button").addEventListener("click", () => {
        const next = loadComments();
        next.splice(index, 1);
        saveComments(next);
      });
      list.appendChild(item);
    });
  }

  function addComment() {
    if (!selectedText) return;
    const comment = window.prompt("请输入对选中内容的修改意见：");
    if (!comment) return;
    const comments = loadComments();
    comments.push({
      id: "c-" + Date.now().toString(36),
      created_at: new Date().toISOString(),
      page: location.pathname,
      feature_point_id: featurePointId(),
      target_selector: selectedTarget || "",
      target_text: selectedText,
      comment: comment,
      status: "open"
    });
    saveComments(comments);
    hideButton();
  }

  function hideButton() {
    const button = ensureButton();
    button.style.display = "none";
  }

  function selectionSelector(node) {
    if (!node) return "";
    const element = node.nodeType === Node.TEXT_NODE ? node.parentElement : node;
    if (!element) return "";
    if (element.id) return "#" + element.id;
    if (element.dataset && element.dataset.commentScope) return "[data-comment-scope='" + element.dataset.commentScope + "']";
    const heading = element.closest("section, article, main, body");
    return heading && heading.id ? "#" + heading.id : element.tagName.toLowerCase();
  }

  function onSelectionChange() {
    const selection = window.getSelection();
    const text = selection ? selection.toString().trim() : "";
    if (!text) {
      hideButton();
      return;
    }
    selectedText = text.slice(0, 500);
    selectedTarget = selectionSelector(selection.anchorNode);
    const range = selection.getRangeAt(0);
    const rect = range.getBoundingClientRect();
    const button = ensureButton();
    button.style.display = "block";
    button.style.left = Math.max(12, rect.left + window.scrollX) + "px";
    button.style.top = Math.max(12, rect.bottom + window.scrollY + 8) + "px";
  }

  function exportComments() {
    const payload = {
      schema_version: "feature-plan.review-comments.v1",
      exported_at: new Date().toISOString(),
      comments: loadComments()
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "review-comments.json";
    link.click();
    URL.revokeObjectURL(url);
  }

  document.addEventListener("selectionchange", onSelectionChange);
  window.addEventListener("DOMContentLoaded", renderPanel);
})();
"""


ASSET_CSS = r"""
#fp-comment-button {
  position: absolute;
  z-index: 9999;
  display: none;
  border: 1px solid #0f766e;
  background: #0f766e;
  color: #fff;
  border-radius: 6px;
  padding: 6px 10px;
  font-size: 13px;
  box-shadow: 0 6px 16px rgba(15, 23, 42, .18);
}
#fp-comment-panel {
  position: fixed;
  right: 18px;
  bottom: 18px;
  z-index: 9998;
  width: 280px;
  max-height: 46vh;
  overflow: auto;
  background: #fff;
  border: 1px solid #d9dee7;
  border-radius: 8px;
  box-shadow: 0 12px 32px rgba(15, 23, 42, .14);
  padding: 12px;
  color: #1f2937;
}
#fp-comment-panel header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 8px;
}
#fp-comment-panel header button,
.fp-comment-item button {
  border: 1px solid #d9dee7;
  background: #f8fafc;
  border-radius: 6px;
  padding: 4px 8px;
}
.fp-comment-item {
  border-top: 1px solid #eef2f6;
  padding: 8px 0;
}
.fp-comment-target {
  margin: 0 0 4px;
  color: #667085;
  font-size: 12px;
}
.fp-comment-text {
  margin: 0 0 6px;
  font-size: 13px;
}
.fp-comment-hint,
.fp-empty-comments {
  color: #667085;
  font-size: 12px;
  margin: 8px 0 0;
}
@media(max-width: 900px) {
  #fp-comment-panel {
    left: 12px;
    right: 12px;
    width: auto;
  }
}
"""


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def install_assets(output_dir: Path) -> None:
    assets = output_dir / "reviews" / "site" / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    (assets / "review-comments.js").write_text(ASSET_JS.strip() + "\n", encoding="utf-8")
    (assets / "review-comments.css").write_text(ASSET_CSS.strip() + "\n", encoding="utf-8")

    for html_file in sorted((output_dir / "reviews" / "site").glob("**/*.html")):
        text = html_file.read_text(encoding="utf-8")
        rel_prefix = "../" if html_file.parent.name == "feature-points" else ""
        css_link = f'<link rel="stylesheet" href="{rel_prefix}assets/review-comments.css">'
        js_link = f'<script defer src="{rel_prefix}assets/review-comments.js"></script>'
        if "review-comments.css" not in text:
            text = text.replace("</head>", f"{css_link}</head>")
        if "review-comments.js" not in text:
            text = text.replace("</body>", f"{js_link}</body>")
        if "data-feature-point-id" not in text and html_file.parent.name == "feature-points":
            fp_id = html_file.stem
            text = text.replace("<main", f'<main data-feature-point-id="{fp_id}"', 1)
        html_file.write_text(text, encoding="utf-8")


def accept_comments(output_dir: Path, comments_file: Path) -> Path:
    payload = load_json(comments_file)
    comments = payload.get("comments", payload if isinstance(payload, list) else [])
    accepted = {
        "schema_version": "feature-plan.accepted-comments.v1",
        "accepted_at": datetime.now(timezone.utc).isoformat(),
        "source_file": str(comments_file),
        "comments": comments,
        "agent_instructions": [
            "逐条阅读 comment，判断它修改的是需求点、功能点说明、实现草案、待确认项还是 HTML 表达。",
            "更新 requirement_points.json 和受影响的 feature_points/*.json；不能由脚本用字符串替换自动改语义。",
            "写入 requested_change_manifest.json，列出受影响的需求点、功能点、artifact 和功能块。",
            "重建 reviews/site/，重新运行 feature-plan validator，通过后清空或归档评论。"
        ],
    }
    out_path = output_dir / "reviews" / "accepted-comments.json"
    write_json(out_path, accepted)

    manifest_path = output_dir / "requested_change_manifest.json"
    affected_fps = sorted({item.get("feature_point_id") for item in comments if item.get("feature_point_id")})
    manifest = {
        "change_scope": "review_comment_update",
        "affected_requirement_point_ids": [],
        "affected_feature_point_ids": affected_fps,
        "affected_artifact_ids": [],
        "affected_block_ids": [],
        "reason": "用户在 HTML 报告中选中文本并提交了审查意见；需由 agent 语义判断后回写需求点和功能点。",
        "accepted_comments_file": "reviews/accepted-comments.json",
    }
    write_json(manifest_path, manifest)
    return out_path


def clear_comments(output_dir: Path) -> Path:
    cleared = {
        "schema_version": "feature-plan.review-comments.v1",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "comments": [],
    }
    out_path = output_dir / "reviews" / "comments-cleared.json"
    write_json(out_path, cleared)
    return out_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Manage feature-plan HTML review comments.")
    sub = parser.add_subparsers(dest="command", required=True)

    install = sub.add_parser("install-assets", help="Install static comment UI assets into reviews/site.")
    install.add_argument("output_dir", type=Path)

    accept = sub.add_parser("accept", help="Record exported comments as accepted review input.")
    accept.add_argument("output_dir", type=Path)
    accept.add_argument("comments_file", type=Path)

    clear = sub.add_parser("clear", help="Write an empty comments marker after report rebuild.")
    clear.add_argument("output_dir", type=Path)

    args = parser.parse_args(argv)
    if args.command == "install-assets":
        install_assets(args.output_dir)
        print("installed review comment assets")
    elif args.command == "accept":
        print(accept_comments(args.output_dir, args.comments_file))
    elif args.command == "clear":
        print(clear_comments(args.output_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
