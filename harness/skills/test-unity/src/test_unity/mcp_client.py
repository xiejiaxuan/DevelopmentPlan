"""
基础 MCP 客户端 — 所有 MCP 操作均包裹超时机制

任何 MCP 调用（连接或工具调用）超过指定时间后，立即中止并抛出 MCPTimeoutError。

支持两种传输方式：
  - stdio : MCPClient.connect(command, args)
  - http  : MCPClient.connect_http("http://127.0.0.1:8080")
"""

import asyncio
from typing import Any, Optional
from contextlib import asynccontextmanager
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class MCPError(Exception):
    pass


class MCPTimeoutError(MCPError):
    def __init__(self, tool: str, timeout: float):
        super().__init__(f"MCP 调用 '{tool}' 超时（{timeout}s）")
        self.tool = tool
        self.timeout = timeout


class MCPConnectionError(MCPError):
    def __init__(self, reason: str):
        super().__init__(f"MCP 连接失败：{reason}")


DEFAULT_CONNECT_TIMEOUT = 15.0
DEFAULT_CALL_TIMEOUT = 30.0


class MCPClient:
    """
    带超时的 MCP 客户端基类。

    stdio 用法：
        async with MCPClient.connect("dotnet", ["Server.dll"]) as client:
            result = await client.call("tool_name", {...})

    HTTP/SSE 用法：
        async with MCPClient.connect_http("http://127.0.0.1:8080") as client:
            result = await client.call("tool_name", {...})
    """

    def __init__(
        self, session: ClientSession, connect_timeout: float = DEFAULT_CONNECT_TIMEOUT
    ):
        self._session = session
        self._connect_timeout = connect_timeout

    @classmethod
    @asynccontextmanager
    async def connect(
        cls,
        command: str,
        args: Optional[list] = None,
        env: Optional[dict] = None,
        connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
    ):
        """连接到 stdio MCP 服务器，带超时。"""
        server_params = StdioServerParameters(
            command=command,
            args=args or [],
            env=env,
        )
        try:
            async with asyncio.timeout(connect_timeout):
                async with stdio_client(server_params) as (read, write):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        yield cls(session, connect_timeout)
        except asyncio.TimeoutError:
            raise MCPConnectionError(f"stdio 连接超时（{connect_timeout}s）")
        except Exception as e:
            raise MCPConnectionError(str(e))

    @classmethod
    @asynccontextmanager
    async def connect_http(
        cls,
        url: str,
        connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
    ):
        """
        连接到 HTTP/SSE MCP 服务器（如 MCPForUnity HTTP 模式），带超时。

        Args:
            url: 服务器地址，如 "http://127.0.0.1:8080"
            connect_timeout: 连接超时秒数
        """
        try:
            from mcp.client.sse import sse_client
        except ImportError:
            raise MCPConnectionError(
                "HTTP 连接需要 mcp[sse] 依赖，请执行：pip install 'mcp[sse]'"
            )

        sse_url = url.rstrip("/") + "/sse"
        try:
            async with asyncio.timeout(connect_timeout):
                async with sse_client(sse_url) as (read, write):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        yield cls(session, connect_timeout)
        except asyncio.TimeoutError:
            raise MCPConnectionError(f"HTTP 连接 {url} 超时（{connect_timeout}s）")
        except MCPConnectionError:
            raise
        except Exception as e:
            raise MCPConnectionError(f"HTTP 连接 {url} 失败：{e}") from e

    async def call(
        self,
        tool_name: str,
        arguments: Optional[dict] = None,
        timeout: float = DEFAULT_CALL_TIMEOUT,
    ) -> Any:
        """
        调用 MCP 工具，超时后抛出 MCPTimeoutError。

        Args:
            tool_name: 工具名称
            arguments: 工具参数
            timeout:   超时秒数，默认 30s

        Returns:
            工具返回内容（list[TextContent | ...] 或解析后的 dict）

        Raises:
            MCPTimeoutError: 超时
            MCPError: 调用失败
        """
        try:
            async with asyncio.timeout(timeout):
                result = await self._session.call_tool(tool_name, arguments or {})
        except asyncio.TimeoutError:
            raise MCPTimeoutError(tool_name, timeout)
        except Exception as e:
            raise MCPError(f"MCP 调用 '{tool_name}' 失败：{e}") from e

        if result.isError:
            content_text = _extract_text(result.content)
            raise MCPError(f"MCP 工具 '{tool_name}' 返回错误：{content_text}")

        return result.content

    async def list_tools(self, timeout: float = DEFAULT_CALL_TIMEOUT) -> list:
        """列出服务器所有可用工具。"""
        try:
            async with asyncio.timeout(timeout):
                resp = await self._session.list_tools()
                return resp.tools
        except asyncio.TimeoutError:
            raise MCPTimeoutError("list_tools", timeout)


def _extract_text(content: list) -> str:
    """从 MCP content 列表中提取文本。"""
    parts = []
    for item in content:
        if hasattr(item, "text"):
            parts.append(item.text)
        else:
            parts.append(str(item))
    return " ".join(parts)
