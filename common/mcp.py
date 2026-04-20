from __future__ import annotations

from typing import Any, Callable

from pydantic import BaseModel


class McpTool(BaseModel):
    name: str
    description: str
    inputSchema: dict[str, Any]


class McpToolResult(BaseModel):
    content: list[dict[str, Any]]
    isError: bool = False


class McpRequest(BaseModel):
    jsonrpc: str = "2.0"
    id: Any
    method: str
    params: dict[str, Any] | None = None


class McpResponse(BaseModel):
    jsonrpc: str = "2.0"
    id: Any
    result: Any | None = None
    error: dict[str, Any] | None = None

    @classmethod
    def ok(cls, id: Any, result: Any) -> "McpResponse":
        return cls(id=id, result=result)

    @classmethod
    def err(cls, id: Any, code: int, message: str) -> "McpResponse":
        return cls(id=id, error={"code": code, "message": message})


class McpServer:
    def __init__(self):
        self._tools: dict[str, McpTool] = {}
        self._handlers: dict[str, Callable] = {}

    def tool(self, name: str, description: str, schema: dict[str, Any]):
        def decorator(fn: Callable):
            self._tools[name] = McpTool(
                name=name,
                description=description,
                inputSchema={
                    "type": "object",
                    "properties": schema.get("properties", {}),
                    "required": schema.get("required", []),
                },
            )
            self._handlers[name] = fn
            return fn

        return decorator

    def list_tools(self) -> list[McpTool]:
        return list(self._tools.values())

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> McpToolResult:
        if name not in self._handlers:
            return McpToolResult(
                content=[{"type": "text", "text": f"Unknown tool: {name}"}],
                isError=True,
            )
        try:
            return await self._handlers[name](arguments)
        except Exception as exc:
            return McpToolResult(
                content=[{"type": "text", "text": f"Tool error: {exc}"}],
                isError=True,
            )

    def mount(self, app):
        from fastapi import Request
        from fastapi.responses import JSONResponse

        @app.post("/mcp")
        async def handle_mcp(request: Request):
            body = await request.json()
            mcp_request = McpRequest(**body)

            if mcp_request.method == "tools/list":
                tools = [tool.model_dump() for tool in self.list_tools()]
                return JSONResponse(McpResponse.ok(mcp_request.id, {"tools": tools}).model_dump())

            if mcp_request.method == "tools/call":
                params = mcp_request.params or {}
                name = str(params.get("name", ""))
                arguments = params.get("arguments", {})
                result = await self.call_tool(name, arguments if isinstance(arguments, dict) else {})
                return JSONResponse(McpResponse.ok(mcp_request.id, result.model_dump()).model_dump())

            return JSONResponse(
                McpResponse.err(mcp_request.id, -32601, f"Unknown method: {mcp_request.method}").model_dump(),
                status_code=400,
            )
