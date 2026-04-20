from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Query

from common.config import settings
from common.mcp import McpServer, McpToolResult
from common.worker_runtime import mount_worker_protocols, run_local_mcp_tool


app = FastAPI(title="weather-agent", version="2.0.0")
mcp = McpServer()
history: list[dict[str, Any]] = []


WEATHER_CODES = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    71: "Slight snow",
    73: "Moderate snow",
    75: "Heavy snow",
    80: "Rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    95: "Thunderstorm",
}


def remember(role: str, content: str) -> None:
    history.append(
        {
            "role": role,
            "content": content,
            "timestamp": datetime.now().astimezone().isoformat(),
        }
    )
    del history[:-20]


async def fetch_weather(city: str) -> dict[str, Any]:  # noqa: RUF029
    async with httpx.AsyncClient(timeout=20.0) as client:
        geo = await client.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": city, "count": 1, "language": "en", "format": "json"},
        )
        geo.raise_for_status()
        geo_json = geo.json()
        results = geo_json.get("results") or []
        if not results:
            raise HTTPException(status_code=404, detail=f"Could not find a city match for '{city}'.")

        place = results[0]
        forecast = await client.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": place["latitude"],
                "longitude": place["longitude"],
                "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m",
                "timezone": "auto",
            },
        )
        forecast.raise_for_status()
        current = forecast.json()["current"]

    return {
        "city": place["name"],
        "country": place.get("country"),
        "latitude": place["latitude"],
        "longitude": place["longitude"],
        "temperature_c": current["temperature_2m"],
        "humidity_pct": current["relative_humidity_2m"],
        "wind_speed_kmh": current["wind_speed_10m"],
        "condition": WEATHER_CODES.get(current["weather_code"], f"Code {current['weather_code']}"),
        "observed_at": current["time"],
    }


@mcp.tool(
    name="get_current_weather",
    description="Fetch current weather for a city.",
    schema={
        "properties": {
            "city": {"type": "string", "description": "City name to fetch weather for."},
        },
        "required": ["city"],
    },
)
async def get_current_weather(arguments: dict[str, Any]) -> McpToolResult:
    city = str(arguments.get("city", "")).strip()
    if not city:
        return McpToolResult(
            content=[{"type": "text", "text": "The weather tool requires a city."}],
            isError=True,
        )

    remember("user", f"weather for {city}")
    # Simulate realistic agent think-time (fetching & parsing live data)
    await asyncio.sleep(0.8)
    weather = await fetch_weather(city)
    message = (
        f"Current weather in {weather['city']}, {weather['country']}: "
        f"{weather['temperature_c']} C, {weather['condition']}, "
        f"humidity {weather['humidity_pct']}%, wind {weather['wind_speed_kmh']} km/h."
    )
    remember("assistant", message)
    payload = {
        "agent": "weather-agent",
        "message": message,
        "weather": weather,
    }
    return McpToolResult(
        content=[
            {"type": "text", "text": message},
            {"type": "json_data", "data": payload},
        ]
    )


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "agent": "weather-agent",
        "source": "Open-Meteo",
    }


@app.get("/history")
def get_history() -> dict[str, Any]:
    return {"history": history}


@app.get("/weather")
async def weather(city: str = Query(..., min_length=1)) -> dict[str, Any]:
    return await run_local_mcp_tool(mcp, "get_current_weather", {"city": city})


async def execute_a2a_message(text: str, arguments: dict[str, Any]) -> dict[str, Any]:
    return await run_local_mcp_tool(mcp, "get_current_weather", {"city": arguments.get("city", "")})


mount_worker_protocols(
    app=app,
    mcp=mcp,
    name="weather-agent",
    description="Live weather agent backed by the Open-Meteo API.",
    base_url=settings.weather_agent_url,
    tags=["weather", "forecast", "temperature"],
    skills=[
        {
            "id": "get_current_weather",
            "name": "Get Current Weather",
            "description": "Fetch the current weather for a city.",
            "tags": ["weather", "forecast"],
        }
    ],
    execute=execute_a2a_message,
)
