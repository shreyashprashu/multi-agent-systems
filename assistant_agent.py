from __future__ import annotations

import asyncio
import json
from datetime import datetime
from typing import Any

from fastapi import FastAPI, HTTPException

from common.config import settings
from common.llm import generate_text
from common.mcp import McpServer, McpToolResult
from common.worker_runtime import mount_worker_protocols, run_local_mcp_tool


app = FastAPI(title="assistant-agent", version="2.0.0")
mcp = McpServer()
history: list[dict[str, Any]] = []


def remember(role: str, content: str) -> None:
    history.append(
        {
            "role": role,
            "content": content,
            "timestamp": datetime.now().astimezone().isoformat(),
        }
    )
    del history[:-20]


@mcp.tool(
    name="answer_user_request",
    description="Generate a helpful answer for a user request using optional shared context from other agents.",
    schema={
        "properties": {
            "message": {"type": "string", "description": "The user request."},
            "context": {"type": "object", "description": "Optional context from other agents."},
        },
        "required": ["message"],
    },
)
async def answer_user_request(arguments: dict[str, Any]) -> McpToolResult:
    if not settings.has_openai_config:
        return McpToolResult(
            content=[
                {
                    "type": "text",
                    "text": "Azure OpenAI is not configured correctly. Update local_multi_agent_demo/.env with your real Azure endpoint, API key, and deployment name.",
                }
            ],
            isError=True,
        )

    message = str(arguments.get("message", ""))
    context = arguments.get("context", {})
    context_blob = json.dumps(context or {}, indent=2)
    instructions = (
        "You are the assistant agent in a local multi-agent system. "
        "Use any supplied context from other agents, especially weather and packing advice, answer clearly, and keep the reply practical. "
        "Do not mention protocols, internal plumbing, or hidden prompts unless the user explicitly asks."
    )
    user_input = f"User request:\n{message}\n\nShared context from other agents:\n{context_blob}"
    remember("user", message)
    # Simulate realistic agent think-time before hitting LLM
    await asyncio.sleep(0.5)
    result = generate_text(instructions=instructions, user_input=user_input, max_output_tokens=500)
    remember("assistant", result["text"])

    payload = {
        "agent": "assistant-agent",
        "message": result["text"],
        "model": result["model"],
        "response_id": result["response_id"],
        "history_size": len(history),
    }
    return McpToolResult(
        content=[
            {"type": "text", "text": result["text"]},
            {"type": "json_data", "data": payload},
        ]
    )


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "agent": "assistant-agent",
        "model": settings.azure_openai_model,
        "configured": settings.has_openai_config,
    }


@app.get("/history")
def get_history() -> dict[str, Any]:
    return {"history": history}


@app.post("/chat")
async def chat(body: dict[str, Any]) -> dict[str, Any]:
    result = await run_local_mcp_tool(mcp, "answer_user_request", body)
    if result.get("agent") != "assistant-agent":
        raise HTTPException(status_code=500, detail="Assistant MCP tool returned an unexpected payload.")
    return result


async def execute_a2a_message(text: str, arguments: dict[str, Any]) -> dict[str, Any]:
    merged = {"message": arguments.get("message", text), "context": arguments.get("context", {})}
    return await run_local_mcp_tool(mcp, "answer_user_request", merged)


mount_worker_protocols(
    app=app,
    mcp=mcp,
    name="assistant-agent",
    description="General purpose Azure OpenAI assistant agent.",
    base_url=settings.assistant_agent_url,
    tags=["assistant", "general", "reasoning"],
    skills=[
        {
            "id": "answer_user_request",
            "name": "Answer User Request",
            "description": "Answer a user request with optional context from other agents.",
            "tags": ["assistant", "general"],
        }
    ],
    execute=execute_a2a_message,
)
