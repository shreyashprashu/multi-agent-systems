from __future__ import annotations

import sys

import httpx

from common.config import settings


def main() -> int:
    print("Local multi-agent demo. Type 'exit' to quit.")
    while True:
        try:
            message = input("\nYou: ").strip()
        except EOFError:
            print()
            return 0

        if message.lower() in {"exit", "quit"}:
            return 0
        if not message:
            continue

        try:
            response = httpx.post(
                f"{settings.coordinator_url}/chat",
                json={"message": message},
                timeout=settings.request_timeout_seconds,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:
            print(f"\nError: {exc}")
            continue

        print(f"\nCoordinator: {payload['answer']}")
        print(f"Route: {payload['route']['agent_sequence']}")


if __name__ == "__main__":
    raise SystemExit(main())
