---
name: test-unity
description: 通过 MCP for Unity 对 Unity 项目进行流程自动化测试；适合登录、场景、UI、按钮、文本、截图和完整玩家路径验证。
---

# test-unity

## 职责

`test-unity` 用于通过 MCP for Unity 驱动 Unity Editor 或运行时，执行完整流程测试。它适合验证玩家可感知路径，不适合替代纯逻辑单元测试。

在使用前，先确认当前任务权限允许测试操作，并确认 Unity Editor、MCP 连接、项目路径和测试数据可用。

## 临时 sub-agent 执行规则

为了避免 Unity 流程测试日志、截图判断和环境检查污染主 session，上层 harness 默认应把本 skill 的完整流程交给 sub-agent、子会话或编辑器等价的隔离 worker 执行。

- 用户对本 harness 的强制偏好是：`test-unity` 作为一个整体由 sub-agent 执行。
- sub-agent 可自由执行环境检查、YAML 解析、MCP smoke check、流程运行、截图/日志采集和失败分析，不要被过窄固定字段限制。
- sub-agent 应把可消费结果落盘为流程测试报告、结构化结果或日志 artifact；主 session 只读取通过状态、失败摘要、关键截图/日志路径、unsupported 项和建议后续动作。
- 如果当前平台要求“本轮对话显式授权”但用户尚未明确授权，主 session 必须先询问用户是否允许本轮 `test-unity` 使用 sub-agent；得到明确同意后再派发。
- 如果平台没有 sub-agent 能力，可以降级为当前 session 执行，但必须明确说明降级，并尽量只保留落盘 artifact 和简短摘要。

## 适用范围

适合：

- 登录流程。
- 角色选择。
- 场景进入和切换。
- UI 打开、等待、点击和文本读取。
- 自定义 `UIButton` 的反射点击。
- 截图、日志和结构化结果采集。
- 从启动到功能结果验证的完整流程。

不适合：

- 纯函数或小型 Lua 逻辑测试。
- 不需要 Unity 的参数校验。
- 只需验证数据转换的小单元。

这些应优先交给 `test-lua` 或普通单元测试。

## Unity UI 知识

项目 UI 通常位于 `UIRoot/UICanvas` 下，常见节点：

| 路径 | 说明 |
| --- | --- |
| `UIRoot/UICanvas/MainWindow` | 主窗口层，常用于横屏主界面 |
| `UIRoot/UICanvas/TopWindow` | 顶层窗口，例如登录、角色选择 |
| `UIRoot/UICanvas/MsgWindow` | 消息和弹窗层 |
| `HudRoot` | HUD 层，例如血条、小地图 |
| `InterfaceObjectParent` | 场景交互物件层 |

查找 UI 时优先使用 UnityMCP 的 `find_gameobjects`：

```text
by_path: UISelectRoleView/BtnEnterGame
by_name: UILoginView
```

## 自定义 UIButton

项目按钮可能不是 `UnityEngine.UI.Button`，而是自定义 `UIButton`。这类按钮不能直接调用 `onClick.Invoke()`，需要通过反射取属性再触发：

```csharp
var go = GameObject.Find("UISelectRoleView/BtnEnterGame");
var btn = go.GetComponent("UIButton");
var prop = btn.GetType().GetProperty("onClick");
var onClick = prop.GetValue(btn);
onClick.GetType().GetMethod("Invoke").Invoke(onClick, null);
```

## 横屏与竖屏命名

YAML 或测试描述中可使用竖屏名，框架可按项目映射转成横屏名。典型规则：

- `UIFieldView` 可映射为 `UIFieldViewHorizontal`。
- `UILoginView` 可映射为 `UILoginViewHorizontal`。
- 不在映射表中的界面名保持不变。

查询路径时只转换最后一段界面名，前缀路径保持不变。

## 典型登录流程

```text
UILoginView
  -> 点击 BtnLogin
UISelectRoleView
  -> 点击 BtnEnterGame
UIFieldViewHorizontal
  -> 位于 MainWindow 下的横屏主界面
```

## 架构

