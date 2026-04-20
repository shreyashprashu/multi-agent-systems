from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

from fastapi import FastAPI, HTTPException

from common.config import settings
from common.mcp import McpServer, McpToolResult
from common.worker_runtime import mount_worker_protocols, run_local_mcp_tool


app = FastAPI(title="packing-agent", version="1.0.0")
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


def build_packing_advice(weather: dict[str, Any], activity: str, user_goal: str) -> dict[str, Any]:
    temp = float(weather.get("temperature_c", 0))
    humidity = float(weather.get("humidity_pct", 0))
    condition = str(weather.get("condition", ""))
    city = str(weather.get("city", "the city"))

    clothing = ["comfortable walking shoes"]
    extras: list[str] = []
    notes: list[str] = []

    if temp >= 28:
        clothing.extend(["light t-shirt", "shorts or breathable joggers"])
        extras.append("water bottle")
    elif temp >= 22:
        clothing.extend(["light t-shirt", "light trousers or joggers"])
    else:
        clothing.extend(["t-shirt", "light jacket or hoodie", "full-length pants"])

    if humidity >= 75:
        extras.append("small towel")
        notes.append("It may feel warmer because humidity is high.")

    if "rain" in condition.lower() or "drizzle" in condition.lower() or "thunderstorm" in condition.lower():
        extras.extend(["compact umbrella", "water-resistant outer layer"])
        notes.append("Rain protection is recommended.")
    elif "clear" in condition.lower() or "cloud" in condition.lower():
        notes.append("Weather looks comfortable for being outdoors.")

    if "walk" in activity.lower():
        extras.append("phone or watch for tracking your walk")

    summary = (
        f"For {user_goal} in {city}, wear {', '.join(clothing[:2])}"
        f"{'' if len(clothing) <= 2 else ', plus ' + ', '.join(clothing[2:])}."
    )
    if extras:
        summary += f" Bring {', '.join(extras)}."

    return {
        "agent": "packing-agent",
        "message": summary,
        "clothing_items": clothing,
        "extra_items": extras,
        "notes": notes,
        "activity": activity,
        "based_on_weather": weather,
    }


@mcp.tool(
    name="recommend_packing",
    description="Recommend clothing and small items based on weather and activity.",
    schema={
        "properties": {
            "weather": {"type": "object", "description": "Structured weather data from weather-agent."},
            "activity": {"type": "string", "description": "Planned activity, for example evening walk."},
            "user_goal": {"type": "string", "description": "Original user request or intent."},
        },
        "required": ["weather", "activity", "user_goal"],
    },
)
async def recommend_packing(arguments: dict[str, Any]) -> McpToolResult:
    weather = arguments.get("weather")
    if not isinstance(weather, dict) or not weather:
        return McpToolResult(
            content=[{"type": "text", "text": "Packing advice requires structured weather data."}],
            isError=True,
        )

    activity = str(arguments.get("activity", "general outing")).strip()
    user_goal = str(arguments.get("user_goal", "the plan")).strip()
    remember("user", f"packing advice for {activity}")
    # Simulate realistic agent think-time (analysing weather + building advice)
    await asyncio.sleep(1.0)
    payload = build_packing_advice(weather, activity, user_goal)
    remember("assistant", payload["message"])
    return McpToolResult(
        content=[
            {"type": "text", "text": payload["message"]},
            {"type": "json_data", "data": payload},
        ]
    )


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "agent": "packing-agent",
        "description": "Recommends clothing and small essentials from weather context.",
    }


@app.get("/history")
def get_history() -> dict[str, Any]:
    return {"history": history}


@app.post("/advice")
async def advice(body: dict[str, Any]) -> dict[str, Any]:
    result = await run_local_mcp_tool(mcp, "recommend_packing", body)
    if result.get("agent") != "packing-agent":
        raise HTTPException(status_code=500, detail="Packing MCP tool returned an unexpected payload.")
    return result


async def execute_a2a_message(text: str, arguments: dict[str, Any]) -> dict[str, Any]:
    merged = {
        "weather": arguments.get("weather", {}),
        "activity": arguments.get("activity", "general outing"),
        "user_goal": arguments.get("user_goal", text),
    }
    return await run_local_mcp_tool(mcp, "recommend_packing", merged)


mount_worker_protocols(
    app=app,
    mcp=mcp,
    name="packing-agent",
    description="Simple packing and clothing advisor that uses weather context.",
    base_url=settings.packing_agent_url,
    tags=["packing", "clothing", "advice"],
    skills=[
        {
            "id": "recommend_packing",
            "name": "Recommend Packing",
            "description": "Recommend clothing and small items based on weather and activity.",
            "tags": ["packing", "clothing", "weather"],
        }
    ],
    execute=execute_a2a_message,
)
