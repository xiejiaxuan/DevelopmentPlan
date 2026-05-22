"""
Flow 引擎 — 从 YAML 文件加载并执行命名测试流程

流程文件格式（YAML）：
    name: login
    description: 完整登录流程
    timeout: 120          # 整体流程超时（秒）
    steps:
      - id: start_game
        action: play
        timeout: 10
      - id: wait_login_screen
        action: wait_for_ui
        params:
          query: LoginPanel
        timeout: 30
      - id: click_login
        action: click_ui
        params:
          target: LoginButton
        timeout: 10
        on_fail: abort    # abort（默认）或 continue
"""

import asyncio
import os
import re
import time
from pathlib import Path
from typing import Optional, List
import yaml

from .models import (
    FlowDef,
    FlowStep,
    FlowResult,
    StepResult,
    FlowStatus,
    StepStatus,
    create_flow_result,
)
from .unity_client import UnityClient
from .mcp_client import MCPTimeoutError, MCPError


FLOWS_DIR = Path(__file__).parent.parent.parent / "flows"

_HORIZONTAL_MAP: Optional[dict] = None

HORIZONTAL_LUA_PATH = Path(os.environ.get("NY_UNITY_CLIENT_ROOT", ".")) / "Assets/Game/LuaScripts/GUI/HorizontalUI.lua"


def load_horizontal_map() -> dict:
    """
    解析 HorizontalUI.lua，构建竖屏名称 → 横屏名称 的映射表。

    文件格式：
        return {
            UIFieldView = "UIFieldViewHorizontal",
            UILoginView = "UILoginViewHorizontal",
            ...
        }
    """
    global _HORIZONTAL_MAP
    if _HORIZONTAL_MAP is not None:
        return _HORIZONTAL_MAP

    _HORIZONTAL_MAP = {}
    if not HORIZONTAL_LUA_PATH.exists():
        return _HORIZONTAL_MAP

    pattern = re.compile(r'\b([A-Za-z_][A-Za-z0-9_]*)\s*=\s*"([A-Za-z_][A-Za-z0-9_]*)"')
    with open(HORIZONTAL_LUA_PATH, encoding="utf-8") as f:
        for line in f:
            m = pattern.search(line)
            if m:
                key, value = m.group(1), m.group(2)
                if key != value:
                    _HORIZONTAL_MAP[key] = value
    return _HORIZONTAL_MAP


def get_horizontal_name(vertical_name: str) -> str:
    """将竖屏界面名转换为横屏名称（查表得到）。"""
    return load_horizontal_map().get(vertical_name, vertical_name)


ACTION_MAP = {
    "play": "_action_play",
    "stop": "_action_stop",
    "wait_for_ui": "_action_wait_for_ui",
    "wait_for_scene": "_action_wait_for_scene",
    "wait_for_play_mode": "_action_wait_for_play_mode",
    "click_ui": "_action_click_ui",
    "set_input": "_action_set_input",
    "execute_code": "_action_execute_code",
    "sleep": "_action_sleep",
}


class FlowNotFoundError(Exception):
    pass


class FlowParseError(Exception):
    pass


