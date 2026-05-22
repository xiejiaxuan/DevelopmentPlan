# test-lua 开发报告

## 目标

`test-lua` 用于在不启动 Unity、不执行真实 C# 的前提下，尽量按项目实际 XLua 环境执行 Lua：

- 真实加载项目 Lua 和 `Library/PackageCache/*/Framework/LuaScripts` 中台 Lua。
- 检查缺失 `require`、Lua 语法错误、运行时错误。
- 对实际发生的 `CS.*` 调用做 mock，并校验 API 是否存在、参数数量、参数类型和 mock 返回类型。
- 支持多个改动文件作为起点，生成扩散图。
- 支持从外层入口执行，并验证目标函数是否在执行过程中被自然命中。

可以把它理解成一个“临时舞台”：Lua 代码真的上台跑，Unity/C# 道具不会真的启动，只放一个可检查的替身。

## 当前实现

核心文件：

- `skills/test-lua/src/project.py`：发现 Lua 根目录、建立模块索引、静态扫描 `require` 和 `CS.*`。
- `skills/test-lua/src/contracts.py`：从 `Assets/XLua/Gen/*Wrap.cs` 生成 C# API contract。
- `skills/test-lua/src/lua_host.py`：基于 `lupa` 的 Lua VM、受控 `require`、动态 `CS.*` mock、fixture 全局注入、路径命中钩子。
- `skills/test-lua/src/path_replay.py`：多文件扩散图、反向入口规划、Mermaid 图生成。
- `skills/test-lua/src/cli.py`：命令行入口。
- `skills/test-lua/tests/test_test_runner.py`：核心行为单元测试。

已支持的项目特性：

- 默认扫描 `Assets/Game/LuaScripts`。
- 默认扫描 `Library/PackageCache/*/Framework/LuaScripts`，当前真实项目能识别 `com.syyx.mailmodule` 和 `com.syyx.tpfxlua`。
- 支持 LuaSocket 目录别名，例如 `require("socket.url")` 解析到 `LuaSocket/url.lua`。
- 自动预加载 `FrameworkGlobal`，并允许用 `--preload` 增加启动前置模块。
- fixture 支持 `globals`，可以 mock `LoginModule`、`HeroBaseData`、`GetGSTime` 等业务全局对象，并记录调用。
- `run-path` 会先执行入口函数，再通过目标函数钩子确认目标是否被走到；不会先 `require(targetModule)` 改变真实加载顺序。

## 命令能力

- `check`：检查 `lupa`、Lua 根目录、模块数量、C# contract 数量。
- `scan-project` / `build-contract`：扫描项目并生成 C# API contract。
- `analyze`：静态扫描单个目标。
- `scan-files`：从多个改动文件扩散，输出 `nodes[]`、`edges[]` 和 `mermaid`。
- `plan-path`：根据目标函数反向寻找候选入口。
- `run`：直接执行单个目标函数。
- `run-path`：执行外层入口，并验证目标函数命中。
- `verify`：一键跑环境检查、内置 POC、扩散图、路径规划和路径回放，输出 `summary.json`。
- `run-poc`：内置正例、缺失 require、错误 C# API 三类验证。

## 执行顺序

`run-path` 的执行顺序是：

1. 生成或读取项目 Lua 索引和 C# contract。
2. 静态扫描入口目标，提前发现明显的 `require` 和 C# 引用问题。
3. 创建临时 Lua VM。
4. 安装受控 `require`、`CS.*` mock、fixture globals、目标函数命中钩子。
5. 按 `--preload` 和默认 `FrameworkGlobal` 预加载必要启动模块。
6. 执行 `--entry`。
7. Lua 代码在执行过程中按自身 `require` 顺序加载依赖。
8. 如果执行流调用到 `--target`，报告中记录 `target_hits[]`。
9. 所有 C#/Unity 调用只进入 mock，记录到 `calls[]`，不会真实执行 Unity 或 C#。

## 已验证结果

在 `C:\NuoYaIdle\Client` 上验证：

- `python -m src.cli check --project C:\NuoYaIdle\Client`
  - `lupa`: 2.7
  - Lua roots: `Assets/Game/LuaScripts`、`com.syyx.mailmodule`、`com.syyx.tpfxlua`
  - module_count: 2451
  - C# API contract: 4174 APIs, 211 types, 212 wrapper files
- `pytest skills/test-lua/tests -q`
  - 14 passed
- `python -m src.cli run-poc`
  - 正例通过。
  - 错误 `require` 能报 `RequireNotFound`。
  - 错误 C# API 能报 `CSharpApiNotFound` 并给出相近 API 建议。
- `scan-files` 已能从多个真实项目文件生成扩散图报告：
  - `E:\Data\Project\ny-harness\output\test-lua-demo\scan-files-jubaolou-report.json`
- `plan-path` 已能为真实目标生成候选入口和 Mermaid 图：
  - `E:\Data\Project\ny-harness\output\test-lua-demo\plan-path-jubaolou-report.json`
- `run-path` 已能执行真实目标：
  - target: `GUI.MainInterface.MainCity.Shop.UIShopJuBaoLouView:OnClick_BtnGoto`
  - report: `E:\Data\Project\ny-harness\output\test-lua-demo\run-path-jubaolou-report.json`
  - result: passed
  - Loaded Lua modules: 33
  - Target hits: 1
  - 已记录 Lua 全局 mock 调用：`CombinationLockMgr`、`LoginModule`、`HeroBaseData`、`GetGSTime`、`RapidJson`
  - 已记录 C# mock 调用：`CS.EncryptManager.DESEncrypt`、`CS.EncryptManager.EncodeURLComponent`、`CS.UnityEngine.Application.OpenURL`

## 当前边界

- 不能替代 Unity PlayMode、Prefab、Transform 层级、真实 UI、动画、场景、AssetBundle、网络和平台 SDK 验证。
- `plan-path` 当前主要基于 `require` 图和常见入口函数名找入口，不是完整 AST 级别的分支路径求解。
- 如果目标只在复杂条件分支中被调用，需要 fixture 把分支条件喂到正确方向。
- C# 静态属性、枚举和类型引用在 `smoke` 模式下以 warning 为主；真正发生的函数调用会按 contract 严格校验。
- 底层边界目前包括显式 mock 模块，例如 `AssetManager`、`Network`、`rapidjson`、`pbc`、`lsqlite3` 等。后续可根据项目实际继续收敛。

## 下一步建议

1. 继续在真实改动任务中收集 `scan-files` 的图，调整“推荐边界”规则，让它更像项目里的真实业务层边界。
2. 给高频系统静态属性补充 override contract，降低 `strict` 模式噪音。
3. 增加批量入口执行能力：一个改动文件集自动跑多个候选入口，输出统一报告。
4. 增强 Lua 内部函数调用扫描，减少只靠 `require` 图导致的候选入口偏宽问题。
