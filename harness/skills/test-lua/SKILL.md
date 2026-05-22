---
name: test-lua
description: Headless Lua dynamic testing for Unity XLua projects. Use when Codex needs to validate Lua code without starting Unity, especially to check require paths, Lua syntax/runtime errors, C# CS.* API existence, C# method names, mock argument counts/types, fixture return types, and agent-generated Lua changes in projects like C:\NuoYaIdle\Client.
---

# test-lua

Use this skill to run a lightweight Lua quality gate before asking a user to open Unity. The runner uses Python `lupa` to execute Lua in a fresh VM, installs a guarded `require`, and replaces XLua `CS.*` access with a dynamic mock that validates calls against generated C# metadata. C# code is never executed.

## Scope

Good targets:

- Lua syntax and runtime smoke checks.
- Real `require` path validation under Unity XLua-style Lua roots.
- Small Lua functions or UI lifecycle methods with fixtures.
- C# API path, method name, argument count, argument type, and mock return type checks.
- Changed Lua files that can be exercised through explicit targets.
- Multiple changed Lua files as expansion seeds, with upstream/downstream dependency graph output.
- Path replay from an outer entry function, with target-hit verification.

Not covered:

- Real Unity lifecycle, prefab instantiation, rendering, animation, physics, Addressables, AssetBundle, scene, network, platform SDK, or full business-flow correctness.
- Lua modules whose top-level code intentionally boots the whole game unless a fixture and boundary strategy are provided.
- Perfect branch-sensitive call-chain extraction. The current path planner uses module `require` relations and recognizable Lua function entries first; branch fixtures are still required to drive runtime flow through conditional code.

## Project Assumptions

For `C:\NuoYaIdle\Client`, default discovery matches the project loader:

- Lua roots: `Assets/Game/LuaScripts` first, then package `Framework/LuaScripts` folders such as `Library/PackageCache/com.syyx.*@*/Framework/LuaScripts`.
- Module resolution: replace `.` in `require("A.B")` with `/`, then append `.lua`.
- Bundled LuaSocket aliases are handled, for example `require("socket.url")` can resolve to `LuaSocket/url.lua`.
- C# metadata source: `Assets/XLua/Gen/*Wrap.cs`.
- Generated contract cache: `.lua-test-cache/api_contract.generated.json`.
- Explicit mock module boundaries are limited to XLua-preloaded C# singletons such as `AssetManager`/`Network`, plus native/dev modules such as `rapidjson` and `emmy_core` that are not present as Lua source.

Add extra Lua roots with `--lua-root` when testing package or temporary Lua files.

## Workflow

1. Check runtime and project index:

```powershell
python -m src.cli check --project C:\NuoYaIdle\Client
python -m src.cli scan-project --project C:\NuoYaIdle\Client
```

For the most convenient validation flow, use `verify`. It runs runtime/project check, the built-in POC, optional changed-file spread graph, optional path planning, and optional path replay in one command:

```powershell
python -m src.cli verify --project C:\NuoYaIdle\Client `
  --target GUI.MainInterface.MainCity.Shop.UIShopJuBaoLouView:OnClick_BtnGoto `
  --file C:\NuoYaIdle\Client\Assets\Game\LuaScripts\GUI\MainInterface\MainCity\Shop\UIShopJuBaoLouView.lua `
  --fixture output\test-lua-demo\uishop-jubaolou-fixture.json `
  --out-dir output\test-lua-verify\jubaolou
```

Open `summary.json` first. Then inspect `03-scan-files.json` for the graph, `04-plan-path.json` for the selected entry, and `05-run-path.json` for `target_hits[]`, `runtime_load_order[]`, and mocked `calls[]`.

2. Generate or refresh C# metadata after C# or XLua wrapper changes:

```powershell
python -m src.cli build-contract --project C:\NuoYaIdle\Client
```

3. Static scan a target before execution:

```powershell
python -m src.cli analyze --project C:\NuoYaIdle\Client --target GUI.Marry.UIMarryGuessDetailView:OnOpen --mode smoke
```

4. For agent review after code changes, start from one or more changed files and generate a spread graph:

```powershell
python -m src.cli scan-files --project C:\NuoYaIdle\Client `
  --file C:\NuoYaIdle\Client\Assets\Game\LuaScripts\GUI\MainInterface\MainCity\Shop\UIShopJuBaoLouView.lua `
  --file C:\NuoYaIdle\Client\Assets\Game\LuaScripts\Core\UINyManager.lua `
  --report output\scan-files-report.json
