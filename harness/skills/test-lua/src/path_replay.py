"""Static spread planning and path replay graph helpers."""

from __future__ import annotations

from collections import deque
from pathlib import Path
import re
from typing import Any

from .project import (
    DEFAULT_MOCK_MODULES,
    LUA_STDLIB_MODULES,
    LuaProject,
    normalize_module_name,
    read_text_best_effort,
    resolve_target_module,
    scan_lua_file,
)


FUNCTION_RE = re.compile(
    r"""^\s*function\s+(?:(?P<table>[A-Za-z_][A-Za-z0-9_\.]*)\s*(?P<style>[:.]))?(?P<name>[A-Za-z_][A-Za-z0-9_]*)\s*\("""
)
ASSIGN_FUNCTION_RE = re.compile(
    r"""^\s*(?P<table>[A-Za-z_][A-Za-z0-9_\.]*)\s*(?P<style>[:.])\s*(?P<name>[A-Za-z_][A-Za-z0-9_]*)\s*=\s*function\s*\("""
)

ENTRY_PREFIXES = (
    "OnClick",
    "OnOpen",
    "OnEvent",
    "OnBefore",
    "OnAfter",
    "OnRefresh",
    "Init",
    "Start",
    "Run",
    "Open",
    "Execute",
    "Tick",
)


def target_parts(target: str) -> tuple[str, str | None]:
    """Split a target into module and optional function name."""

    module = target
    method = None
    if ":" in target:
        module, method = target.split(":", 1)
    elif "#" in target:
        module, method = target.split("#", 1)
    return normalize_module_name(module), method


def module_kind(path: Path) -> str:
    text = str(path).replace("\\", "/")
    if "/Library/PackageCache/" in text or "/Packages/" in text:
        return "package"
    if "/Assets/Game/LuaScripts/" in text:
        return "project"
    return "extra"


def extract_functions(path: Path) -> list[dict[str, Any]]:
    """Extract simple Lua function declarations for entry suggestions."""

    functions: list[dict[str, Any]] = []
    source = read_text_best_effort(path)
    for line_no, line in enumerate(source.splitlines(), start=1):
        match = FUNCTION_RE.match(line) or ASSIGN_FUNCTION_RE.match(line)
        if not match:
            continue
        name = match.group("name")
        style = match.group("style") or ""
        table = match.group("table") or ""
        functions.append(
            {
                "name": name,
                "table": table,
                "style": style,
                "line": line_no,
                "is_entry": is_entry_function(name),
            }
        )
    return functions


def is_entry_function(name: str) -> bool:
    return any(name == prefix or name.startswith(prefix + "_") or name.startswith(prefix) for prefix in ENTRY_PREFIXES)


def build_static_graph(project: LuaProject, mock_modules: set[str] | None = None) -> dict[str, Any]:
    """Build a module-level require graph for the whole indexed Lua project."""

    allowed_mock_modules = set(DEFAULT_MOCK_MODULES)
    if mock_modules:
        allowed_mock_modules.update(normalize_module_name(item) for item in mock_modules)

    nodes: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []
    reverse: dict[str, list[dict[str, Any]]] = {}

    for module, path in sorted(project.module_to_path.items()):
        nodes[module] = {
            "id": module,
            "module": module,
            "path": str(path),
            "kind": module_kind(path),
            "functions": extract_functions(path),
        }

    for module, path in sorted(project.module_to_path.items()):
        requires, _refs = scan_lua_file(path)
        for ref in requires:
            status = "lua"
            boundary = None
            if ref.module in LUA_STDLIB_MODULES:
                status = "stdlib"
                boundary = "stdlib"
            elif ref.module in allowed_mock_modules:
                status = "mock"
                boundary = "mock"
            elif project.resolve_module(ref.module) is None:
                status = "missing"
                boundary = "missing"

            edge = {
                "from": module,
                "to": ref.module,
                "line": ref.line,
                "status": status,
            }
            if boundary:
                edge["boundary"] = boundary
            edges.append(edge)

            if status == "lua":
                reverse.setdefault(ref.module, []).append(edge)
            elif ref.module not in nodes:
                nodes[ref.module] = {
                    "id": ref.module,
                    "module": ref.module,
                    "path": None,
                    "kind": boundary or status,
                    "functions": [],
                }

    return {
        "nodes": nodes,
        "edges": edges,
        "reverse": reverse,
    }


def modules_from_files(project: LuaProject, files: list[str]) -> list[dict[str, Any]]:
    """Map file paths to project module names."""

    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw_file in files:
        path = Path(raw_file)
        if not path.is_absolute():
            path = project.root / path
        module = project.module_name_for_path(path)
        item = {
            "file": str(path),
            "module": module,
            "exists": path.exists(),
        }
        if module and module not in seen:
            result.append(item)
            seen.add(module)
        elif not module:
            result.append(item)
    return result


