"""Project discovery and Lua static scanning."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Iterable

from .models import (
    CSharpRef,
    Diagnostic,
    LuaModuleRef,
    SEVERITY_ERROR,
    SEVERITY_INFO,
    SEVERITY_WARNING,
    StaticScanResult,
    normalize_api_path,
)


DEFAULT_LUA_ROOT_CANDIDATES = (
    "Assets/Game/LuaScripts",
    "Assets/LuaScripts",
    "Assets/LuaFramework/LuaScripts",
)

# Mirrors the XLua editor collector used by C:\NuoYaIdle\Client: project Lua first,
# then TPF package Framework/LuaScripts folders resolved under Library/PackageCache.
PACKAGE_FRAMEWORK_LUA_ROOT_PATTERNS = (
    "Packages/*/Framework/LuaScripts",
    "Library/PackageCache/*/Framework/LuaScripts",
)

PACKAGE_FALLBACK_LUA_ROOT_PATTERNS = (
    "Packages/*/LuaScripts",
    "Packages/*/Lua",
)

DEFAULT_MOCK_MODULES = {
    # XLua preloads these as C# singleton objects in package.loaded.
    "AssetManager",
    "Network",
    "NetworkManager",
    # Development/native modules that are not shipped as Lua source.
    "emmy_core",
    "rapidjson",
    "cjson",
    "pb",
    "pbc",
    "protoc",
    "lsqlite3",
    "ssl.https",
    "socket.core",
    "mime.core",
    "hotfix_id_map",
    "test",
}

LUA_STDLIB_MODULES = {
    "coroutine",
    "debug",
    "io",
    "math",
    "os",
    "package",
    "string",
    "table",
    "utf8",
}

REQUIRE_RE = re.compile(r"""\brequire\s*\(?\s*["']([^"']+)["']\s*\)?""")
CS_PATH_RE = re.compile(r"""\bCS(?:\.[A-Za-z_][A-Za-z0-9_]*)+""")
LINE_COMMENT_RE = re.compile(r"--[^\n]*")
BLOCK_COMMENT_RE = re.compile(r"--\[\[.*?\]\]", re.DOTALL)


@dataclass
class LuaProject:
    """A discovered Unity Lua project."""

    root: Path
    lua_roots: list[Path]
    module_to_path: dict[str, Path] = field(default_factory=dict)
    duplicates: dict[str, list[Path]] = field(default_factory=dict)

    def resolve_module(self, module: str) -> Path | None:
        return self.module_to_path.get(normalize_module_name(module))

    def module_name_for_path(self, path: str | Path) -> str | None:
        file_path = Path(path).resolve()
        for root in self.lua_roots:
            root_path = root.resolve()
            try:
                rel = file_path.relative_to(root_path)
            except ValueError:
                continue
            if rel.suffix.lower() != ".lua":
                return None
            return rel.with_suffix("").as_posix().replace("/", ".")
        return None

    def to_dict(self) -> dict:
        return {
            "root": str(self.root),
            "lua_roots": [str(path) for path in self.lua_roots],
            "module_count": len(self.module_to_path),
            "duplicate_count": len(self.duplicates),
            "duplicates": {key: [str(path) for path in value] for key, value in self.duplicates.items()},
        }


def normalize_module_name(module: str) -> str:
    """Normalize Lua module references to dotted module names."""

    return module.strip().replace("\\", "/").replace("/", ".").removesuffix(".lua")


def lua_module_aliases(module: str) -> list[str]:
    """Return loader aliases used by bundled third-party Lua packages."""

    if not module.startswith("LuaSocket."):
        return []

    suffix = module.removeprefix("LuaSocket.")
    if suffix == "socket":
        return ["socket"]
    if suffix == "mime":
        return ["mime"]
    if suffix == "ltn12":
        return ["ltn12"]
    return [f"socket.{suffix}"]


def read_text_best_effort(path: Path) -> str:
    """Read project files that may mix UTF-8 and legacy Chinese encodings."""

    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
    return path.read_text(encoding="utf-8", errors="replace")


def discover_lua_roots(project_root: str | Path, extra_roots: Iterable[str | Path] | None = None) -> list[Path]:
    """Discover Lua roots using this project's XLua loader conventions."""

    root = Path(project_root)
    candidates: list[Path] = []
    for rel in DEFAULT_LUA_ROOT_CANDIDATES:
        candidates.append(root / rel)

    for pattern in PACKAGE_FRAMEWORK_LUA_ROOT_PATTERNS:
        candidates.extend(sorted(root.glob(pattern)))

    for pattern in PACKAGE_FALLBACK_LUA_ROOT_PATTERNS:
        candidates.extend(sorted(root.glob(pattern)))

    for item in extra_roots or []:
        path = Path(item)
        candidates.append(path if path.is_absolute() else root / path)

    seen: set[Path] = set()
    roots: list[Path] = []
    for candidate in candidates:
        resolved = candidate.resolve()
        if candidate.exists() and resolved not in seen:
            roots.append(candidate)
            seen.add(resolved)
    return roots


