"""Tests for the headless Lua dynamic runner."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest


test_dir = Path(__file__).resolve().parent
sys.path.insert(0, str(test_dir.parent))
sys.path.insert(0, str(test_dir.parents[3]))

from src.contracts import generate_contract_from_project, write_contract
from src.lua_host import LuaTestFixture, LuaTestHost, LuaTestOptions
from src.models import ApiArgument, ApiContract, ApiMember
from src.project import dependency_scan, load_project
from src.run import plan_path, run_path, run_target, scan_files


@pytest.fixture
def poc_project(tmp_path):
    lua_root = tmp_path / "Assets" / "Game" / "LuaScripts"
    lua_root.mkdir(parents=True)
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
    return { itemId = itemId, count = count, itemName = itemName }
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

    contract = ApiContract()
    contract.add_member(
        ApiMember(
            path="CS.Game.BagService.GetItemCount",
            owner="CS.Game.BagService",
            name="GetItemCount",
            args=[ApiArgument("itemId", "int")],
            returns="int",
        )
    )
    contract.add_member(
        ApiMember(
            path="CS.Game.UIHelper.SetText",
            owner="CS.Game.UIHelper",
            name="SetText",
            args=[ApiArgument("target", "UnityEngine.UI.Text"), ApiArgument("value", "string|number")],
            returns="void",
        )
    )
    contract_path = tmp_path / ".lua-test-cache" / "api_contract.generated.json"
    write_contract(contract, contract_path)
    fixture_path = tmp_path / "fixture.json"
    fixture_path.write_text(
        json.dumps(
            {
                "target": "RewardPanel:OnOpen",
                "input": {"params": {"itemId": 1001}},
                "self": {
                    "txtName": {"__mock_type": "UnityEngine.UI.Text", "__name": "txtName"},
                    "txtCount": {"__mock_type": "UnityEngine.UI.Text", "__name": "txtCount"},
                },
                "mocks": {
                    "CS.Game.BagService.GetItemCount": [{"when": [1001], "return": 5}],
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return tmp_path, lua_root, contract_path, fixture_path


def test_project_indexes_lua_modules(poc_project):
    project_root, _lua_root, _contract_path, _fixture_path = poc_project
    project = load_project(project_root)
    assert project.resolve_module("RewardPanel").name == "RewardPanel.lua"
    assert project.resolve_module("Common.ItemHelper").name == "ItemHelper.lua"


def test_project_discovers_package_cache_framework_lua(tmp_path):
    game_root = tmp_path / "Assets" / "Game" / "LuaScripts"
    package_root = tmp_path / "Library" / "PackageCache" / "com.syyx.tpfxlua@1.0.0" / "Framework" / "LuaScripts"
    game_root.mkdir(parents=True)
    package_root.mkdir(parents=True)

    (game_root / "App.lua").write_text(
        """
local UIWindow = require("UIWindow")
local socketUrl = require("socket.url")
return {
    windowName = UIWindow.name,
    socketUrl = socketUrl.name
}
""".lstrip(),
        encoding="utf-8",
    )
    (package_root / "LuaSocket").mkdir()
    (package_root / "UIWindow.lua").write_text(
        """
return {
    name = "framework-window"
}
""".lstrip(),
        encoding="utf-8",
    )
    (package_root / "LuaSocket" / "url.lua").write_text(
        """
return {
    name = "socket-url"
}
""".lstrip(),
        encoding="utf-8",
    )

    project = load_project(tmp_path)
    assert project.resolve_module("App").name == "App.lua"
    assert project.resolve_module("UIWindow").name == "UIWindow.lua"
    assert project.resolve_module("socket.url").name == "url.lua"

    scan = dependency_scan(project, "App", mode="strict")
    assert scan.diagnostics == []


def test_runtime_preloads_framework_global(tmp_path):
    game_root = tmp_path / "Assets" / "Game" / "LuaScripts"
    package_root = tmp_path / "Library" / "PackageCache" / "com.syyx.tpfxlua@1.0.0" / "Framework" / "LuaScripts"
    game_root.mkdir(parents=True)
    package_root.mkdir(parents=True)

    (package_root / "FrameworkGlobal.lua").write_text("GlobalValue = 123\nreturn true\n", encoding="utf-8")
    (game_root / "App.lua").write_text("return { value = GlobalValue }\n", encoding="utf-8")

    suite = run_target(project_root=str(tmp_path), target="App", mode="smoke")
    assert suite.all_passed
    assert '"value": 123' in suite.tests[0].message


def test_fixture_can_inject_lua_globals(tmp_path):
    lua_root = tmp_path / "Assets" / "Game" / "LuaScripts"
    lua_root.mkdir(parents=True)
    (lua_root / "Panel.lua").write_text(
        """
local Panel = {}

function Panel:Run()
    if Gate:Blocked() then
        return "blocked"
    end
    Codec.encode({ value = 1 })
    return Clock()
end

