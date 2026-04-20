from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import FastAPI, HTTPException
from langgraph.graph import END, StateGraph
from pydantic import BaseModel, Field
from typing_extensions import TypedDict

from common.a2a import A2AClient, TaskState
from common.config import settings
from common.llm import generate_json
from common.tracing import TraceStore


app = FastAPI(title="coordinator-agent", version="3.0.0")
history: list[dict[str, Any]] = []
trace_store = TraceStore()


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1)


class CoordinatorState(TypedDict, total=False):
    user_message: str
    trace_id: str
    route: dict[str, Any]
    weather_payload: dict[str, Any] | None
    packing_payload: dict[str, Any] | None
    assistant_payload: dict[str, Any] | None
    final_answer: str


def remember(role: str, content: str) -> None:
    history.append(
        {
            "role": role,
            "content": content,
            "timestamp": datetime.now().astimezone().isoformat(),
        }
    )
    del history[:-20]


def route_request(message: str) -> dict[str, Any]:
    if not settings.has_openai_config:
        raise HTTPException(status_code=500, detail="Azure OpenAI must be configured for LLM-based routing.")

    instructions = """
You are the coordinator for a local multi-agent system.

Available agents:
- weather-agent: use when the user needs current weather for a city
- packing-agent: use when the user wants clothing, packing, or gear recommendations based on weather
- assistant-agent: use for general reasoning, explanation, advice, summarization, or final synthesis

Return only JSON with:
- agent_sequence: array containing "weather-agent", "packing-agent", and/or "assistant-agent"
- weather_city: city name string or null
- activity: short activity label such as evening walk, commute, sightseeing, run, or travel
- explanation: short routing reason

Rules:
- If the user only asks for factual weather, return ["weather-agent"].
- If the user asks for weather plus clothing, packing, or what to carry, return ["weather-agent", "packing-agent", "assistant-agent"].
- If the user asks for weather plus explanation or general advice but not clothing or packing, return ["weather-agent", "assistant-agent"].
- If the user is asking a normal assistant question, return ["assistant-agent"].
- If weather-agent is included, provide weather_city.
- If packing-agent is included, provide activity.
- Do not answer the user.
- Do not include markdown.
"""
    route = generate_json(instructions=instructions, user_input=message, max_output_tokens=260)
    sequence = route.get("agent_sequence") or []
    if not isinstance(sequence, list):
        sequence = ["assistant-agent"]
    normalized = [agent for agent in sequence if agent in {"weather-agent", "packing-agent", "assistant-agent"}]
    if not normalized:
        normalized = ["assistant-agent"]
    return {
        "agent_sequence": normalized,
        "weather_city": route.get("weather_city"),
        "activity": route.get("activity") or "general outing",
        "explanation": route.get("explanation", "LLM routing"),
    }


def extract_task_payload(task) -> dict[str, Any]:
    if task.status.state != TaskState.COMPLETED:
        raise HTTPException(status_code=502, detail=f"Remote agent task failed: {task.status.lastError}")
    for artifact in task.artifacts:
        for part in artifact.parts:
            if isinstance(part, dict) and part.get("kind") == "data":
                data = part.get("data", {})
                return data if isinstance(data, dict) else {"value": data}
    raise HTTPException(status_code=502, detail="Remote agent returned no structured payload.")


async def call_agent_via_a2a(
    *,
    trace_id: str,
    agent_name: str,
    base_url: str,
    text: str,
    parameters: dict[str, Any],
) -> dict[str, Any]:
    client = A2AClient(base_url, timeout=settings.request_timeout_seconds)
    trace_store.add_event(
        trace_id,
        "a2a_request",
        {
            "target_agent": agent_name,
            "base_url": base_url,
            "text": text,
            "parameters": parameters,
        },
    )
    initial_task = await client.send_message(text, parameters=parameters, context_id=trace_id)
    trace_store.add_event(
        trace_id,
        "a2a_task_submitted",
        {
            "target_agent": agent_name,
            "task_id": initial_task.id,
            "task_state": initial_task.status.state,
        },
    )
    final_task, polls = await client.wait_for_task(
        initial_task.id,
        poll_interval_seconds=settings.task_poll_interval_seconds,
    )
    for poll in polls:
        trace_store.add_event(
            trace_id,
            "a2a_task_poll",
            {
                "target_agent": agent_name,
                "task_id": poll.id,
                "task_state": poll.status.state,
            },
        )
    payload = extract_task_payload(final_task)
    trace_store.add_event(
        trace_id,
        "a2a_response",
        {
            "target_agent": agent_name,
            "task_id": final_task.id,
            "task_state": final_task.status.state,
            "payload": payload,
        },
    )
    return payload


