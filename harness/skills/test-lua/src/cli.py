"""CLI for the headless Lua dynamic test runner."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from .contracts import write_contract
from .models import ApiArgument, ApiContract, ApiMember
from .run import (
    TestRunner,
    analyze_target,
    build_contract,
    check_runtime,
    list_modules,
    plan_path,
    run_path,
    run_target,
    scan_files,
)


def print_json(data, exit_code: int = 0):
    print(json.dumps(data, ensure_ascii=False, indent=2))
    if exit_code:
        sys.exit(exit_code)


def split_csv(values: list[str] | None) -> list[str]:
    result: list[str] = []
    for value in values or []:
        result.extend(item for item in value.split(",") if item)
    return result


def cmd_check(args):
    print_json(check_runtime(args.project))


def cmd_scan_project(args):
    payload = list_modules(args.project, split_csv(args.lua_root))
    payload["contract"] = build_contract(args.project, args.contract_out)
    print_json(payload)


def cmd_build_contract(args):
    print_json(build_contract(args.project, args.output))


def cmd_list(args):
    payload = list_modules(args.project, split_csv(args.lua_root))
    if not args.include_modules:
        payload.pop("modules", None)
    print_json(payload)


def cmd_analyze(args):
    payload = analyze_target(
        args.project,
        args.target,
        mode=args.mode,
        lua_roots=split_csv(args.lua_root),
        contract_path=args.contract,
        override_paths=split_csv(args.override),
        regenerate_contract=args.regenerate_contract,
        max_depth=args.max_depth,
        max_lua_modules=args.max_lua_modules,
        max_external_apis=args.max_external_apis,
    )
    has_error = any(item["severity"] == "error" for item in payload["diagnostics"])
    print_json(payload, 1 if has_error else 0)


def cmd_scan_files(args):
    payload = scan_files(
        project_root=args.project,
        files=split_csv(args.file),
        lua_roots=split_csv(args.lua_root),
        report_path=args.report,
        max_down_depth=args.max_down_depth,
        max_up_depth=args.max_up_depth,
    )
    has_error = any(not item.get("module") for item in payload.get("seeds", []))
    print_json(payload, 1 if has_error else 0)


def cmd_plan_path(args):
    payload = plan_path(
        project_root=args.project,
        target=args.target,
        files=split_csv(args.file),
        lua_roots=split_csv(args.lua_root),
        report_path=args.report,
        max_up_depth=args.max_up_depth,
        max_candidates=args.max_candidates,
    )
    has_error = any(item["severity"] == "error" for item in payload.get("diagnostics", []))
    print_json(payload, 1 if has_error else 0)


def cmd_run(args):
    suite = run_target(
        project_root=args.project,
        target=args.target,
        fixture_path=args.fixture,
        mode=args.mode,
        lua_roots=split_csv(args.lua_root),
        contract_path=args.contract,
        override_paths=split_csv(args.override),
        regenerate_contract=args.regenerate_contract,
        report_path=args.report,
        preload_modules=split_csv(args.preload),
        max_depth=args.max_depth,
        max_lua_modules=args.max_lua_modules,
        max_external_apis=args.max_external_apis,
    )
    print_json(suite.to_dict(), 0 if suite.all_passed else 1)


def cmd_run_path(args):
    suite = run_path(
        project_root=args.project,
        entry=args.entry,
        target=args.target,
        fixture_path=args.fixture,
        files=split_csv(args.file),
        mode=args.mode,
        lua_roots=split_csv(args.lua_root),
        contract_path=args.contract,
        override_paths=split_csv(args.override),
        regenerate_contract=args.regenerate_contract,
        report_path=args.report,
        preload_modules=split_csv(args.preload),
        max_depth=args.max_depth,
        max_lua_modules=args.max_lua_modules,
        max_external_apis=args.max_external_apis,
        max_up_depth=args.max_up_depth,
    )
    print_json(suite.to_dict(), 0 if suite.all_passed else 1)


def cmd_run_save(args):
    runner = TestRunner()
    result = runner.run_and_save(
        project_root=args.project,
        target=args.target,
        fixture_path=args.fixture,
        mode=args.mode,
        lua_roots=split_csv(args.lua_root),
        contract_path=args.contract,
        override_paths=split_csv(args.override),
        regenerate_contract=args.regenerate_contract,
        report_path=args.report,
        preload_modules=split_csv(args.preload),
        max_depth=args.max_depth,
        max_lua_modules=args.max_lua_modules,
        max_external_apis=args.max_external_apis,
    )
    print_json(result, 0 if result["success"] else 1)


def cmd_get(args):
    runner = TestRunner()
    result = runner.get_result(args.suite_id)
    if not result:
        print_json({"error": "Test result not found"}, 1)
    print_json(result.to_dict())


def cmd_list_results(_args):
    runner = TestRunner()
    print_json(runner.list_results())


def cmd_search(args):
    runner = TestRunner()
    print_json(runner.search_results(args.query))


def create_poc_files(root: Path):
    lua_root = root / "Lua"
    fixture_root = root / "fixtures"
    lua_root.mkdir(parents=True)
    fixture_root.mkdir(parents=True)
    (lua_root / "Common").mkdir()

    (lua_root / "RewardPanel.lua").write_text(
        """
