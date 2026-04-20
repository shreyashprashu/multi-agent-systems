from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def load_local_env() -> None:
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.exists():
        return

    for line in env_path.read_text().splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


load_local_env()


@dataclass(frozen=True)
class Settings:
    azure_openai_base_url: str = os.getenv("AZURE_OPENAI_BASE_URL", "").rstrip("/")
    azure_openai_api_key: str = os.getenv("AZURE_OPENAI_API_KEY", "")
    azure_openai_model: str = os.getenv("AZURE_OPENAI_MODEL", "gpt-4.1-mini")
    coordinator_url: str = os.getenv("COORDINATOR_URL", "http://127.0.0.1:8110")
    assistant_agent_url: str = os.getenv("ASSISTANT_AGENT_URL", "http://127.0.0.1:8111")
    weather_agent_url: str = os.getenv("WEATHER_AGENT_URL", "http://127.0.0.1:8112")
    packing_agent_url: str = os.getenv("PACKING_AGENT_URL", "http://127.0.0.1:8113")
    request_timeout_seconds: float = float(os.getenv("REQUEST_TIMEOUT_SECONDS", "30"))
    task_poll_interval_seconds: float = float(os.getenv("TASK_POLL_INTERVAL_SECONDS", "0.4"))

    @property
    def azure_openai_v1_base_url(self) -> str:
        return self.azure_openai_base_url.rstrip("/") + "/openai/v1/"

    @property
    def has_openai_config(self) -> bool:
        invalid_markers = ("your-resource", "replace-me", "example.com")
        return bool(
            self.azure_openai_base_url
            and self.azure_openai_api_key
            and self.azure_openai_model
            and not any(marker in self.azure_openai_base_url for marker in invalid_markers)
            and self.azure_openai_api_key != "replace-me"
        )


settings = Settings()