def scan_files_spread(
    project: LuaProject,
    files: list[str],
    max_down_depth: int = 8,
    max_up_depth: int = 3,
    mock_modules: set[str] | None = None,
) -> dict[str, Any]:
    """Scan from multiple changed files down dependencies and up require callers."""

    graph = build_static_graph(project, mock_modules=mock_modules)
    seed_items = modules_from_files(project, files)
    seed_modules = [item["module"] for item in seed_items if item.get("module")]
    edge_lookup = graph["edges"]
    forward: dict[str, list[dict[str, Any]]] = {}
    for edge in edge_lookup:
        forward.setdefault(edge["from"], []).append(edge)

    selected_nodes: dict[str, dict[str, Any]] = {}
    selected_edges: list[dict[str, Any]] = []

    down_depth = bfs_edges(
        starts=seed_modules,
        next_edges=lambda module: forward.get(module, []),
        selected_nodes=selected_nodes,
        selected_edges=selected_edges,
        nodes=graph["nodes"],
        max_depth=max_down_depth,
        direction="down",
    )
    up_depth = bfs_edges(
        starts=seed_modules,
        next_edges=lambda module: graph["reverse"].get(module, []),
        selected_nodes=selected_nodes,
        selected_edges=selected_edges,
        nodes=graph["nodes"],
        max_depth=max_up_depth,
        direction="up",
    )

    mermaid = graph_to_mermaid(selected_nodes, selected_edges, seed_modules=seed_modules)
    return {
        "mode": "scan-files",
        "seeds": seed_items,
        "max_down_depth": max_down_depth,
        "max_up_depth": max_up_depth,
        "nodes": list(selected_nodes.values()),
        "edges": selected_edges,
        "depth": {
            "down": down_depth,
            "up": up_depth,
        },
        "mermaid": mermaid,
    }


def bfs_edges(
    starts: list[str],
    next_edges,
    selected_nodes: dict[str, dict[str, Any]],
    selected_edges: list[dict[str, Any]],
    nodes: dict[str, dict[str, Any]],
    max_depth: int,
    direction: str,
) -> dict[str, int]:
    depths: dict[str, int] = {}
    queue = deque((module, 0) for module in starts)
    edge_seen: set[tuple[str, str, str]] = set()

    while queue:
        module, depth = queue.popleft()
        if module in depths and depth >= depths[module]:
            continue
        depths[module] = depth
        if module in nodes:
            node = dict(nodes[module])
            node.setdefault("directions", [])
            if direction not in node["directions"]:
                node["directions"].append(direction)
            node["depth"] = min(depth, node.get("depth", depth))
            selected_nodes[module] = node

        if depth >= max_depth:
            continue

        for raw_edge in next_edges(module):
            if direction == "up":
                source = raw_edge["to"]
                target = raw_edge["from"]
            else:
                source = raw_edge["from"]
                target = raw_edge["to"]
            edge_key = (source, target, direction)
            if edge_key in edge_seen:
                continue
            edge_seen.add(edge_key)

            edge = dict(raw_edge)
            edge["direction"] = direction
            edge["depth"] = depth + 1
            if direction == "up":
                edge["from"], edge["to"] = raw_edge["from"], raw_edge["to"]
                next_module = raw_edge["from"]
            else:
                next_module = raw_edge["to"]
            selected_edges.append(edge)

            if raw_edge.get("status") == "lua":
                queue.append((next_module, depth + 1))
            elif next_module in nodes:
                selected_nodes[next_module] = dict(nodes[next_module])

    return depths


