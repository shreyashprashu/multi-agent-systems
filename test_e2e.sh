#!/bin/bash
set -euo pipefail

ROOT="/Users/shreyashprashu/Documents/New project/local_multi_agent_demo"
LOG_DIR="$ROOT/.test-logs"
mkdir -p "$LOG_DIR"

cleanup() {
  if [[ -n "${COORD_PID:-}" ]] && kill -0 "$COORD_PID" 2>/dev/null; then kill "$COORD_PID" 2>/dev/null || true; fi
  if [[ -n "${ASSIST_PID:-}" ]] && kill -0 "$ASSIST_PID" 2>/dev/null; then kill "$ASSIST_PID" 2>/dev/null || true; fi
  if [[ -n "${WEATHER_PID:-}" ]] && kill -0 "$WEATHER_PID" 2>/dev/null; then kill "$WEATHER_PID" 2>/dev/null || true; fi
  if [[ -n "${PACKING_PID:-}" ]] && kill -0 "$PACKING_PID" 2>/dev/null; then kill "$PACKING_PID" 2>/dev/null || true; fi
}

trap cleanup EXIT

cd "$ROOT"

python3 -m uvicorn assistant_agent:app --host 127.0.0.1 --port 8111 > "$LOG_DIR/assistant.log" 2>&1 &
ASSIST_PID=$!
python3 -m uvicorn weather_agent:app --host 127.0.0.1 --port 8112 > "$LOG_DIR/weather.log" 2>&1 &
WEATHER_PID=$!
python3 -m uvicorn packing_agent:app --host 127.0.0.1 --port 8113 > "$LOG_DIR/packing.log" 2>&1 &
PACKING_PID=$!
python3 -m uvicorn coordinator_agent:app --host 127.0.0.1 --port 8110 > "$LOG_DIR/coordinator.log" 2>&1 &
COORD_PID=$!

sleep 3

echo "=== Health ==="
curl -s http://127.0.0.1:8110/health
echo
echo

echo "=== General Assistant Request ==="
curl -s -X POST http://127.0.0.1:8110/chat \
  -H "Content-Type: application/json" \
  -d '{"message":"Explain in 2 sentences what a multi-agent system is."}'
echo
echo

echo "=== Weather Request ==="
curl -s -X POST http://127.0.0.1:8110/chat \
  -H "Content-Type: application/json" \
  -d '{"message":"What is the weather in Mumbai right now?"}'
echo
echo

echo "=== Mixed Request ==="
curl -s -X POST http://127.0.0.1:8110/chat \
  -H "Content-Type: application/json" \
  -d '{"message":"What is the weather in Bengaluru today and what should I wear for an evening walk?"}'
echo
echo

echo "=== Traces ==="
curl -s http://127.0.0.1:8110/traces
echo
echo

echo "=== Story Hint ==="
echo "Take the trace_id from the mixed request and run:"
echo "curl -s http://127.0.0.1:8110/story/<trace_id>"