async def route_node(state: CoordinatorState) -> CoordinatorState:
    route = route_request(state["user_message"])
    trace_store.add_event(state["trace_id"], "routing_decision", route)
    return {"route": route}


async def weather_node(state: CoordinatorState) -> CoordinatorState:
    city = state["route"].get("weather_city")
    if not city:
        raise HTTPException(status_code=400, detail="Routing selected weather-agent but no city was provided.")
    payload = await call_agent_via_a2a(
        trace_id=state["trace_id"],
        agent_name="weather-agent",
        base_url=settings.weather_agent_url,
        text=f"Get current weather for {city}.",
        parameters={"city": city},
    )
    return {"weather_payload": payload}


async def packing_node(state: CoordinatorState) -> CoordinatorState:
    weather_payload = state.get("weather_payload")
    if not weather_payload:
        raise HTTPException(status_code=500, detail="Packing agent needs weather context first.")
    payload = await call_agent_via_a2a(
        trace_id=state["trace_id"],
        agent_name="packing-agent",
        base_url=settings.packing_agent_url,
        text=f"Recommend what to wear and carry for {state['route'].get('activity', 'general outing')}.",
        parameters={
            "weather": weather_payload["weather"],
            "activity": state["route"].get("activity", "general outing"),
            "user_goal": state["user_message"],
        },
    )
    return {"packing_payload": payload}


async def assistant_node(state: CoordinatorState) -> CoordinatorState:
    payload = await call_agent_via_a2a(
        trace_id=state["trace_id"],
        agent_name="assistant-agent",
        base_url=settings.assistant_agent_url,
        text=state["user_message"],
        parameters={
            "message": state["user_message"],
            "context": {
                "weather": state.get("weather_payload", {}).get("weather") if state.get("weather_payload") else None,
                "packing": state.get("packing_payload"),
            },
        },
    )
    return {"assistant_payload": payload}


def finalize_node(state: CoordinatorState) -> CoordinatorState:
    assistant_payload = state.get("assistant_payload")
    packing_payload = state.get("packing_payload")
    weather_payload = state.get("weather_payload")
    if assistant_payload:
        return {"final_answer": assistant_payload["message"]}
    if packing_payload:
        return {"final_answer": packing_payload["message"]}
    if weather_payload:
        return {"final_answer": weather_payload["message"]}
    raise HTTPException(status_code=500, detail="No agent produced a response.")


def next_after_route(state: CoordinatorState) -> str:
    sequence = state["route"]["agent_sequence"]
    if "weather-agent" in sequence:
        return "weather"
    if "assistant-agent" in sequence:
        return "assistant"
    return "finalize"


def next_after_weather(state: CoordinatorState) -> str:
    sequence = state["route"]["agent_sequence"]
    if "packing-agent" in sequence:
        return "packing"
    if "assistant-agent" in sequence:
        return "assistant"
    return "finalize"


def next_after_packing(state: CoordinatorState) -> str:
    sequence = state["route"]["agent_sequence"]
    if "assistant-agent" in sequence:
        return "assistant"
    return "finalize"


graph_builder = StateGraph(CoordinatorState)
graph_builder.add_node("route", route_node)
graph_builder.add_node("weather", weather_node)
graph_builder.add_node("packing", packing_node)
graph_builder.add_node("assistant", assistant_node)
graph_builder.add_node("finalize", finalize_node)
graph_builder.set_entry_point("route")
graph_builder.add_conditional_edges(
    "route",
    next_after_route,
    {
        "weather": "weather",
        "assistant": "assistant",
        "finalize": "finalize",
    },
)
graph_builder.add_conditional_edges(
    "weather",
    next_after_weather,
    {
        "packing": "packing",
        "assistant": "assistant",
        "finalize": "finalize",
    },
)
graph_builder.add_conditional_edges(
    "packing",
    next_after_packing,
    {
        "assistant": "assistant",
        "finalize": "finalize",
    },
)
graph_builder.add_edge("assistant", "finalize")
graph_builder.add_edge("finalize", END)
coordinator_graph = graph_builder.compile()


