"""Public runner API for the headless Lua test skill."""

from __future__ import annotations

from pathlib import Path
from typing import Optional
import json

from .contracts import generate_contract_from_project, load_project_contract, write_contract
from .lua_host import LuaTestFixture, LuaTestHost, LuaTestOptions
from .models import ApiContract, TestSuite
from .path_replay import plan_path as build_path_plan
from .path_replay import scan_files_spread
from .project import dependency_scan, load_project, normalize_module_name

REPO_ROOT = Path(__file__).resolve().parents[3]

try:
    from tools.config import get_data_dir
    from tools.sqlite_client import SQLiteClient
except Exception:  # pragma: no cover - import fallback for standalone skill usage
    get_data_dir = None
    SQLiteClient = None


def get_test_db_path() -> str:
    """Return the SQLite path used for persisted Lua test results."""

    if get_data_dir is None:
        return str(Path.home() / ".ny-harness" / "data" / "lua_test_results.db")
    return str(get_data_dir() / "lua_test_results.db")


def check_runtime(project_root: str | None = None) -> dict:
    """Check local Python/Lua runtime and optional project metadata."""

    try:
        import lupa

        lupa_status = {
            "installed": True,
            "version": getattr(lupa, "__version__", "unknown"),
        }
    except ImportError:
        lupa_status = {
            "installed": False,
            "message": "Install Python package 'lupa' to run headless Lua tests.",
        }

    payload = {
        "runner": "lupa",
        "lupa": lupa_status,
    }
    if project_root:
        project = load_project(project_root)
        contract = generate_contract_from_project(project_root)
        payload["project"] = project.to_dict()
        payload["contract"] = {
            "api_count": len(contract.members),
            "type_count": len(contract.types),
            "generated_from_count": len(contract.generated_from),
        }
    return payload


def build_contract(project_root: str, output: str | None = None) -> dict:
    """Generate and persist XLua C# API metadata."""

    contract = generate_contract_from_project(project_root)
    output_path = Path(output) if output else Path(project_root) / ".lua-test-cache" / "api_contract.generated.json"
    write_contract(contract, output_path)
    return {
        "success": True,
        "path": str(output_path),
        "api_count": len(contract.members),
        "type_count": len(contract.types),
        "generated_from_count": len(contract.generated_from),
    }


def analyze_target(
    project_root: str,
    target: str,
    mode: str = "smoke",
    lua_roots: list[str] | None = None,
    contract_path: str | None = None,
    override_paths: list[str] | None = None,
    regenerate_contract: bool = False,
    max_depth: int = 8,
    max_lua_modules: int = 120,
    max_external_apis: int = 300,
) -> dict:
    """Static scan a Lua target without executing top-level Lua code."""

    project = load_project(project_root, lua_roots)
    contract = load_project_contract(
        project_root,
        generated_path=contract_path,
        override_paths=override_paths,
        regenerate=regenerate_contract,
    )
    result = dependency_scan(
        project,
        target,
        contract=contract,
        mode=mode,
        max_depth=max_depth,
        max_lua_modules=max_lua_modules,
        max_external_apis=max_external_apis,
    )
    payload = result.to_dict()
    payload["project"] = project.to_dict()
    return payload


def run_target(
    project_root: str,
    target: str,
    fixture_path: str | None = None,
    fixture_data: dict | None = None,
    mode: str = "smoke",
    lua_roots: list[str] | None = None,
    contract_path: str | None = None,
    override_paths: list[str] | None = None,
    regenerate_contract: bool = False,
    report_path: str | None = None,
    preload_modules: list[str] | None = None,
    max_depth: int = 8,
    max_lua_modules: int = 120,
    max_external_apis: int = 300,
) -> TestSuite:
    """Run a target through the guarded headless Lua host."""

    project = load_project(project_root, lua_roots)
    contract = load_project_contract(
        project_root,
        generated_path=contract_path,
        override_paths=override_paths,
        regenerate=regenerate_contract,
    )
    if fixture_data is not None:
        fixture = LuaTestFixture.from_dict(fixture_data)
    else:
        fixture = LuaTestFixture.from_path(fixture_path)

    effective_target = fixture.target or target
    preloads = list(LuaTestOptions().preload_modules)
    for module in preload_modules or []:
        normalized = normalize_module_name(module)
        if normalized not in preloads:
            preloads.append(normalized)

    options = LuaTestOptions(
        mode=mode,
        max_depth=max_depth,
        max_lua_modules=max_lua_modules,
        max_external_apis=max_external_apis,
        preload_modules=tuple(preloads),
    )
    suite = LuaTestHost(project, contract, fixture, options).run(effective_target)
    if report_path:
        write_report(suite, report_path)
    return suite