def load_project(project_root: str | Path, lua_roots: Iterable[str | Path] | None = None) -> LuaProject:
    """Build a Lua module index for a Unity project."""

    root = Path(project_root)
    roots = discover_lua_roots(root, lua_roots)
    project = LuaProject(root=root, lua_roots=roots)

    seen: dict[str, list[Path]] = {}
    for lua_root in roots:
        for file_path in sorted(lua_root.rglob("*.lua")):
            rel = file_path.relative_to(lua_root)
            module = rel.with_suffix("").as_posix().replace("/", ".")
            seen.setdefault(module, []).append(file_path)
            for alias in lua_module_aliases(module):
                seen.setdefault(alias, []).append(file_path)

    for module, paths in seen.items():
        project.module_to_path[module] = paths[0]
        if len(paths) > 1:
            project.duplicates[module] = paths
    return project


def strip_lua_comments(source: str) -> str:
    """Strip comments while preserving line count for simple regex scanning."""

    def keep_lines(match: re.Match[str]) -> str:
        return "\n" * match.group(0).count("\n")

    source = BLOCK_COMMENT_RE.sub(keep_lines, source)
    return LINE_COMMENT_RE.sub("", source)


def scan_lua_file(path: Path) -> tuple[list[LuaModuleRef], list[CSharpRef]]:
    """Scan one Lua file for require and CS.* references."""

    raw_source = read_text_best_effort(path)
    source = strip_lua_comments(raw_source)
    requires: list[LuaModuleRef] = []
    csharp_refs: list[CSharpRef] = []

    for line_no, line in enumerate(source.splitlines(), start=1):
        for match in REQUIRE_RE.finditer(line):
            requires.append(LuaModuleRef(normalize_module_name(match.group(1)), str(path), line_no))
        for match in CS_PATH_RE.finditer(line):
            csharp_refs.append(CSharpRef(normalize_api_path(match.group(0)), str(path), line_no))
    return requires, csharp_refs


def resolve_target_module(project: LuaProject, target: str) -> tuple[str, Path | None]:
    """Resolve a CLI target into a Lua module and file path."""

    module_part = target
    if ":" in module_part:
        module_part = module_part.split(":", 1)[0]
    elif "#" in module_part:
        module_part = module_part.split("#", 1)[0]

    possible_path = Path(module_part)
    if possible_path.suffix.lower() == ".lua":
        file_path = possible_path if possible_path.is_absolute() else project.root / possible_path
        module = project.module_name_for_path(file_path) or file_path.stem
        return module, file_path if file_path.exists() else None

    module = normalize_module_name(module_part)
    return module, project.resolve_module(module)