def describe_event(event: dict[str, Any]) -> str:
    event_type = event["type"]
    payload = event["payload"]

    if event_type == "routing_decision":
        agents = ", ".join(payload.get("agent_sequence", [])) or "none"
        city = payload.get("weather_city")
        activity = payload.get("activity")
        extra = []
        if city:
            extra.append(f"The detected city was {city}.")
        if activity:
            extra.append(f"The activity was interpreted as {activity}.")
        suffix = f" {' '.join(extra)}" if extra else ""
        return f"The coordinator chose these agents: {agents}.{suffix} Reason: {payload.get('explanation', '')}"

    if event_type == "a2a_request":
        return (
            f"The coordinator sent an A2A request to {payload.get('target_agent', 'unknown-agent')} "
            f"with message '{payload.get('text', '')}' and parameters {payload.get('parameters', {})}."
        )

    if event_type == "a2a_task_submitted":
        return (
            f"The coordinator created task {payload.get('task_id', '')} for "
            f"{payload.get('target_agent', 'unknown-agent')}. The initial task state was "
            f"'{payload.get('task_state', '')}'."
        )

    if event_type == "a2a_task_poll":
        return (
            f"The coordinator checked task {payload.get('task_id', '')} on "
            f"{payload.get('target_agent', 'unknown-agent')} and saw state "
            f"'{payload.get('task_state', '')}'."
        )

    if event_type == "a2a_response":
        response_payload = payload.get("payload", {})
        return (
            f"{payload.get('target_agent', 'unknown-agent')} replied over A2A with task "
            f"{payload.get('task_id', '')} in state '{payload.get('task_state', '')}'. "
            f"It returned: {response_payload.get('message', '')}"
        )

    return f"{event_type}: {payload}"


def build_story(trace: dict[str, Any]) -> dict[str, Any]:
    steps = []
    for index, event in enumerate(trace.get("events", []), start=1):
        steps.append(
            {
                "step": index,
                "timestamp": event["timestamp"],
                "title": event["type"].replace("_", " ").title(),
                "description": describe_event(event),
            }
        )

    return {
        "trace_id": trace["trace_id"],
        "user_message": trace["user_message"],
        "created_at": trace["created_at"],
        "completed_at": trace.get("completed_at"),
        "summary": "The coordinator routed the request, waited for each A2A task to finish, reused the returned context, and produced the final answer.",
        "final_answer": trace.get("final_answer", ""),
        "steps": steps,
    }


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "agent": "coordinator-agent",
        "model": settings.azure_openai_model,
        "assistant_agent_url": settings.assistant_agent_url,
        "weather_agent_url": settings.weather_agent_url,
        "packing_agent_url": settings.packing_agent_url,
    }


@app.get("/history")
def get_history() -> dict[str, Any]:
    return {"history": history}


@app.get("/traces")
def list_traces() -> dict[str, Any]:
    return {"traces": trace_store.list_trace_summaries()}


@app.get("/traces/{trace_id}")
def get_trace(trace_id: str) -> dict[str, Any]:
    trace = trace_store.get_trace(trace_id)
    if not trace:
        raise HTTPException(status_code=404, detail="Trace not found.")
    return trace


@app.get("/story/{trace_id}")
def get_story(trace_id: str) -> dict[str, Any]:
    trace = trace_store.get_trace(trace_id)
    if not trace:
        raise HTTPException(status_code=404, detail="Trace not found.")
    return build_story(trace)


@app.post("/chat")
async def chat(request: ChatRequest) -> dict[str, Any]:
    remember("user", request.message)
    trace_id = trace_store.start_trace(request.message)
    result = await coordinator_graph.ainvoke(
        {
            "user_message": request.message,
            "trace_id": trace_id,
            "weather_payload": None,
            "packing_payload": None,
            "assistant_payload": None,
        }
    )
    route = result["route"]
    weather_payload = result.get("weather_payload")
    packing_payload = result.get("packing_payload")
    answer = result["final_answer"]

    remember("assistant", answer)
    trace_store.finish_trace(trace_id, answer)

    return {
        "agent": "coordinator-agent",
        "trace_id": trace_id,
        "route": route,
        "answer": answer,
        "weather": weather_payload.get("weather") if weather_payload else None,
        "packing": packing_payload,
    }