def plan_path(
    project: LuaProject,
    target: str,
    files: list[str] | None = None,
    max_up_depth: int = 4,
    max_candidates: int = 20,
) -> dict[str, Any]:
    """Plan candidate outer entries that may naturally reach the target module."""

    graph = build_static_graph(project)
    target_module, target_method = target_parts(target)
    target_path = project.resolve_module(target_module)
    seeds = modules_from_files(project, files or [])

    if target_path is None:
        return {
            "target": target,
            "target_module": target_module,
            "target_method": target_method,
            "diagnostics": [
                {
                    "code": "TargetNotFound",
                    "severity": "error",
                    "message": f"Target module not found: {target_module}",
                }
            ],
            "candidates": [],
        }

    candidates: list[dict[str, Any]] = []
    queue = deque([(target_module, [target_module], 0)])
    visited: set[str] = set()

    while queue:
        module, reverse_path, depth = queue.popleft()
        if module in visited or depth > max_up_depth:
            continue
        visited.add(module)
        node = graph["nodes"].get(module)
        if node:
            for function in node.get("functions", []):
                if function.get("is_entry") or module == target_module:
                    candidate = {
                        "entry": format_target(module, function["name"], function.get("style") or ":"),
                        "entry_module": module,
                        "entry_function": function,
                        "target": target,
                        "path_modules": list(reversed(reverse_path)),
                        "up_depth": depth,
                        "reason": boundary_reason(module, function["name"], depth, target_module),
                        "score": candidate_score(module, function["name"], depth),
                    }
                    candidates.append(candidate)

        if depth >= max_up_depth:
            continue

        for edge in graph["reverse"].get(module, []):
            parent = edge["from"]
            queue.append((parent, reverse_path + [parent], depth + 1))

    if not candidates and target_method:
        candidates.append(
            {
                "entry": target,
                "entry_module": target_module,
                "entry_function": {"name": target_method, "style": ":" if ":" in target else "#", "line": None},
                "target": target,
                "path_modules": [target_module],
                "up_depth": 0,
                "reason": "fallback_target_entry",
                "score": 0,
            }
        )

    candidates = sorted(candidates, key=lambda item: (-item["up_depth"], -item["score"], item["entry"]))
    candidates = candidates[:max_candidates]

    nodes: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []
    edge_seen: set[tuple[str, str]] = set()
    for candidate in candidates:
        path_modules = candidate["path_modules"]
        for index, module in enumerate(path_modules):
            if module in graph["nodes"]:
                node = dict(graph["nodes"][module])
                node["path_depth"] = index
                nodes[module] = node
        for source, target_module_in_path in zip(path_modules, path_modules[1:]):
            key = (source, target_module_in_path)
            if key in edge_seen:
                continue
            edge_seen.add(key)
            edges.append({"from": source, "to": target_module_in_path, "status": "lua", "direction": "candidate_path"})

    selected = candidates[0] if candidates else None
    return {
        "target": target,
        "target_module": target_module,
        "target_method": target_method,
        "seeds": seeds,
        "selected": selected,
        "candidates": candidates,
        "graph": {
            "nodes": list(nodes.values()),
            "edges": edges,
            "mermaid": graph_to_mermaid(nodes, edges, seed_modules=[target_module]),
        },
        "diagnostics": [],
    }


def format_target(module: str, function_name: str, style: str) -> str:
    separator = ":" if style == ":" else "#"
    return f"{module}{separator}{function_name}"


def boundary_reason(module: str, function_name: str, depth: int, target_module: str) -> str:
    if module == target_module:
        return "target_module_entry"
    if module == "Main":
        return "main_boot_entry"
    if function_name.startswith("OnClick"):
        return "ui_click_entry"
    if function_name.startswith("OnOpen"):
        return "ui_open_entry"
    if function_name.startswith("OnEvent"):
        return "event_entry"
    if depth > 0:
        return "reverse_require_entry"
    return "local_entry"


def candidate_score(module: str, function_name: str, depth: int) -> int:
    score = depth * 10
    if module == "Main":
        score += 50
    if function_name.startswith("OnClick"):
        score += 40
    elif function_name.startswith("OnOpen"):
        score += 30
    elif function_name.startswith("OnEvent"):
        score += 25
    elif function_name in {"Start", "Run", "Execute"}:
        score += 20
    return score


def graph_to_mermaid(
    nodes: dict[str, dict[str, Any]],
    edges: list[dict[str, Any]],
    seed_modules: list[str] | None = None,
) -> str:
    """Render a small Mermaid graph for report viewers."""

    seed_set = set(seed_modules or [])
    lines = ["flowchart TD"]
    for module, node in sorted(nodes.items()):
        safe_id = mermaid_id(module)
        label = module
        kind = node.get("kind")
        if kind:
            label = f"{module}\\n({kind})"
        lines.append(f'  {safe_id}["{escape_mermaid(label)}"]')
        if module in seed_set:
            lines.append(f"  class {safe_id} seed")

    for edge in edges:
        source = mermaid_id(edge["from"])
        target = mermaid_id(edge["to"])
        label = edge.get("status", "")
        if edge.get("boundary"):
            label = edge["boundary"]
        if label:
            lines.append(f'  {source} -->|"{escape_mermaid(label)}"| {target}')
        else:
            lines.append(f"  {source} --> {target}")
    lines.append("  classDef seed fill:#fff4cc,stroke:#d4a017,stroke-width:2px")
    return "\n".join(lines)


def mermaid_id(value: str) -> str:
    return "M_" + re.sub(r"[^A-Za-z0-9_]", "_", value)


def escape_mermaid(value: str) -> str:
    return value.replace('"', "'")