def dependency_scan(
    project: LuaProject,
    target: str,
    contract=None,
    mode: str = "smoke",
    max_depth: int = 8,
    max_lua_modules: int = 120,
    max_external_apis: int = 300,
    mock_modules: set[str] | None = None,
) -> StaticScanResult:
    """BFS scan Lua dependencies without executing module top-level code."""

    target_module, target_path = resolve_target_module(project, target)
    result = StaticScanResult(target=target)

    if target_path is None:
        result.diagnostics.append(
            Diagnostic(
                code="RequireNotFound",
                severity=SEVERITY_ERROR,
                message=f"Target Lua module not found: {target_module}",
                module=target_module,
                suggestion="Check the module name or add the Lua root with --lua-root.",
            )
        )
        return result

    queue = deque([(target_module, target_path, 0)])
    visited: set[str] = set()
    external_api_seen: set[str] = set()
    allowed_mock_modules = set(DEFAULT_MOCK_MODULES)
    if mock_modules:
        allowed_mock_modules.update(normalize_module_name(item) for item in mock_modules)

    while queue:
        module, path, depth = queue.popleft()
        if module in visited:
            continue
        visited.add(module)
        result.modules.append(module)
        result.max_depth = max(result.max_depth, depth)

        if len(visited) > max_lua_modules:
            result.diagnostics.append(
                Diagnostic(
                    code="RequireBudgetExceeded",
                    severity=SEVERITY_ERROR,
                    message=f"Lua module budget exceeded: {len(visited)} > {max_lua_modules}",
                    module=module,
                )
            )
            break

        requires, refs = scan_lua_file(path)
        result.requires.extend(requires)
        result.csharp_refs.extend(refs)

        for ref in refs:
            external_api_seen.add(ref.api)
            if len(external_api_seen) > max_external_apis:
                result.diagnostics.append(
                    Diagnostic(
                        code="ExternalApiBudgetExceeded",
                        severity=SEVERITY_ERROR,
                        message=f"C# API budget exceeded: {len(external_api_seen)} > {max_external_apis}",
                        path=ref.path,
                        line=ref.line,
                    )
                )
                break

            if contract and not contract.has_path(ref.api):
                severity = SEVERITY_ERROR if mode == "strict" else SEVERITY_WARNING
                result.diagnostics.append(
                    Diagnostic(
                        code="CSharpApiUnknown",
                        severity=severity,
                        message=f"C# path is not present in generated metadata: {ref.api}",
                        path=ref.path,
                        line=ref.line,
                        api=ref.api,
                    )
                )

        if depth >= max_depth:
            if requires:
                result.diagnostics.append(
                    Diagnostic(
                        code="RequireDepthExceeded",
                        severity=SEVERITY_ERROR,
                        message=f"Require depth exceeded at {module}: {depth} >= {max_depth}",
                        path=str(path),
                    )
                )
            continue

        for required in requires:
            required_path = project.resolve_module(required.module)
            if required_path is None:
                if required.module in LUA_STDLIB_MODULES:
                    continue
                if required.module in allowed_mock_modules:
                    result.diagnostics.append(
                        Diagnostic(
                            code="RequireMockedBoundary",
                            severity=SEVERITY_WARNING if mode == "learning" else SEVERITY_INFO,
                            message=f"Required module is an explicit mock boundary: {required.module}",
                            path=required.path,
                            line=required.line,
                            module=required.module,
                        )
                    )
                    continue
                result.diagnostics.append(
                    Diagnostic(
                        code="RequireNotFound",
                        severity=SEVERITY_ERROR,
                        message=f"Required Lua module not found: {required.module}",
                        path=required.path,
                        line=required.line,
                        module=required.module,
                        suggestion=(
                            "Check spelling and match the module name to Assets/Game/LuaScripts "
                            "or a package Framework/LuaScripts root."
                        ),
                    )
                )
                continue
            if required.module not in visited:
                queue.append((required.module, required_path, depth + 1))

    return result