def _load_yaml(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def parse_flow(data: dict) -> FlowDef:
    """将 dict 解析为 FlowDef。"""
    if "name" not in data:
        raise FlowParseError("流程定义缺少 'name' 字段")
    if "steps" not in data or not isinstance(data["steps"], list):
        raise FlowParseError("流程定义缺少 'steps' 列表")

    steps = []
    for i, raw in enumerate(data["steps"]):
        if "action" not in raw:
            raise FlowParseError(f"第 {i + 1} 步缺少 'action' 字段")
        steps.append(
            FlowStep(
                id=raw.get("id", f"step_{i + 1}"),
                action=raw["action"],
                params=raw.get("params", {}),
                timeout=float(raw.get("timeout", 30.0)),
                description=raw.get("description", ""),
                on_fail=raw.get("on_fail", "abort"),
            )
        )

    return FlowDef(
        name=data["name"],
        description=data.get("description", ""),
        timeout=float(data.get("timeout", 120.0)),
        steps=steps,
    )


def discover_flows(flows_dir: Optional[Path] = None) -> List[str]:
    """返回可用流程名称列表（按文件名排序）。"""
    d = flows_dir or FLOWS_DIR
    if not d.exists():
        return []
    return sorted(p.stem for p in d.glob("*.yaml"))


def load_flow(name: str, flows_dir: Optional[Path] = None) -> FlowDef:
    """按名称加载流程定义。"""
    d = flows_dir or FLOWS_DIR
    path = d / f"{name}.yaml"
    if not path.exists():
        available = discover_flows(d)
        hint = f"可用流程：{available}" if available else "（无可用流程）"
        raise FlowNotFoundError(f"流程 '{name}' 不存在（{path}）。{hint}")
    try:
        data = _load_yaml(path)
        return parse_flow(data)
    except yaml.YAMLError as e:
        raise FlowParseError(f"YAML 解析失败：{e}") from e


class FlowRunner:
    """
    流程执行器 — 按顺序执行 FlowDef 中的每个步骤。

    对每个步骤：
    1. 根据 action 找到对应处理方法
    2. 用 asyncio.wait_for 包裹，超时即抛出 MCPTimeoutError
    3. 记录 StepResult（状态 / 耗时 / 错误信息）
    4. on_fail == "abort" 时立即终止流程
    """

    def __init__(self, uc: UnityClient):
        self._uc = uc

    async def run(self, flow: FlowDef) -> FlowResult:
        result = create_flow_result(flow.name)
        result.status = FlowStatus.RUNNING
        flow_start = time.monotonic()

        for step in flow.steps:
            step_result = await self._run_step(step)
            result.add_step(step_result)
            if step_result.status in (StepStatus.FAILED, StepStatus.TIMEOUT):
                if step.on_fail == "abort":
                    result.status = FlowStatus.FAILED
                    result.error = f"步骤 '{step.id}' 失败，流程中止"
                    break

        result.duration = time.monotonic() - flow_start

        if result.status == FlowStatus.RUNNING:
            result.status = (
                FlowStatus.PASSED if result.failed == 0 else FlowStatus.FAILED
            )

        return result

    async def _run_step(self, step: FlowStep) -> StepResult:
        sr = StepResult(
            step_id=step.id,
            name=step.description or step.id,
            action=step.action,
        )
        handler_name = ACTION_MAP.get(step.action)
        if not handler_name:
            sr.status = StepStatus.FAILED
            sr.error = f"未知 action: '{step.action}'"
            return sr

        handler = getattr(self, handler_name)
        start = time.monotonic()
        try:
            await asyncio.wait_for(
                handler(step.params, step.timeout),
                timeout=step.timeout,
            )
            sr.status = StepStatus.PASSED
        except asyncio.TimeoutError:
            sr.status = StepStatus.TIMEOUT
            sr.error = f"步骤 '{step.id}' 超时（{step.timeout}s）"
        except MCPTimeoutError as e:
            sr.status = StepStatus.TIMEOUT
            sr.error = str(e)
        except MCPError as e:
            sr.status = StepStatus.FAILED
            sr.error = str(e)
        except Exception as e:
            sr.status = StepStatus.FAILED
            sr.error = f"未预期错误：{type(e).__name__}: {e}"
        finally:
            sr.duration = time.monotonic() - start

        return sr

    async def _action_play(self, params: dict, timeout: float):
        await self._uc.play(timeout=timeout)

    async def _action_stop(self, params: dict, timeout: float):
        await self._uc.stop(timeout=timeout)

    async def _action_wait_for_play_mode(self, params: dict, timeout: float):
        await self._uc.wait_for_play_mode(timeout=timeout)

    async def _action_wait_for_ui(self, params: dict, timeout: float):
        query = params.get("query") or params.get("target")
        if not query:
            raise ValueError("wait_for_ui 缺少 'query' 参数")
        parts = query.rsplit("/", 1)
        view_name = parts[0]
        resolved = get_horizontal_name(view_name)
        if resolved != view_name and len(parts) == 2:
            query = f"{parts[0]}/{resolved}"
        elif resolved != view_name:
            query = resolved
        await self._uc.wait_for_ui(query, timeout=timeout)

    async def _action_wait_for_scene(self, params: dict, timeout: float):
        scene = params.get("scene")
        if not scene:
            raise ValueError("wait_for_scene 缺少 'scene' 参数")
        await self._uc.wait_for_scene(scene, timeout=timeout)

    async def _action_click_ui(self, params: dict, timeout: float):
        target = params.get("target")
        if not target:
            raise ValueError("click_ui 缺少 'target' 参数")
        await self._uc.click_ui(target, timeout=timeout)

    async def _action_set_input(self, params: dict, timeout: float):
        target = params.get("target")
        value = params.get("value", "")
        if not target:
            raise ValueError("set_input 缺少 'target' 参数")
        await self._uc.set_input(target, value, timeout=timeout)

    async def _action_execute_code(self, params: dict, timeout: float):
        code = params.get("code")
        if not code:
            raise ValueError("execute_code 缺少 'code' 参数")
        await self._uc.execute_code(code, timeout=timeout)

    async def _action_sleep(self, params: dict, timeout: float):
        seconds = float(params.get("seconds", 1.0))
        await asyncio.sleep(seconds)


async def run_flow(
    name: str,
    flows_dir: Optional[Path] = None,
    unity_url: Optional[str] = None,
    unity_command: str = "dotnet",
    unity_args: Optional[list] = None,
    connect_timeout: float = 15.0,
) -> FlowResult:
    """
    按名称加载并执行流程，返回 FlowResult。
    自动管理 UnityClient 连接生命周期。

    Args:
        name:            流程名称（flows/<name>.yaml）
        flows_dir:       流程文件目录（默认 flows/）
        unity_url:       HTTP 模式地址，如 "http://127.0.0.1:8080"（优先于 stdio）
        unity_command:   stdio 模式命令（unity_url 为 None 时生效）
        unity_args:      stdio 模式参数
        connect_timeout: 连接超时秒数
    """
    flow = load_flow(name, flows_dir)
    if unity_url:
        ctx = UnityClient.session_http(unity_url, connect_timeout=connect_timeout)
    else:
        ctx = UnityClient.session(
            command=unity_command,
            args=unity_args,
            connect_timeout=connect_timeout,
        )
    async with ctx as uc:
        runner = FlowRunner(uc)
        return await runner.run(flow)
