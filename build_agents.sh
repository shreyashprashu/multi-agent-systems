#!/usr/bin/env bash
# build_agents.sh — Build each agent Docker image independently.
# Run from the repo root.
#
# Usage:
#   ./build_agents.sh              # build all agents
#   ./build_agents.sh weather      # build only weather-agent
#   ./build_agents.sh coordinator  # build only coordinator-agent

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

build_agent() {
  local name="$1"
  local dockerfile="$2"
  local tag="$3"
  echo "────────────────────────────────────────────────────────"
  echo "  Building: $name  →  $tag"
  echo "────────────────────────────────────────────────────────"
  docker build \
    --file "$dockerfile" \
    --tag "$tag" \
    --label "built_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
    . # build context is repo root
  echo "  ✓ $name built successfully"
}

TARGET="${1:-all}"

case "$TARGET" in
  weather|weather-agent)
    build_agent "weather-agent" "agents/weather_agent/Dockerfile" "local-multi-agent/weather-agent:2.0.0"
    ;;
  packing|packing-agent)
    build_agent "packing-agent" "agents/packing_agent/Dockerfile" "local-multi-agent/packing-agent:1.0.0"
    ;;
  assistant|assistant-agent)
    build_agent "assistant-agent" "agents/assistant_agent/Dockerfile" "local-multi-agent/assistant-agent:2.0.0"
    ;;
  coordinator|coordinator-agent)
    build_agent "coordinator-agent" "agents/coordinator_agent/Dockerfile" "local-multi-agent/coordinator-agent:3.0.0"
    ;;
  all)
    build_agent "weather-agent"     "agents/weather_agent/Dockerfile"     "local-multi-agent/weather-agent:2.0.0"
    build_agent "packing-agent"     "agents/packing_agent/Dockerfile"     "local-multi-agent/packing-agent:1.0.0"
    build_agent "assistant-agent"   "agents/assistant_agent/Dockerfile"   "local-multi-agent/assistant-agent:2.0.0"
    build_agent "coordinator-agent" "agents/coordinator_agent/Dockerfile" "local-multi-agent/coordinator-agent:3.0.0"
    ;;
  *)
    echo "Unknown target: $TARGET"
    echo "Usage: $0 [weather|packing|assistant|coordinator|all]"
    exit 1
    ;;
esac

echo ""
echo "Done. To run everything:"
echo "  docker compose up"
echo ""
echo "To test the coordinator:"
echo "  curl -s -X POST http://127.0.0.1:8110/chat \\"
echo "    -H 'Content-Type: application/json' \\"
echo "    -d '{\"message\":\"What is the weather in Mumbai today and what should I wear?\"}'"