```

This report includes `nodes[]`, `edges[]`, and `mermaid`. Use the Mermaid graph to verify which Lua modules were considered related to the changed files.

5. Plan and replay a path from an outer entry to a target function:

```powershell
python -m src.cli plan-path --project C:\NuoYaIdle\Client `
  --target GUI.MainInterface.MainCity.Shop.UIShopJuBaoLouView:OnClick_BtnGoto `
  --file C:\NuoYaIdle\Client\Assets\Game\LuaScripts\GUI\MainInterface\MainCity\Shop\UIShopJuBaoLouView.lua `
  --report output\plan-path-report.json

python -m src.cli run-path --project C:\NuoYaIdle\Client `
  --entry GUI.MainInterface.MainCity.Shop.UIShopJuBaoLouView:OnClick_BtnGoto `
  --target GUI.MainInterface.MainCity.Shop.UIShopJuBaoLouView:OnClick_BtnGoto `
  --fixture output\test-lua-demo\uishop-jubaolou-fixture.json `
  --report output\run-path-report.json
```

`run-path` executes the entry first and installs a lightweight hook on the target function. A passing result means the target was reached naturally during that execution. It does not `require(targetModule)` first unless the entry itself requires or is the target module.

6. Run a target directly with fixture data:

```powershell
python -m src.cli run --project C:\NuoYaIdle\Client --target GUI.Marry.UIMarryGuessDetailView:OnOpen --fixture path\to\fixture.json --mode smoke --report output\lua-test-report.json
```

The VM automatically preloads `FrameworkGlobal` when it exists. Add more boot modules with `--preload` when a target relies on globals normally created by `Main.lua`:

```powershell
python -m src.cli run --project C:\NuoYaIdle\Client --target Const.Const --preload Logic.MsgDisplay.ClientMsgPrompt --mode smoke
```

7. Run the built-in positive and negative POC when changing this skill:

```powershell
python -m src.cli run-poc
pytest skills/test-lua/tests -q
```

## Modes

- `learning`: tolerate unknown C# APIs as warnings and produce default typed placeholders. Use only while onboarding a new module.
- `smoke`: fail missing `require` and fail any unknown C# API that is actually called. Static unknown `CS.*` references are warnings because they may be class/property references.
- `strict`: fail missing `require`, static unknown C# references, called unknown APIs, argument mismatches, and return type mismatches.

## Fixture Shape

Use JSON fixtures to provide `self`, function args, and mock returns:

```json
{
  "target": "RewardPanel:OnOpen",
  "input": {
    "params": {
      "itemId": 1001
    }
  },
  "self": {
    "txtName": {
      "__mock_type": "UnityEngine.UI.Text",
      "__name": "txtName"
    }
  },
  "mocks": {
    "CS.Game.BagService.GetItemCount": [
      {
        "when": [1001],
        "return": 5
      }
    ]
  },
  "globals": {
    "LoginModule": {
      "__mock_methods": {
        "GetUserId": { "return": "test-user" }
      }
    },
    "GetGSTime": { "__mock_return": 1710000000 }
  }
}
```

Use `input.args` for positional arguments, or `input.params` for a single table argument. Use `__mock_type` for Unity/C# objects so the argument checker can verify object parameters without creating real Unity instances.
Use `globals` for Lua globals normally created by `Main.lua`; these mock objects record `lua_mock_call` entries in `calls[]` but do not hide missing `require` errors.

## Dynamic C# Mock Rules

- Never call real C# or Unity.
- Only allow a `CS.*` call when it exists in generated/override metadata, except in `learning` mode.
- Drop the implicit `self` argument from Lua colon calls before validating argument contracts.
- Validate argument count first, then type.
- Return fixture values first; otherwise return a default by declared return type.
- Validate fixture return values against the declared C# return type.
- Record every C# call in the JSON report with arguments, return value, and return source.

## Contract Overrides

Use overrides for APIs missing from generated wrappers or for APIs whose generated wrapper does not infer enough type detail:

```json
{
  "apis": {
    "CS.Game.UIHelper.SetText": {
      "owner": "CS.Game.UIHelper",
      "name": "SetText",
      "call_kind": "static",
      "args": [
        { "name": "target", "type": "UnityEngine.UI.Text" },
        { "name": "value", "type": "string|number" }
      ],
      "return": "void"
    }
  }
}
```

Pass overrides with `--override path\to\api_contract.override.json`.

## Report Expectations

The JSON report must be readable by an agent. Check:

- `diagnostics[].code`: `RequireNotFound`, `CSharpApiNotFound`, `ArgumentMismatch`, `ReturnTypeMismatch`, budget errors, or `LuaRuntimeError`.
- `diagnostics[].expected` and `diagnostics[].actual` for call errors.
- `calls[]` to confirm C# was mocked and not executed.
- `scan.requires` and `scan.csharp_refs` to understand dependency breadth.
- `scan.path_replay.target_hits[]` to confirm the target function was actually reached during `run-path`.
- `scan.path_replay.runtime_load_order[]` to inspect the concrete runtime `require` order.
- `scan.path_replay.plan.graph.mermaid` or `scan-files` `mermaid` to inspect the expansion graph.

Treat a passing `test-lua` result as a fast preflight gate, not as a replacement for Unity PlayMode or manual verification.
