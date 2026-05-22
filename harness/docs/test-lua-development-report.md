# test-lua 开发报告

## 结论

`LuaTest开发方案 1.0` 的方向可行，但需要针对 `C:\NuoYaIdle\Client` 做两处关键调整：

1. 不在命令行里创建 Unity XLua `LuaEnv`，改用 Python `lupa` 创建独立 Lua VM。原因是“不启动 Unity”的前提下，直接复用项目 XLua/Unity 运行时不可稳定交付；`lupa` 可以满足前置检查、隔离执行和快速反馈。
2. `require` 不能只按磁盘文件判断。该项目会通过 XLua/C# 预注入 `UIWindow`、`UIBase`、`AssetManager`、`ServiceModule` 等模块名，这些应作为显式 mock boundary，否则会误报合法依赖。

本次已实现一套可交付的 `skills/test-lua`：支持项目扫描、C# contract 生成、静态依赖扫描、运行时 require guard、动态 C# mock、参数校验、fixture 返回值、返回类型校验、JSON 报告和 POC/pytest 验证。

## 项目扫描结果

扫描目标：`C:\NuoYaIdle\Client`

- Lua 根：`C:\NuoYaIdle\Client\Assets\Game\LuaScripts`
- 唯一 Lua 模块数：2385
- 重复 Lua 模块数：0
- XLua wrapper 元数据来源：`C:\NuoYaIdle\Client\Assets\XLua\Gen`
- 生成 wrapper 文件数：212
- 生成 C# API/属性 contract 数：4174
- 生成 C# 类型数：211
- contract 缓存：`C:\NuoYaIdle\Client\.lua-test-cache\api_contract.generated.json`

扫描发现的非磁盘 require 模块共 32 类，其中高频项包括 `AssetManager`、`UPControlItem`、`UIBase`、`ServiceModule`、`Proto.ProtocolManager`、`LuaClass`、`UIManager`。这些已进入默认 mock boundary 或 Lua 标准库豁免。

## C# Mock 设计

动态 C# mock 通过 Lua 全局 `CS` 代理实现：

- `CS.A.B.C` 只创建代理路径，不执行 C#。
- `CS.A.B.C(...)` 触发 Python 回调进行 contract 校验。
- Lua 冒号调用会自动丢弃隐式 `self` 后再校验参数。
- exact path 优先；`CS.Type.Instance.Method` 会映射到 `CS.Type.Method`。
- 类型构造调用返回 typed placeholder，不执行真实构造。
- fixture 返回值优先于默认返回值。
- 默认返回值按 contract 返回类型生成：`bool=false`、数字 `0`、字符串 `""`、对象 typed mock。
- fixture 返回值也会检查返回类型，防止 mock 把错误业务分支掩盖掉。
- 所有 C# 调用写入 `calls[]`，可确认没有真实 C# 执行。

错误会以 agent 可读诊断输出：

- `RequireNotFound`
- `RequireBudgetExceeded`
- `CSharpApiNotFound`
- `ArgumentMismatch`
- `ReturnTypeMismatch`
- `LuaRuntimeError`

## 命令

在 `E:\Data\Project\ny-harness\skills\test-lua` 下执行：

```powershell
python -m src.cli check --project C:\NuoYaIdle\Client
python -m src.cli build-contract --project C:\NuoYaIdle\Client
python -m src.cli analyze --project C:\NuoYaIdle\Client --target GUI.Marry.UIMarryGuessDetailView:OnOpen --mode smoke
python -m src.cli run --project C:\NuoYaIdle\Client --target <Module:Method> --fixture <fixture.json> --mode smoke --report <report.json>
python -m src.cli run-poc
pytest skills/test-lua/tests -q
```

## 验证结果

已执行：

- `python -m src.cli check --project C:\NuoYaIdle\Client`
  - `lupa` 已安装，版本 2.7
  - Lua 模块 2385
  - contract API 4174
- `python -m src.cli build-contract --project C:\NuoYaIdle\Client`
  - 成功生成 `C:\NuoYaIdle\Client\.lua-test-cache\api_contract.generated.json`
- `python -m src.cli run-poc`
  - 正向用例通过
  - `require("Common.ItemHleper")` 失败为 `RequireNotFound`
  - `CS.Game.BagServcie.GetItemCount` 失败为 `CSharpApiNotFound`
- `pytest skills/test-lua/tests -q`
  - 8 passed
- `python -m src.cli analyze --project C:\NuoYaIdle\Client --target GUI.Marry.UIMarryGuessDetailView:OnOpen --mode smoke`
  - 无 error
  - 合法非磁盘依赖输出为 `RequireMockedBoundary`

## 与原方案差异

保留：

- 真实 Lua require 路径检查
- BFS 静态依赖扫描
- 动态 C# mock
- C# API 存在性检查
- 参数数量/类型校验
- fixture 返回值
- 返回类型校验
- smoke/strict/learning 模式
- JSON 报告

调整：

- `XLua LuaEnv` 改为 `lupa` VM，保证不启动 Unity 时仍可独立运行。
- `mockBoundary` 从设计项变成项目默认配置，避免误报项目注入模块。
- C# metadata 优先从 `Assets/XLua/Gen/*Wrap.cs` 解析，而不是反射 assembly；这样更贴近 Lua 实际可见 API。
- 增加少量内置 Unity API contract，用于项目中存在但没有 wrapper 的常见 Unity 调用。

## 剩余边界

- 复杂 Unity 对象行为仍然不会模拟，只返回 typed placeholder。
- 如果业务分支依赖 C# 返回值，strict 模式仍建议提供 fixture。
- 由 alias 间接调用的 C# API 只能在运行时校验，静态扫描只能给出候选引用。
- 未出现在 XLua wrapper 或内置 contract 中的 API，在 smoke 下静态阶段是 warning，实际调用时失败；strict 下静态阶段直接失败。
- UI 生命周期规则只预留了 fixture/target 执行能力，尚未实现事件/timer 泄漏专项规则。

## 交付状态

当前版本可以作为 agent 交付前的 Lua 前置质量门使用。它能验证方案最关心的 C# mock 逻辑：mock 不执行真实 C#，同时对错误 API、错误参数和错误返回值保持可失败、可定位、可报告。
