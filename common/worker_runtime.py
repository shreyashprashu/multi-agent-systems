from __future__ import annotations

import asyncio
import uuid
from typing import Any, Awaitable, Callable

from fastapi import Request
from fastapi.responses import JSONResponse

from common.a2a import (
    A2AMessage,
    AgentCapabilities,
    AgentCard,
    Artifact,
    JsonRpcRequest,
    JsonRpcResponse,
    Task,
    TaskState,
    TaskStatus,
    extract_parameters_from_message,
    extract_text_from_message,
)
from common.mcp import McpRequest, McpResponse, McpServer


def mount_worker_protocols(
    *,
    app,
    mcp: McpServer,
    name: str,
    description: str,
    base_url: str,
    tags: list[str],
    skills: list[dict[str, Any]],
    execute: Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]],
):
    tasks: dict[str, Task] = {}

    @app.get("/.well-known/agent-card.json")
    def agent_card():
        card = AgentCard(
            name=name,
            description=description,
            url=base_url,
            capabilities=AgentCapabilities(streaming=False, pushNotifications=False),
            tags=tags,
            skills=skills,
        )
        return card.model_dump()

    @app.get("/tasks/{task_id}")
    def get_task(task_id: str):
        task = tasks.get(task_id)
        if not task:
            return {"error": "Task not found"}
        return task.model_dump()

    @app.post("/a2a")
    async def a2a_endpoint(request: Request):
        body = await request.json()
        rpc = JsonRpcRequest(**body)

        if rpc.method == "tasks/get":
            task_id = (rpc.params or {}).get("taskId")
            task = tasks.get(task_id)
            if not task:
                return JSONResponse(JsonRpcResponse.err(rpc.id, -32602, f"Task {task_id} not found").model_dump())
            return JSONResponse(JsonRpcResponse.ok(rpc.id, task.model_dump()).model_dump())

        if rpc.method != "message/send":
            return JSONResponse(JsonRpcResponse.err(rpc.id, -32601, f"Unknown method: {rpc.method}").model_dump(), status_code=400)

        params = rpc.params or {}
        message = A2AMessage(**params.get("message", {}))
        text = extract_text_from_message(message)
        arguments = extract_parameters_from_message(message)
        task = Task(
            id=str(uuid.uuid4()),
            contextId=params.get("contextId") or str(uuid.uuid4()),
            status=TaskStatus(state=TaskState.SUBMITTED),
            messages=[message],
        )
        tasks[task.id] = task

        async def run_task() -> None:
            task.status = TaskStatus(state=TaskState.WORKING)
            tasks[task.id] = task
            try:
                payload = await execute(text, arguments)
                task.artifacts = [
                    Artifact(
                        name=f"{name} result",
                        parts=[
                            {"kind": "text", "text": payload.get("message", f"{name} completed successfully.")},
                            {"kind": "data", "data": payload},
                        ],
                    )
                ]
                task.status = TaskStatus(state=TaskState.COMPLETED)
                task.messages.append(
                    A2AMessage(
                        role="agent",
                        parts=[
                            {"kind": "text", "text": payload.get("message", "")},
                            {"kind": "data", "data": payload},
                        ],
                    )
                )
            except Exception as exc:
                task.status = TaskStatus(state=TaskState.FAILED, lastError=str(exc))
            tasks[task.id] = task

        asyncio.create_task(run_task())
        return JSONResponse(JsonRpcResponse.ok(rpc.id, task.model_dump()).model_dump())

    mcp.mount(app)


async def run_local_mcp_tool(mcp: McpServer, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    result = await mcp.call_tool(tool_name, arguments)
    if result.isError:
        raise RuntimeError(result.content[0]["text"] if result.content else "Unknown MCP tool error")
    for item in result.content:
        if item.get("type") == "json_data":
            data = item.get("data", {})
            return data if isinstance(data, dict) else {"value": data}
    return {"message": result.content[0]["text"] if result.content else ""}