return Panel
""".lstrip(),
        encoding="utf-8",
    )

    suite = run_target(
        project_root=str(tmp_path),
        target="Panel:Run",
        fixture_data={
            "globals": {
                "Gate": {
                    "__mock_methods": {
                        "Blocked": {"return": False},
                    },
                },
                "Clock": {"__mock_return": 99},
                "Codec": {
                    "__mock_methods": {
                        "encode": {"return": "encoded"},
                    },
                },
            },
        },
        mode="smoke",
    )
    assert suite.all_passed
    assert suite.calls[0]["api"] == "LuaGlobal.Gate.Blocked"
    assert suite.calls[1]["api"] == "LuaGlobal.Codec.encode"
    assert suite.calls[1]["args"] == [{"value": 1}]
    assert suite.calls[2]["api"] == "LuaGlobal.Clock"


def test_scan_files_accepts_multiple_changed_files(tmp_path):
    lua_root = tmp_path / "Assets" / "Game" / "LuaScripts"
    lua_root.mkdir(parents=True)
    (lua_root / "A.lua").write_text('local B = require("B")\nreturn {}\n', encoding="utf-8")
    (lua_root / "B.lua").write_text("return {}\n", encoding="utf-8")
    (lua_root / "C.lua").write_text('local A = require("A")\nreturn {}\n', encoding="utf-8")

    payload = scan_files(
        project_root=str(tmp_path),
        files=[str(lua_root / "A.lua"), str(lua_root / "B.lua")],
        max_down_depth=4,
        max_up_depth=4,
    )

    modules = {node["module"] for node in payload["nodes"]}
    assert {"A", "B", "C"}.issubset(modules)
    assert "mermaid" in payload and "flowchart TD" in payload["mermaid"]


def test_run_path_replays_from_outer_entry_and_hits_target(tmp_path):
    lua_root = tmp_path / "Assets" / "Game" / "LuaScripts"
    lua_root.mkdir(parents=True)
    (lua_root / "Main.lua").write_text(
        """
local Router = require("Router")
local Main = {}

function Main:Start()
    return Router:OpenReward()
end

return Main
""".lstrip(),
        encoding="utf-8",
    )
    (lua_root / "Router.lua").write_text(
        """
local RewardPanel = require("RewardPanel")
local Router = {}

function Router:OpenReward()
    return RewardPanel:OnOpen({ itemId = 1001 })
end

return Router
""".lstrip(),
        encoding="utf-8",
    )
    (lua_root / "RewardPanel.lua").write_text(
        """
local RewardPanel = {}

function RewardPanel:OnOpen(params)
    return CS.Game.BagService.GetItemCount(params.itemId)
end

return RewardPanel
""".lstrip(),
        encoding="utf-8",
    )

    contract = ApiContract()
    contract.add_member(
        ApiMember(
            path="CS.Game.BagService.GetItemCount",
            owner="CS.Game.BagService",
            name="GetItemCount",
            args=[ApiArgument("itemId", "int")],
            returns="int",
        )
    )
    contract_path = tmp_path / ".lua-test-cache" / "api_contract.generated.json"
    write_contract(contract, contract_path)

    plan = plan_path(str(tmp_path), target="RewardPanel:OnOpen", max_up_depth=4)
    assert plan["selected"]["entry"] == "Main:Start"
    assert plan["selected"]["path_modules"] == ["Main", "Router", "RewardPanel"]

    suite = run_path(
        project_root=str(tmp_path),
        entry="Main:Start",
        target="RewardPanel:OnOpen",
        contract_path=str(contract_path),
        fixture_data={
            "mocks": {
                "CS.Game.BagService.GetItemCount": [{"when": [1001], "return": 5}],
            }
        },
        mode="smoke",
    )

    assert suite.all_passed
    replay = suite.scan["path_replay"]
    assert replay["target_hits"][0]["target"] == "RewardPanel:OnOpen"
    assert replay["runtime_load_order"][:3] == ["Main", "Router", "RewardPanel"]


def test_run_path_fails_when_entry_does_not_reach_target(tmp_path):
    lua_root = tmp_path / "Assets" / "Game" / "LuaScripts"
    lua_root.mkdir(parents=True)
    (lua_root / "Entry.lua").write_text(
        """
local Entry = {}
function Entry:Run()
    return "skip"
end
return Entry
""".lstrip(),
        encoding="utf-8",
    )
    (lua_root / "Target.lua").write_text(
        """
local Target = {}
function Target:Run()
    return true
