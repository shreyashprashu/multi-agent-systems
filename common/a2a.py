from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any

import httpx
from pydantic import BaseModel, Field


class TaskState(str, Enum):
    SUBMITTED = "submitted"
    WORKING = "working"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELED = "canceled"


class A2AMessage(BaseModel):
    role: str
    messageId: str = Field(default_factory=lambda: str(uuid.uuid4()))
    parts: list[dict[str, Any]] = Field(default_factory=list)


class TaskStatus(BaseModel):
    state: TaskState
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    lastError: str | None = None


class Artifact(BaseModel):
    artifactId: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    parts: list[dict[str, Any]]


class Task(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    contextId: str = Field(default_factory=lambda: str(uuid.uuid4()))
    status: TaskStatus
    messages: list[A2AMessage] = Field(default_factory=list)
    artifacts: list[Artifact] = Field(default_factory=list)


class AgentCapabilities(BaseModel):
    streaming: bool = False
    pushNotifications: bool = False


class AgentCard(BaseModel):
    name: str
    description: str
    url: str
    version: str = "1.0.0"
    capabilities: AgentCapabilities = Field(default_factory=AgentCapabilities)
    defaultInputModes: list[str] = ["text"]
    defaultOutputModes: list[str] = ["text", "data"]
    skills: list[dict[str, Any]] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


class JsonRpcRequest(BaseModel):
    jsonrpc: str = "2.0"
    id: Any
    method: str
    params: dict[str, Any] | None = None


class JsonRpcResponse(BaseModel):
    jsonrpc: str = "2.0"
    id: Any
    result: Any | None = None
    error: dict[str, Any] | None = None

    @classmethod
    def ok(cls, id: Any, result: Any) -> "JsonRpcResponse":
        return cls(id=id, result=result)

    @classmethod
    def err(cls, id: Any, code: int, message: str) -> "JsonRpcResponse":
        return cls(id=id, error={"code": code, "message": message})


class A2AClient:
    def __init__(self, base_url: str, timeout: float = 30.0):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    async def fetch_agent_card(self) -> AgentCard:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(f"{self.base_url}/.well-known/agent-card.json")
            response.raise_for_status()
            return AgentCard(**response.json())

    async def send_message(
        self,
        text: str,
        parameters: dict[str, Any] | None = None,
        context_id: str | None = None,
    ) -> Task:
        parts: list[dict[str, Any]] = [{"kind": "text", "text": text}]
        if parameters:
            parts.append({"kind": "data", "data": parameters})

        request = JsonRpcRequest(
            id=str(uuid.uuid4()),
            method="message/send",
            params={
                "message": {
                    "role": "user",
                    "messageId": str(uuid.uuid4()),
                    "parts": parts,
                },
                "contextId": context_id,
            },
        )

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.post(
                f"{self.base_url}/a2a",
                json=request.model_dump(),
                headers={"Content-Type": "application/json"},
            )
            response.raise_for_status()
            rpc_response = JsonRpcResponse(**response.json())
            if rpc_response.error:
                raise RuntimeError(f"A2A error from {self.base_url}: {rpc_response.error}")
            return Task(**rpc_response.result)

    async def get_task(self, task_id: str) -> Task:
        request = JsonRpcRequest(
            id=str(uuid.uuid4()),
            method="tasks/get",
            params={"taskId": task_id},
        )
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.post(
                f"{self.base_url}/a2a",
                json=request.model_dump(),
                headers={"Content-Type": "application/json"},
            )
            response.raise_for_status()
            rpc_response = JsonRpcResponse(**response.json())
            if rpc_response.error:
                raise RuntimeError(f"A2A error from {self.base_url}: {rpc_response.error}")
            return Task(**rpc_response.result)

    async def wait_for_task(
        self,
        task_id: str,
        *,
        poll_interval_seconds: float = 0.4,
        max_polls: int = 120,
    ) -> tuple[Task, list[Task]]:
        polls: list[Task] = []
        for _ in range(max_polls):
            task = await self.get_task(task_id)
            polls.append(task)
            if task.status.state in {TaskState.COMPLETED, TaskState.FAILED, TaskState.CANCELED}:
                return task, polls
            await asyncio.sleep(poll_interval_seconds)
        raise TimeoutError(f"Timed out waiting for task {task_id} from {self.base_url}")


def extract_text_from_message(message: A2AMessage) -> str:
    for part in message.parts:
        if part.get("kind") == "text":
            return str(part.get("text", ""))
    return ""


def extract_parameters_from_message(message: A2AMessage) -> dict[str, Any]:
    for part in message.parts:
        if part.get("kind") == "data":
            data = part.get("data", {})
            return data if isinstance(data, dict) else {}
    return {}