local ItemHelper = require("Common.ItemHelper")

local RewardPanel = {}

function RewardPanel:OnOpen(params)
    local itemId = params.itemId
    local count = CS.Game.BagService.GetItemCount(itemId)
    local itemName = ItemHelper.GetItemName(itemId)

    CS.Game.UIHelper.SetText(self.txtName, itemName)
    CS.Game.UIHelper.SetText(self.txtCount, count)

    return {
        itemId = itemId,
        count = count,
        itemName = itemName
    }
end

return RewardPanel
""".lstrip(),
        encoding="utf-8",
    )
    (lua_root / "Common" / "ItemHelper.lua").write_text(
        """
local ItemHelper = {}

function ItemHelper.GetItemName(itemId)
    return "Item_" .. tostring(itemId)
end

return ItemHelper
""".lstrip(),
        encoding="utf-8",
    )
    fixture = {
        "target": "RewardPanel:OnOpen",
        "input": {"params": {"itemId": 1001}},
        "self": {
            "txtName": {"__mock_type": "UnityEngine.UI.Text", "__name": "txtName"},
            "txtCount": {"__mock_type": "UnityEngine.UI.Text", "__name": "txtCount"},
        },
        "mocks": {
            "CS.Game.BagService.GetItemCount": [
                {"when": [1001], "return": 5},
            ]
        },
    }
    fixture_path = fixture_root / "reward_panel_fixture.json"
    fixture_path.write_text(json.dumps(fixture, ensure_ascii=False, indent=2), encoding="utf-8")

    contract = ApiContract()
    contract.add_member(
        ApiMember(
            path="CS.Game.BagService.GetItemCount",
            owner="CS.Game.BagService",
            name="GetItemCount",
            call_kind="static",
            args=[ApiArgument("itemId", "int")],
            returns="int",
        )
    )
    contract.add_member(
        ApiMember(
            path="CS.Game.UIHelper.SetText",
            owner="CS.Game.UIHelper",
            name="SetText",
            call_kind="static",
            args=[ApiArgument("target", "UnityEngine.UI.Text"), ApiArgument("value", "string|number")],
            returns="void",
        )
    )
    contract_path = root / ".lua-test-cache" / "api_contract.generated.json"
    write_contract(contract, contract_path)
    return lua_root, fixture_path, contract_path


def run_poc_payload():
    with tempfile.TemporaryDirectory(prefix="lua-test-poc-") as tmp:
        project_root = Path(tmp)
        lua_root, fixture_path, contract_path = create_poc_files(project_root)

        positive = run_target(
            project_root=str(project_root),
            target="RewardPanel:OnOpen",
            fixture_path=str(fixture_path),
            lua_roots=[str(lua_root)],
            contract_path=str(contract_path),
            mode="smoke",
        )

        bad_require = (lua_root / "RewardPanel.lua").read_text(encoding="utf-8").replace(
            'require("Common.ItemHelper")',
            'require("Common.ItemHleper")',
        )
        (lua_root / "RewardPanel.lua").write_text(bad_require, encoding="utf-8")
        require_failure = run_target(
            project_root=str(project_root),
            target="RewardPanel:OnOpen",
            fixture_path=str(fixture_path),
            lua_roots=[str(lua_root)],
            contract_path=str(contract_path),
            mode="smoke",
        )

        (lua_root / "RewardPanel.lua").write_text(bad_require.replace("ItemHleper", "ItemHelper"), encoding="utf-8")
        bad_api = (lua_root / "RewardPanel.lua").read_text(encoding="utf-8").replace(
            "CS.Game.BagService.GetItemCount",
            "CS.Game.BagServcie.GetItemCount",
        )
        (lua_root / "RewardPanel.lua").write_text(bad_api, encoding="utf-8")
        api_failure = run_target(
            project_root=str(project_root),
            target="RewardPanel:OnOpen",
            fixture_path=str(fixture_path),
            lua_roots=[str(lua_root)],
            contract_path=str(contract_path),
            mode="smoke",
        )

        payload = {
            "positive": positive.to_dict(),
            "require_failure": require_failure.to_dict(),
            "api_failure": api_failure.to_dict(),
        }
        ok = positive.all_passed and not require_failure.all_passed and not api_failure.all_passed
        return payload, ok


def cmd_run_poc(_args):
    payload, ok = run_poc_payload()
    print_json(payload, 0 if ok else 1)


def write_verify_json(path: Path, payload: dict) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(path)


def step_payload(name: str, passed: bool, report_path: str | None = None, **details) -> dict:
    payload = {
        "name": name,
        "passed": passed,
    }
    if report_path:
        payload["report_path"] = report_path
    payload.update({key: value for key, value in details.items() if value not in (None, [], {})})
    return payload


def cmd_verify(args):
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = Path(args.out_dir) if args.out_dir else Path(__file__).resolve().parents[3] / "output" / "test-lua-verify" / timestamp
    out_dir.mkdir(parents=True, exist_ok=True)

    lua_roots = split_csv(args.lua_root)
    files = split_csv(args.file)
    overrides = split_csv(args.override)
    preloads = split_csv(args.preload)
    steps = []

    check = check_runtime(args.project)
    check_report = write_verify_json(out_dir / "01-check.json", check)
    project_info = check.get("project") or {}
    contract_info = check.get("contract") or {}
    check_ok = bool(check.get("lupa", {}).get("installed")) and bool(project_info.get("module_count"))
    steps.append(
        step_payload(
            "check-runtime-and-project",
            check_ok,
            check_report,
            module_count=project_info.get("module_count"),
            api_count=contract_info.get("api_count"),
        )
    )

    poc_payload, poc_ok = run_poc_payload()
    poc_report = write_verify_json(out_dir / "02-poc.json", poc_payload)
    steps.append(
        step_payload(
            "built-in-poc",
            poc_ok,
            poc_report,
            expected="positive passes; bad require and bad C# API fail",
        )
    )

    if files:
        scan_report_path = out_dir / "03-scan-files.json"
        scan_payload = scan_files(
            project_root=args.project,
            files=files,
            lua_roots=lua_roots,
            report_path=str(scan_report_path),
            max_down_depth=args.max_down_depth,
            max_up_depth=args.max_up_depth,
        )
        scan_ok = all(seed.get("module") for seed in scan_payload.get("seeds", []))
        steps.append(
            step_payload(
                "scan-files-spread-graph",
                scan_ok,
                str(scan_report_path),
                seed_count=len(scan_payload.get("seeds", [])),
                node_count=len(scan_payload.get("nodes", [])),
                edge_count=len(scan_payload.get("edges", [])),
                has_mermaid=bool(scan_payload.get("mermaid")),
            )
        )

    if args.target:
        plan_report_path = out_dir / "04-plan-path.json"
        plan_payload = plan_path(
            project_root=args.project,
            target=args.target,
            files=files,
            lua_roots=lua_roots,
            report_path=str(plan_report_path),
            max_up_depth=args.max_up_depth,
            max_candidates=args.max_candidates,
        )
        plan_errors = [item for item in plan_payload.get("diagnostics", []) if item.get("severity") == "error"]
        selected = plan_payload.get("selected") or {}
        plan_ok = not plan_errors and bool(selected.get("entry"))
        steps.append(
            step_payload(
                "plan-path",
                plan_ok,
                str(plan_report_path),
                selected_entry=selected.get("entry"),
                candidate_count=len(plan_payload.get("candidates", [])),
                has_mermaid=bool((plan_payload.get("graph") or {}).get("mermaid")),
            )
        )

        if not args.skip_run:
            run_report_path = out_dir / "05-run-path.json"
            suite = run_path(
                project_root=args.project,
                entry=args.entry,
                target=args.target,
                fixture_path=args.fixture,
                files=files,
                mode=args.mode,
                lua_roots=lua_roots,
                contract_path=args.contract,
                override_paths=overrides,
                regenerate_contract=args.regenerate_contract,
                report_path=str(run_report_path),
                preload_modules=preloads,
                max_depth=args.max_depth,
                max_lua_modules=args.max_lua_modules,
                max_external_apis=args.max_external_apis,
                max_up_depth=args.max_up_depth,
            )
            replay = (suite.scan or {}).get("path_replay", {})
            steps.append(
                step_payload(
                    "run-path-target-hit",
                    suite.all_passed,
                    str(run_report_path),
                    target_hits=len(replay.get("target_hits", [])),
                    loaded_modules=len(replay.get("runtime_load_order", [])),
                    csharp_or_lua_mock_calls=len(suite.calls),
                    diagnostics=[item.to_dict() for item in suite.diagnostics],
                )
            )

    summary_report_path = out_dir / "summary.json"
    summary = {
        "success": all(step["passed"] for step in steps),
        "out_dir": str(out_dir),
        "summary_report": str(summary_report_path),
        "project": args.project,
        "target": args.target,
        "entry": args.entry,
        "files": files,
        "steps": steps,
        "how_to_read": [
            "01-check.json confirms project indexing and C# contract generation.",
            "02-poc.json proves the runner can distinguish pass, missing require, and bad C# API.",
            "03-scan-files.json contains nodes/edges/mermaid for spread verification when --file is provided.",
            "04-plan-path.json shows selected entry and candidate paths when --target is provided.",
            "05-run-path.json proves runtime load order, target_hits, and mocked CS/Lua calls when execution is enabled.",
        ],
    }
    write_verify_json(summary_report_path, summary)
    print_json(summary, 0 if summary["success"] else 1)


def add_common_run_args(parser: argparse.ArgumentParser):
    parser.add_argument("--project", required=True, help="Unity project root, e.g. C:\\NuoYaIdle\\Client")
    parser.add_argument("--target", required=True, help="Lua target, e.g. GUI.Foo.Bar:OnOpen")
    parser.add_argument("--fixture", help="Fixture JSON path")
    parser.add_argument("--mode", choices=["learning", "smoke", "strict"], default="smoke")
    parser.add_argument("--lua-root", action="append", help="Additional Lua root; repeat or comma-separate")
    parser.add_argument("--contract", help="Generated contract JSON path")
    parser.add_argument("--override", action="append", help="Override contract JSON path; repeat or comma-separate")
    parser.add_argument("--regenerate-contract", action="store_true", help="Regenerate project contract first")
    parser.add_argument("--report", help="Write JSON report to this path")
    parser.add_argument("--preload", action="append", help="Additional Lua module to load before the target")
    parser.add_argument("--max-depth", type=int, default=8)
    parser.add_argument("--max-lua-modules", type=int, default=120)
    parser.add_argument("--max-external-apis", type=int, default=300)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Headless Lua dynamic tester for Unity XLua projects")
    sub = parser.add_subparsers(dest="command")

    check = sub.add_parser("check", help="Check lupa and optional project metadata")
    check.add_argument("--project", help="Unity project root")

    scan_project = sub.add_parser("scan-project", help="Index Lua modules and generate C# contract")
    scan_project.add_argument("--project", required=True)
    scan_project.add_argument("--lua-root", action="append")
    scan_project.add_argument("--contract-out")

    build = sub.add_parser("build-contract", help="Generate C# API metadata from XLua wrappers")
    build.add_argument("--project", required=True)
    build.add_argument("--output")

    list_parser = sub.add_parser("list", help="List indexed Lua modules")
    list_parser.add_argument("--project", required=True)
    list_parser.add_argument("--lua-root", action="append")
    list_parser.add_argument("--include-modules", action="store_true")

    analyze = sub.add_parser("analyze", help="Static scan a Lua target")
    analyze.add_argument("--project", required=True)
    analyze.add_argument("--target", required=True)
    analyze.add_argument("--mode", choices=["learning", "smoke", "strict"], default="smoke")
    analyze.add_argument("--lua-root", action="append")
    analyze.add_argument("--contract")
    analyze.add_argument("--override", action="append")
    analyze.add_argument("--regenerate-contract", action="store_true")
    analyze.add_argument("--max-depth", type=int, default=8)
    analyze.add_argument("--max-lua-modules", type=int, default=120)
    analyze.add_argument("--max-external-apis", type=int, default=300)

    scan_files_parser = sub.add_parser("scan-files", help="Scan spread graph from changed Lua files")
    scan_files_parser.add_argument("--project", required=True)
    scan_files_parser.add_argument("--file", action="append", required=True, help="Changed Lua file; repeat or comma-separate")
    scan_files_parser.add_argument("--lua-root", action="append")
    scan_files_parser.add_argument("--report")
    scan_files_parser.add_argument("--max-down-depth", type=int, default=8)
    scan_files_parser.add_argument("--max-up-depth", type=int, default=3)

    plan = sub.add_parser("plan-path", help="Plan candidate outer entries for a target")
    plan.add_argument("--project", required=True)
    plan.add_argument("--target", required=True)
    plan.add_argument("--file", action="append", help="Changed Lua file; repeat or comma-separate")
    plan.add_argument("--lua-root", action="append")
    plan.add_argument("--report")
    plan.add_argument("--max-up-depth", type=int, default=4)
    plan.add_argument("--max-candidates", type=int, default=20)

    run = sub.add_parser("run", help="Run a Lua target with guarded require and C# mocks")
    add_common_run_args(run)

    path_run = sub.add_parser("run-path", help="Run an outer entry and verify the target is reached")
    add_common_run_args(path_run)
    path_run.add_argument("--entry", help="Outer entry target, e.g. Main:Start. If omitted, use plan-path selected entry.")
    path_run.add_argument("--file", action="append", help="Changed Lua file; repeat or comma-separate")
    path_run.add_argument("--max-up-depth", type=int, default=4)

    run_save = sub.add_parser("run-save", help="Run and persist a Lua test result")
    add_common_run_args(run_save)

    verify = sub.add_parser("verify", help="Run a convenient multi-step verification flow")
    verify.add_argument("--project", required=True)
    verify.add_argument("--target", help="Lua target to plan and replay")
    verify.add_argument("--entry", help="Outer entry target. If omitted, use plan-path selected entry.")
    verify.add_argument("--file", action="append", help="Changed Lua file; repeat or comma-separate")
    verify.add_argument("--fixture", help="Fixture JSON path for run-path")
    verify.add_argument("--out-dir", help="Directory for verification reports")
    verify.add_argument("--mode", choices=["learning", "smoke", "strict"], default="smoke")
    verify.add_argument("--lua-root", action="append")
    verify.add_argument("--contract")
    verify.add_argument("--override", action="append")
    verify.add_argument("--regenerate-contract", action="store_true")
    verify.add_argument("--preload", action="append")
    verify.add_argument("--skip-run", action="store_true", help="Only check, POC, scan, and plan; do not execute run-path")
    verify.add_argument("--max-depth", type=int, default=8)
    verify.add_argument("--max-lua-modules", type=int, default=120)
    verify.add_argument("--max-external-apis", type=int, default=300)
    verify.add_argument("--max-down-depth", type=int, default=8)
    verify.add_argument("--max-up-depth", type=int, default=4)
    verify.add_argument("--max-candidates", type=int, default=20)

    sub.add_parser("run-poc", help="Run built-in positive and negative POC checks")

    get_parser = sub.add_parser("get", help="Show a saved test suite")
    get_parser.add_argument("suite_id")

    sub.add_parser("list-results", help="List saved test suites")

    search = sub.add_parser("search", help="Search saved test suites")
    search.add_argument("query")

    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        return

    commands = {
        "check": cmd_check,
        "scan-project": cmd_scan_project,
        "build-contract": cmd_build_contract,
        "list": cmd_list,
        "analyze": cmd_analyze,
        "scan-files": cmd_scan_files,
        "plan-path": cmd_plan_path,
        "run": cmd_run,
        "run-path": cmd_run_path,
        "run-save": cmd_run_save,
        "verify": cmd_verify,
        "run-poc": cmd_run_poc,
        "get": cmd_get,
        "list-results": cmd_list_results,
        "search": cmd_search,
    }
    commands[args.command](args)


if __name__ == "__main__":
    main()