def scan_files(
    project_root: str,
    files: list[str],
    lua_roots: list[str] | None = None,
    report_path: str | None = None,
    max_down_depth: int = 8,
    max_up_depth: int = 3,
) -> dict:
    """Scan from multiple changed files and return an auditable spread graph."""

    project = load_project(project_root, lua_roots)
    payload = scan_files_spread(
        project,
        files,
        max_down_depth=max_down_depth,
        max_up_depth=max_up_depth,
    )
    payload["project"] = project.to_dict()
    if report_path:
        write_json_report(payload, report_path)
    return payload


def plan_path(
    project_root: str,
    target: str,
    files: list[str] | None = None,
    lua_roots: list[str] | None = None,
    report_path: str | None = None,
    max_up_depth: int = 4,
    max_candidates: int = 20,
) -> dict:
    """Plan candidate outer entries that may naturally reach the target."""

    project = load_project(project_root, lua_roots)
    payload = build_path_plan(
        project,
        target,
        files=files,
        max_up_depth=max_up_depth,
        max_candidates=max_candidates,
    )
    payload["project"] = project.to_dict()
    if report_path:
        write_json_report(payload, report_path)
    return payload


def run_path(
    project_root: str,
    entry: str | None,
    target: str,
    fixture_path: str | None = None,
    fixture_data: dict | None = None,
    files: list[str] | None = None,
    mode: str = "smoke",
    lua_roots: list[str] | None = None,
    contract_path: str | None = None,
    override_paths: list[str] | None = None,
    regenerate_contract: bool = False,
    report_path: str | None = None,
    preload_modules: list[str] | None = None,
    max_depth: int = 8,
    max_lua_modules: int = 120,
    max_external_apis: int = 300,
    max_up_depth: int = 4,
) -> TestSuite:
    """Run an outer entry and verify that the target function is reached."""

    project = load_project(project_root, lua_roots)
    contract = load_project_contract(
        project_root,
        generated_path=contract_path,
        override_paths=override_paths,
        regenerate=regenerate_contract,
    )
    if fixture_data is not None:
        fixture = LuaTestFixture.from_dict(fixture_data)
    else:
        fixture = LuaTestFixture.from_path(fixture_path)

    plan = build_path_plan(project, target, files=files, max_up_depth=max_up_depth)
    effective_entry = entry or (plan.get("selected") or {}).get("entry")
    if not effective_entry:
        effective_entry = target

    preloads = list(LuaTestOptions().preload_modules)
    for module in preload_modules or []:
        normalized = normalize_module_name(module)
        if normalized not in preloads:
            preloads.append(normalized)

    options = LuaTestOptions(
        mode=mode,
        max_depth=max_depth,
        max_lua_modules=max_lua_modules,
        max_external_apis=max_external_apis,
        preload_modules=tuple(preloads),
    )
    suite = LuaTestHost(project, contract, fixture, options).run_path(effective_entry, target, plan=plan)
    if report_path:
        write_report(suite, report_path)
    return suite


def write_report(suite: TestSuite, report_path: str | Path):
    """Write a JSON test report."""

    path = Path(report_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    suite.report_path = str(path)
    path.write_text(json.dumps(suite.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")


def write_json_report(payload: dict, report_path: str | Path):
    """Write a JSON report for non-suite graph commands."""

    path = Path(report_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload["report_path"] = str(path)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


class TestRunner:
    """Persisted runner wrapper."""

    def __init__(self, db_path: Optional[str] = None):
        if SQLiteClient is None:
            raise RuntimeError("tools.sqlite_client is unavailable")
        self.db = SQLiteClient(db_path or get_test_db_path())

    def save_result(self, suite: TestSuite) -> str:
        self.db.insert(suite.suite_id, suite.to_dict())
        return suite.suite_id

    def get_result(self, suite_id: str) -> Optional[TestSuite]:
        data = self.db.get(suite_id)
        return TestSuite(**data) if data else None

    def list_results(self) -> list[dict]:
        return self.db.get_all()

    def search_results(self, query: str) -> list[dict]:
        return self.db.search(query, field="name")

    def run_and_save(self, **kwargs) -> dict:
        suite = run_target(**kwargs)
        suite_id = self.save_result(suite)
        return {
            "success": suite.all_passed,
            "suite_id": suite_id,
            "summary": {
                "total": suite.total,
                "passed": suite.passed,
                "failed": suite.failed,
                "errors": suite.errors,
                "duration": suite.duration,
                "all_passed": suite.all_passed,
                "diagnostics": [item.to_dict() for item in suite.diagnostics],
                "calls": suite.calls,
            },
        }


def list_modules(project_root: str, lua_roots: list[str] | None = None) -> dict:
    """List indexed Lua modules for a project."""

    project = load_project(project_root, lua_roots)
    return {
        "project": str(project.root),
        "lua_roots": [str(path) for path in project.lua_roots],
        "count": len(project.module_to_path),
        "modules": {module: str(path) for module, path in sorted(project.module_to_path.items())},
        "duplicates": {module: [str(path) for path in paths] for module, paths in project.duplicates.items()},
    }