```text
YAML 流程文件
  -> FlowEngine      加载流程并按顺序执行步骤
  -> UnityClient     封装 play、click、wait 等游戏操作
  -> MCPClient       带超时的 MCP 基础接口
  -> UnityMCP Server 连接 Unity Editor
```

## MCPClient

所有 MCP 操作都应经过带超时的基础层。超时应中断并抛出明确错误，不能挂起。

```python
async with MCPClient.connect("dotnet", ["MCPForUnity.Server.dll"]) as client:
    result = await client.call("manage_editor", {"action": "play"}, timeout=10.0)
```

需要区分：

- 连接超时。
- 单次工具调用超时。
- 工具返回失败。

## UnityClient

常用操作：

| 方法 | 说明 |
| --- | --- |
| `play(timeout)` | 进入 Play 模式 |
| `stop(timeout)` | 退出 Play 模式 |
| `wait_for_play_mode(timeout)` | 等待 Play 模式就绪 |
| `wait_for_ui(query, timeout)` | 等待 UI 元素出现 |
| `wait_for_scene(scene, timeout)` | 等待场景切换完成 |
| `click_ui(target, timeout)` | 点击按钮或自定义按钮 |
| `set_input(target, value, timeout)` | 设置输入框文本 |
| `get_text(target, timeout)` | 读取 Text / TMP_Text |
| `execute_code(code, timeout)` | 在 Editor 中执行 C# 片段 |

## FlowEngine

FlowEngine 从 YAML 加载流程，按顺序执行步骤，并记录每一步结果。

支持动作：

| action | 参数 | 说明 |
| --- | --- | --- |
| `play` | 无 | 启动游戏 |
| `stop` | 无 | 停止游戏 |
| `wait_for_play_mode` | 无 | 等待 Play 模式 |
| `wait_for_ui` | `query` | 等待 UI 元素 |
| `wait_for_scene` | `scene` | 等待场景 |
| `click_ui` | `target` | 点击按钮 |
| `set_input` | `target`, `value` | 设置输入框 |
| `execute_code` | `code` | 执行 C# |
| `sleep` | `seconds` | 等待指定秒数 |

## YAML 流程格式

流程文件放在 `skills/test-unity/flows/<name>.yaml`。

```yaml
name: login
description: 完整登录流程
timeout: 180
steps:
  - id: start_game
    action: play
    description: 启动游戏
    timeout: 10

  - id: wait_login_screen
    action: wait_for_ui
    description: 等待登录界面
    params:
      query: LoginPanel
    timeout: 30

  - id: click_login
    action: click_ui
    params:
      target: LoginButton
    timeout: 10
    on_fail: abort
```

`on_fail` 可取 `abort` 或 `continue`，默认 `abort`。

## CLI

```bash
python -m test_unity.cli list
python -m test_unity.cli show login
python -m test_unity.cli run login
python -m test_unity.cli run login --connect-timeout 20 --json
```

## 新增流程

1. 在 `flows/` 新建 `<name>.yaml`。
2. 使用 `python -m test_unity.cli show <name>` 验证解析。
3. 连接 Unity Editor 后执行 `python -m test_unity.cli run <name>`。

无需修改代码时，agent 可以直接写 YAML 并运行。

## 数据模型

```python
@dataclass
class StepResult:
    step_id: str
    name: str
    action: str
    status: StepStatus
    duration: float
    message: str
    error: str

@dataclass
class FlowResult:
    flow_id: str
    flow_name: str
    status: FlowStatus
    total: int
    passed: int
    failed: int
    duration: float
    steps: List[StepResult]
    error: str
```

## 依赖与测试

```bash
pip install mcp pyyaml
pytest skills/test-unity/tests -q
```

## 扩展动作

在 `flow_engine.py` 的 `ACTION_MAP` 中增加映射，并在 `FlowRunner` 中实现 `_action_<name>` 方法。

```python
ACTION_MAP = {
    "my_action": "_action_my_action",
}

async def _action_my_action(self, params: dict, timeout: float):
    target = params.get("target")
    await self._uc.some_unity_operation(target, timeout=timeout)
```
