from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any


class TraceStore:
    def __init__(self) -> None:
        self._traces: dict[str, dict[str, Any]] = {}

    def start_trace(self, user_message: str) -> str:
        trace_id = str(uuid.uuid4())
        self._traces[trace_id] = {
            "trace_id": trace_id,
            "user_message": user_message,
            "created_at": datetime.now().astimezone().isoformat(),
            "events": [],
        }
        return trace_id

    def add_event(self, trace_id: str, event_type: str, payload: dict[str, Any]) -> None:
        trace = self._traces.get(trace_id)
        if not trace:
            return
        trace["events"].append(
            {
                "timestamp": datetime.now().astimezone().isoformat(),
                "type": event_type,
                "payload": payload,
            }
        )

    def finish_trace(self, trace_id: str, final_answer: str) -> None:
        trace = self._traces.get(trace_id)
        if not trace:
            return
        trace["final_answer"] = final_answer
        trace["completed_at"] = datetime.now().astimezone().isoformat()

    def get_trace(self, trace_id: str) -> dict[str, Any] | None:
        return self._traces.get(trace_id)

    def list_traces(self) -> list[dict[str, Any]]:
        traces = list(self._traces.values())
        traces.sort(key=lambda item: item["created_at"], reverse=True)
        return traces[:20]

    def list_trace_summaries(self) -> list[dict[str, Any]]:
        summaries: list[dict[str, Any]] = []
        for trace in self.list_traces():
            summaries.append(
                {
                    "trace_id": trace["trace_id"],
                    "created_at": trace["created_at"],
                    "user_message": trace["user_message"],
                    "completed_at": trace.get("completed_at"),
                    "event_count": len(trace.get("events", [])),
                    "final_answer": trace.get("final_answer", ""),
                }
            )
        return summaries
