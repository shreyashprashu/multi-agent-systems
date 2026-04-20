#!/bin/bash
set -euo pipefail

ROOT="/Users/shreyashprashu/Documents/New project/local_multi_agent_demo"
LOG_DIR="$ROOT/.logs"
mkdir -p "$LOG_DIR"

cd "$ROOT"

# ── Resolve the correct Python (prefer the project venv) ─────────────────────
# The venv lives one level up at "New project/.venv"
VENV_PYTHON="$(dirname "$ROOT")/.venv/bin/python3"
if [[ -x "$VENV_PYTHON" ]]; then
  PYTHON="$VENV_PYTHON"
  echo "Using venv Python: $PYTHON"
elif command -v python3 &>/dev/null && python3 -c "import uvicorn" 2>/dev/null; then
  PYTHON="python3"
  echo "Using system python3: $(which python3)"
else
  echo "ERROR: Could not find a Python with uvicorn installed."
  echo "  Tried: $VENV_PYTHON"
  echo "  Activate your venv first:  source '$(dirname "$ROOT")/.venv/bin/activate'"
  exit 1
fi

cleanup() {
  for pid in "${PIDS[@]:-}"; do
    if kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
    fi
  done
}

trap cleanup EXIT

declare -a PIDS=()

"$PYTHON" -m uvicorn assistant_agent:app   --host 127.0.0.1 --port 8111 > "$LOG_DIR/assistant.log"   2>&1 &
PIDS+=($!)
"$PYTHON" -m uvicorn weather_agent:app     --host 127.0.0.1 --port 8112 > "$LOG_DIR/weather.log"     2>&1 &
PIDS+=($!)
"$PYTHON" -m uvicorn packing_agent:app     --host 127.0.0.1 --port 8113 > "$LOG_DIR/packing.log"     2>&1 &
PIDS+=($!)

sleep 3   # give worker agents time to bind before coordinator starts

"$PYTHON" -m uvicorn coordinator_agent:app --host 127.0.0.1 --port 8110 > "$LOG_DIR/coordinator.log" 2>&1 &
PIDS+=($!)

sleep 3

echo ""
echo "All agents running:"
echo "  Coordinator: http://127.0.0.1:8110"
echo "  Assistant:   http://127.0.0.1:8111"
echo "  Weather:     http://127.0.0.1:8112"
echo "  Packing:     http://127.0.0.1:8113"
echo ""
echo "Quick test:"
echo "  curl -s -X POST http://127.0.0.1:8110/chat \\"
echo "    -H 'Content-Type: application/json' \\"
echo "    -d '{\"message\":\"What is the weather in Mumbai and what should I wear?\"}' | python3 -m json.tool"
echo ""
echo "Logs:"
echo "  tail -f $LOG_DIR/coordinator.log"
echo ""
echo "Press Ctrl+C to stop all agents."

wait
