# Local Multi-Agent Demo

A simple four-agent system you can run locally before moving to Azure Container Apps.

## Agents

- `coordinator_agent`: receives the user request, uses Azure OpenAI to decide which agent(s) should handle it, and returns the final answer
- `assistant_agent`: general-purpose Azure OpenAI assistant
- `weather_agent`: fetches live weather
- `packing_agent`: turns weather context into clothing and small-item advice

## Architecture

```text
User -> coordinator_agent -> assistant_agent
                       \-> weather_agent -> packing_agent
```

For mixed requests like "What's the weather in Mumbai and what should I pack?",
the coordinator calls the weather agent over A2A, waits for its task to complete, sends the weather to the packing agent over A2A, waits again, and then passes both contexts to the assistant agent over A2A.

## Protocols

- A2A is used for agent-to-agent communication
- MCP is used for each agent's local tools
- LangGraph is used inside the coordinator to keep the orchestration flow readable

In this demo:

- `weather_agent` exposes `get_current_weather` as an MCP tool
- `packing_agent` exposes `recommend_packing` as an MCP tool
- `assistant_agent` exposes `answer_user_request` as an MCP tool
- each worker's A2A handler internally invokes its MCP tool
- the coordinator talks to the workers over A2A, waits for task completion by polling `tasks/get`, runs the flow as a LangGraph graph, and records every hop in a trace

## Setup

Create a `.env` file in this folder from `.env.example`.

Required values:

- `AZURE_OPENAI_BASE_URL`
- `AZURE_OPENAI_API_KEY`
- `AZURE_OPENAI_MODEL`

Known working deployment names on your Azure resource:

- `gpt-4.1-mini`
- `gpt-4.1`

## Run locally

```bash
cd "/Users/shreyashprashu/Documents/New project/local_multi_agent_demo"
source "/Users/shreyashprashu/Documents/New project/.venv/bin/activate"
cp .env.example .env
# fill in the values
bash run_local.sh
```

Coordinator API:

- `GET http://127.0.0.1:8110/health`
- `POST http://127.0.0.1:8110/chat`
- `GET http://127.0.0.1:8110/traces`
- `GET http://127.0.0.1:8110/traces/<trace_id>`
- `GET http://127.0.0.1:8110/story/<trace_id>`

Example:

```bash
curl -s -X POST http://127.0.0.1:8110/chat \
  -H "Content-Type: application/json" \
  -d '{"message":"What is the weather in Mumbai today and what should I wear?"}'
```

Prompts that create richer inter-agent traces:

```bash
curl -s -X POST http://127.0.0.1:8110/chat \
  -H "Content-Type: application/json" \
  -d '{"message":"What is the weather in Bengaluru tonight, what should I wear for an evening walk, and what should I carry with me?"}'

curl -s -X POST http://127.0.0.1:8110/chat \
  -H "Content-Type: application/json" \
  -d '{"message":"I am going sightseeing in Mumbai this afternoon. Check the weather, suggest what to wear, and tell me what essentials to carry."}'
```

Trace follow-up commands:

```bash
curl -s http://127.0.0.1:8110/traces
curl -s http://127.0.0.1:8110/story/<trace_id>
curl -s http://127.0.0.1:8110/traces/<trace_id>
```

## Interactive demo

In a second terminal:

```bash
cd "/Users/shreyashprashu/Documents/New project/local_multi_agent_demo"
source "/Users/shreyashprashu/Documents/New project/.venv/bin/activate"
python3 chat_cli.py
```

## End-to-end test

```bash
cd "/Users/shreyashprashu/Documents/New project/local_multi_agent_demo"
source "/Users/shreyashprashu/Documents/New project/.venv/bin/activate"
bash test_e2e.sh
```

## Notes

- Secrets are loaded from environment variables or `.env`; they are not hardcoded in source.
- The weather agent uses the Open-Meteo public API for live weather data.
- This project is meant for local validation first. It is structured so each app can be containerized later.
- The coordinator trace shows how agents communicated with each other on every request.
- The `story` endpoint gives a human-readable narration of the same trace.
- For mixed prompts you should now see: route decision -> weather task submit/poll/complete -> packing task submit/poll/complete -> assistant task submit/poll/complete -> final answer.
