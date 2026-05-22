"""
Unity MCP 客户端 — 封装 UnityMCP 服务器的常用操作

基于 MCPClient 构建，每个操作均继承超时保护。
所有等待型操作（wait_for_ui / wait_for_scene）支持轮询间隔与最大等待时间。
"""

import asyncio
import json
from typing import Any, Optional
from .mcp_client import MCPClient, MCPError, MCPTimeoutError


UNITY_MCP_COMMAND = "dotnet"
UNITY_MCP_ARGS = ["MCPForUnity.Server.dll"]

POLL_INTERVAL = 1.0


class UnityNotReadyError(MCPError):
    pass


class UnityClient:
    """
    Unity 自动化测试客户端。

    封装层级：
        UnityClient
          └─ MCPClient (带 timeout 的通用 MCP 调用)
               └─ MCP Session (stdio 协议连接 Unity Editor)

    使用方式：
        async with UnityClient.connect() as uc:
            await uc.play()
            await uc.wait_for_ui("LoginPanel", timeout=20)
            await uc.click_ui("LoginButton")
    """

    def __init__(self, client: MCPClient):
        self._c = client

    @classmethod
    async def connect(
        cls,
        command: str = UNITY_MCP_COMMAND,
        args: Optional[list] = None,
        env: Optional[dict] = None,
        connect_timeout: float = 15.0,
    ) -> "UnityClient":
        raise RuntimeError(
            "请使用 `async with UnityClient.session(...) as uc:` 的上下文管理器形式"
        )

    @classmethod
    def session(
        cls,
        command: str = UNITY_MCP_COMMAND,
        args: Optional[list] = None,
        env: Optional[dict] = None,
        connect_timeout: float = 15.0,
    ):
        """stdio 连接（启动本地进程）。"""
        return _UnityClientContext(
            command, args or UNITY_MCP_ARGS, env, connect_timeout
        )

    @classmethod
    def session_http(
        cls,
        url: str = "http://127.0.0.1:8080",
        connect_timeout: float = 15.0,
    ):
        """HTTP/SSE 连接（MCPForUnity HTTP 模式）。
        用法：
            async with UnityClient.session_http("http://127.0.0.1:8080") as uc:
                await uc.play()
        """
        return _UnityClientHttpContext(url, connect_timeout)

    async def _call(self, tool: str, args: dict = None, timeout: float = 30.0) -> Any:
        return await self._c.call(tool, args or {}, timeout=timeout)

    def _parse(self, content: list) -> dict:
        """将 MCP TextContent 列表解析为 dict（如果可能）。"""
        text = " ".join(item.text for item in content if hasattr(item, "text"))
        try:
            return json.loads(text)
        except (json.JSONDecodeError, ValueError):
            return {"raw": text}

    async def play(self, timeout: float = 10.0) -> dict:
        """进入 Play 模式（启动游戏）。"""
        content = await self._call("manage_editor", {"action": "play"}, timeout=timeout)
        return self._parse(content)

    async def stop(self, timeout: float = 10.0) -> dict:
        """退出 Play 模式（停止游戏）。"""
        content = await self._call("manage_editor", {"action": "stop"}, timeout=timeout)
        return self._parse(content)

    async def get_active_scene(self, timeout: float = 10.0) -> str:
        """返回当前活动场景名称。"""
        content = await self._call(
            "manage_scene", {"action": "get_active"}, timeout=timeout
        )
        data = self._parse(content)
        return data.get("name", "")

    async def execute_code(self, code: str, timeout: float = 15.0) -> str:
        """在 Unity Editor 内执行 C# 代码片段，返回结果文本。"""
        content = await self._call(
            "execute_code",
            {"action": "execute", "code": code},
            timeout=timeout,
        )
        return " ".join(item.text for item in content if hasattr(item, "text"))

    async def find_gameobject(self, name: str, timeout: float = 10.0) -> Optional[int]:
        """
        按名称查找 GameObject，返回 instance_id（未找到返回 None）。
        """
        content = await self._call(
            "find_gameobjects",
            {"search_term": name, "search_method": "by_name", "page_size": 1},
            timeout=timeout,
        )
        data = self._parse(content)
        ids = data.get("instance_ids", [])
        return ids[0] if ids else None

    async def ui_element_exists(self, query: str, timeout: float = 10.0) -> bool:
        """
        检查名为 query 的 UI GameObject 是否存在且激活。
        使用 C# 代码查询，兼容 UGUI 和 UI Toolkit。
        """
        code = f"""
var go = GameObject.Find("{query}");
return go != null && go.activeInHierarchy ? "true" : "false";
"""
        try:
            result = await self.execute_code(code, timeout=timeout)
            return result.strip().lower() == "true"
        except MCPError:
            return False

    async def wait_for_ui(
        self,
        query: str,
        timeout: float = 30.0,
        poll_interval: float = POLL_INTERVAL,
    ) -> None:
        """
        等待名为 query 的 UI 元素出现（激活）。
        超过 timeout 秒则抛出 MCPTimeoutError。
        """
        deadline = asyncio.get_event_loop().time() + timeout
        while True:
            if await self.ui_element_exists(query, timeout=min(5.0, timeout)):
                return
            if asyncio.get_event_loop().time() >= deadline:
                raise MCPTimeoutError(f"wait_for_ui:{query}", timeout)
            await asyncio.sleep(poll_interval)

    async def wait_for_scene(
        self,
        scene_name: str,
        timeout: float = 30.0,
        poll_interval: float = POLL_INTERVAL,
    ) -> None:
        """等待 Unity 加载到指定场景名称。"""
        deadline = asyncio.get_event_loop().time() + timeout
        while True:
            current = await self.get_active_scene(timeout=min(5.0, timeout))
            if current == scene_name:
                return
            if asyncio.get_event_loop().time() >= deadline:
                raise MCPTimeoutError(f"wait_for_scene:{scene_name}", timeout)
            await asyncio.sleep(poll_interval)

    async def click_ui(self, target: str, timeout: float = 10.0) -> None:
        """
        模拟点击名为 target 的 UI Button。
        通过 C# 代码调用 Button.onClick.Invoke()。
        """
        code = f"""
using UnityEngine.UI;
var go = GameObject.Find("{target}");
if (go == null) return "NOT_FOUND";
var btn = go.GetComponent<Button>();
if (btn == null) return "NOT_BUTTON";
btn.onClick.Invoke();
return "OK";
"""
        result = await self.execute_code(code, timeout=timeout)
        if "NOT_FOUND" in result:
            raise MCPError(f"UI 元素 '{target}' 未找到")
        if "NOT_BUTTON" in result:
            raise MCPError(f"'{target}' 不是 Button 组件")

    async def set_input(self, target: str, value: str, timeout: float = 10.0) -> None:
        """
        设置名为 target 的 InputField 文本值。
        """
        escaped = value.replace('"', '\\"')
        code = f"""
using UnityEngine.UI;
var go = GameObject.Find("{target}");
if (go == null) return "NOT_FOUND";
var input = go.GetComponent<InputField>();
if (input != null) {{ input.text = "{escaped}"; return "OK"; }}
var tmp = go.GetComponent<TMPro.TMP_InputField>();
if (tmp != null) {{ tmp.text = "{escaped}"; return "OK"; }}
return "NOT_INPUT";
"""
        result = await self.execute_code(code, timeout=timeout)
        if "NOT_FOUND" in result:
            raise MCPError(f"UI 元素 '{target}' 未找到")
        if "NOT_INPUT" in result:
            raise MCPError(f"'{target}' 不是 InputField 组件")

    async def get_text(self, target: str, timeout: float = 10.0) -> str:
        """读取 UI 文本组件（Text / TMP_Text）的文字内容。"""
        code = f"""
using UnityEngine.UI;
var go = GameObject.Find("{target}");
if (go == null) return "NOT_FOUND";
var t = go.GetComponent<Text>();
if (t != null) return t.text;
var tmp = go.GetComponent<TMPro.TMP_Text>();
if (tmp != null) return tmp.text;
return "NOT_TEXT";
"""
        return await self.execute_code(code, timeout=timeout)

    async def wait_for_play_mode(
        self, timeout: float = 15.0, poll_interval: float = 0.5
    ) -> None:
        """等待 Unity 进入 Play 模式。"""
        code = 'return UnityEditor.EditorApplication.isPlaying ? "true" : "false";'
        deadline = asyncio.get_event_loop().time() + timeout
        while True:
            try:
                result = await self.execute_code(code, timeout=5.0)
                if result.strip().lower() == "true":
                    return
            except MCPError:
                pass
            if asyncio.get_event_loop().time() >= deadline:
                raise MCPTimeoutError("wait_for_play_mode", timeout)
            await asyncio.sleep(poll_interval)


class _UnityClientContext:
    """异步上下文管理器，包裹 MCPClient.connect()（stdio）。"""

    def __init__(self, command, args, env, connect_timeout):
        self._command = command
        self._args = args
        self._env = env
        self._connect_timeout = connect_timeout
        self._ctx = None

    async def __aenter__(self) -> UnityClient:
        self._ctx = MCPClient.connect(
            self._command,
            self._args,
            self._env,
            self._connect_timeout,
        )
        client = await self._ctx.__aenter__()
        return UnityClient(client)

    async def __aexit__(self, *exc):
        if self._ctx:
            await self._ctx.__aexit__(*exc)


class _UnityClientHttpContext:
    """异步上下文管理器，包裹 MCPClient.connect_http()（HTTP/SSE）。"""

    def __init__(self, url: str, connect_timeout: float):
        self._url = url
        self._connect_timeout = connect_timeout
        self._ctx = None

    async def __aenter__(self) -> UnityClient:
        self._ctx = MCPClient.connect_http(self._url, self._connect_timeout)
        client = await self._ctx.__aenter__()
        return UnityClient(client)

    async def __aexit__(self, *exc):
        if self._ctx:
            await self._ctx.__aexit__(*exc)
