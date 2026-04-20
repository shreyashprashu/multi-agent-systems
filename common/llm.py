from __future__ import annotations

import json
from typing import Any

from openai import OpenAI

from common.config import settings


def get_client() -> OpenAI:
    if not settings.has_openai_config:
        raise RuntimeError("Azure OpenAI configuration is missing.")
    return OpenAI(
        api_key=settings.azure_openai_api_key,
        base_url=settings.azure_openai_v1_base_url,
    )


def generate_text(
    *,
    instructions: str,
    user_input: str,
    max_output_tokens: int = 500,
) -> dict[str, Any]:
    client = get_client()
    response = client.responses.create(
        model=settings.azure_openai_model,
        instructions=instructions,
        input=user_input,
        max_output_tokens=max_output_tokens,
    )
    return {
        "text": getattr(response, "output_text", "") or "",
        "response_id": response.id,
        "model": settings.azure_openai_model,
    }


def generate_json(
    *,
    instructions: str,
    user_input: str,
    max_output_tokens: int = 300,
) -> dict[str, Any]:
    raw = generate_text(
        instructions=instructions,
        user_input=user_input,
        max_output_tokens=max_output_tokens,
    )["text"]
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        start = raw.find("{")
        end = raw.rfind("}")
        if start != -1 and end != -1 and end > start:
            return json.loads(raw[start : end + 1])
        raise ValueError(f"Model did not return valid JSON: {raw}")