end
return Target
""".lstrip(),
        encoding="utf-8",
    )
    contract_path = tmp_path / ".lua-test-cache" / "api_contract.generated.json"
    write_contract(ApiContract(), contract_path)

    suite = run_path(
        project_root=str(tmp_path),
        entry="Entry:Run",
        target="Target:Run",
        contract_path=str(contract_path),
        mode="smoke",
    )

    assert not suite.all_passed
    assert any(item.code == "TargetNotReached" for item in suite.diagnostics)


def test_dependency_scan_detects_require_and_cs(poc_project):
    project_root, _lua_root, contract_path, _fixture_path = poc_project
    project = load_project(project_root)
    contract = ApiContract.from_dict(json.loads(contract_path.read_text(encoding="utf-8")))
    scan = dependency_scan(project, "RewardPanel:OnOpen", contract=contract, mode="strict")
    assert "Common.ItemHelper" in [item.module for item in scan.requires]
    assert "CS.Game.BagService.GetItemCount" in [item.api for item in scan.csharp_refs]
    assert scan.diagnostics == []


def test_dependency_scan_fails_missing_require(poc_project):
    project_root, lua_root, contract_path, _fixture_path = poc_project
    path = lua_root / "RewardPanel.lua"
    path.write_text(path.read_text(encoding="utf-8").replace("Common.ItemHelper", "Common.ItemHleper"), encoding="utf-8")
    project = load_project(project_root)
    contract = ApiContract.from_dict(json.loads(contract_path.read_text(encoding="utf-8")))
    scan = dependency_scan(project, "RewardPanel:OnOpen", contract=contract, mode="strict")
    assert any(item.code == "RequireNotFound" for item in scan.diagnostics)


def test_run_target_passes_with_fixture(poc_project):
    project_root, _lua_root, contract_path, fixture_path = poc_project
    suite = run_target(
        project_root=str(project_root),
        target="RewardPanel:OnOpen",
        fixture_path=str(fixture_path),
        contract_path=str(contract_path),
        mode="smoke",
    )
    assert suite.all_passed
    assert [call["api"] for call in suite.calls] == [
        "CS.Game.BagService.GetItemCount",
        "CS.Game.UIHelper.SetText",
        "CS.Game.UIHelper.SetText",
    ]
    assert suite.calls[0]["return_source"] == "fixture"


def test_run_target_fails_csharp_api_typo(poc_project):
    project_root, lua_root, contract_path, fixture_path = poc_project
    path = lua_root / "RewardPanel.lua"
    path.write_text(
        path.read_text(encoding="utf-8").replace("CS.Game.BagService", "CS.Game.BagServcie"),
        encoding="utf-8",
    )
    suite = run_target(
        project_root=str(project_root),
        target="RewardPanel:OnOpen",
        fixture_path=str(fixture_path),
        contract_path=str(contract_path),
        mode="smoke",
    )
    assert not suite.all_passed
    assert any(item.code == "CSharpApiNotFound" for item in suite.diagnostics)


def test_run_target_fails_argument_order(poc_project):
    project_root, lua_root, contract_path, fixture_path = poc_project
    path = lua_root / "RewardPanel.lua"
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "CS.Game.UIHelper.SetText(self.txtCount, count)",
            "CS.Game.UIHelper.SetText(count, self.txtCount)",
        ),
        encoding="utf-8",
    )
    suite = run_target(
        project_root=str(project_root),
        target="RewardPanel:OnOpen",
        fixture_path=str(fixture_path),
        contract_path=str(contract_path),
        mode="smoke",
    )
    assert not suite.all_passed
    assert any(item.code == "ArgumentMismatch" for item in suite.diagnostics)


def test_run_target_fails_return_type(poc_project):
    project_root, _lua_root, contract_path, fixture_path = poc_project
    data = json.loads(fixture_path.read_text(encoding="utf-8"))
    data["mocks"]["CS.Game.BagService.GetItemCount"][0]["return"] = "wrong_count"
    fixture_path.write_text(json.dumps(data), encoding="utf-8")
    suite = run_target(
        project_root=str(project_root),
        target="RewardPanel:OnOpen",
        fixture_path=str(fixture_path),
        contract_path=str(contract_path),
        mode="smoke",
    )
    assert not suite.all_passed
    assert any(item.code == "ReturnTypeMismatch" for item in suite.diagnostics)


def test_parse_xlua_wrapper_contract(tmp_path):
    gen_dir = tmp_path / "Assets" / "XLua" / "Gen"
    gen_dir.mkdir(parents=True)
    (gen_dir / "Game_ServiceWrap.cs").write_text(
        """
namespace XLua.CSObjectWrap
{
  public class GameServiceWrap
  {
    public static void __Register(System.IntPtr L)
    {
      System.Type type = typeof(Game.Service);
      Utils.RegisterFunc(L, Utils.CLS_IDX, "GetCount", _m_GetCount);
      Utils.RegisterFunc(L, Utils.METHOD_IDX, "SetName", _m_SetName);
      Utils.RegisterFunc(L, Utils.GETTER_IDX, "Instance", _g_get_Instance);
    }
    static int _m_GetCount(System.IntPtr L)
    {
      int _id = LuaAPI.xlua_tointeger(L, 1);
      LuaAPI.xlua_pushinteger(L, 7);
      return 1;
    }
    static int _m_SetName(System.IntPtr L)
    {
      Game.Service gen_to_be_invoked = (Game.Service)translator.FastGetCSObj(L, 1);
      string _name = LuaAPI.lua_tostring(L, 2);
      gen_to_be_invoked.SetName(_name);
      return 0;
    }
  }
}
""",
        encoding="utf-8",
    )
    contract = generate_contract_from_project(tmp_path)
    assert contract.get_member("CS.Game.Service.GetCount").args[0].type == "int"
    assert contract.get_member("CS.Game.Service.GetCount").returns == "int"
    assert contract.get_member("CS.Game.Service.SetName").args[0].type == "string"
