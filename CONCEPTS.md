# Understanding the Multi-Agent Project — From Zero to Advanced

> This guide explains every concept used in `local_multi_agent_demo`, in the order you need to learn them. Each section builds on the last. By the end you will understand exactly how the code works.

---

## How to Use This Guide

### The order to learn these concepts

```
Week 1 (foundations)        Week 2 (agent-specific)     Week 3 (this project)
────────────────────        ───────────────────────     ────────────────────
FastAPI basics              MCP protocol                LangGraph graph
  → @app.get/post           → @mcp.tool decorator       → StateGraph
  → async/await             → McpToolResult             → add_node / add_edge
  → Pydantic models         → /mcp endpoint             → conditional edges

                            A2A protocol                Full flow
                            → submit task               → route → weather
                            → poll for result           → packing → assistant
                            → artifacts                 → finalize
```

### The single most important thing to understand

Every "agent" in this project is just a little web server. They all follow the **same pattern**:

```python
app = FastAPI()          # 1. create the web server
mcp = McpServer()        # 2. create the tool registry

@mcp.tool(...)           # 3. register what this agent can DO
async def my_tool(args):
    ...

mount_worker_protocols(  # 4. wire everything up
    app=app, mcp=mcp, execute=my_execute_fn, ...
)
# Now the agent has: /health  /a2a  /mcp  /.well-known/agent-card.json
```

Once you understand that pattern, all four agent files suddenly look **identical in structure** — they just have different tools inside.

Start at **Section 2 (FastAPI)** and work your way down. Sections **7 and 8** (the communication diagrams and full request trace) are the payoff — everything before them is just building up to understanding those two sections.

---

## Table of Contents

1. [The Big Picture — What is this system?](#1-the-big-picture)
2. [FastAPI — The Web Server Each Agent Runs On](#2-fastapi)
3. [Pydantic — How Data is Validated and Typed](#3-pydantic)
4. [LangGraph — The Brain of the Coordinator](#4-langgraph)
5. [MCP — Model Context Protocol](#5-mcp-model-context-protocol)
6. [A2A — Agent-to-Agent Communication Protocol](#6-a2a-agent-to-agent-protocol)
7. [How Agent Communication Actually Works (Step by Step)](#7-how-agent-communication-works)
8. [The Full Request Flow — Tracing One curl Command](#8-the-full-request-flow)
9. [The Common Module — Shared Plumbing](#9-the-common-module)
10. [Mental Model Summary](#10-mental-model-summary)
11. [Quick Reference: Key Terms](#11-quick-reference-key-terms)

---

## 1. The Big Picture

### What problem are we solving?

Imagine you ask: _"What should I wear in Mumbai today?"_

A single AI model could try to answer this, but it would have to:
- Know how to fetch live weather data
- Know how to give clothing advice
- Know how to write a good final summary

Instead, this project splits those responsibilities across **4 separate agents** — small, focused programs that each do one thing well and talk to each other.

```
You (curl)
    │
    ▼
┌─────────────────────┐
│  Coordinator Agent  │  ← "The manager" — decides who to call
│     port 8110       │
└──────────┬──────────┘
           │  calls each worker via HTTP
     ┌─────┴──────┬──────────────┐
     ▼            ▼              ▼
┌─────────┐  ┌─────────┐  ┌───────────┐
│ Weather │  │ Packing │  │ Assistant │
│  Agent  │  │  Agent  │  │   Agent   │
│  :8112  │  │  :8113  │  │   :8111   │
└─────────┘  └─────────┘  └───────────┘
     │
     ▼
Open-Meteo API (free weather data on the internet)
```

### The three questions to always keep in mind

1. **Which agent does what?**
2. **How do agents talk to each other?**
3. **Who decides which agents to call?**

Everything in this codebase is answering those three questions.

---

## 2. FastAPI

### What is it?

FastAPI is a Python library for building HTTP APIs — it lets you write functions that respond to HTTP requests (like `curl` or a browser).

Every agent in this project **is a FastAPI app**. That means every agent is a small web server.

### The simplest possible FastAPI app

```python
from fastapi import FastAPI

app = FastAPI()          # Create the web server

@app.get("/hello")       # When someone does GET /hello ...
def say_hello():
    return {"msg": "Hello!"}   # ... return this JSON
```

If you run this and visit `http://localhost:8000/hello`, you get `{"msg": "Hello!"}`.

### How it's used in this project

Every agent file (`weather_agent.py`, `packing_agent.py`, etc.) starts with:

```python
# weather_agent.py
from fastapi import FastAPI

app = FastAPI(title="weather-agent", version="2.0.0")
```

This `app` object is the agent. When you run:
```bash
python -m uvicorn weather_agent:app --port 8112
```

Uvicorn is the **web server** that takes your `app` object and actually listens for HTTP connections on port 8112.

### The endpoints in weather_agent.py explained

```python
# Anyone can call GET /health to check if the agent is alive
@app.get("/health")
def health():
    return {"status": "ok", "agent": "weather-agent"}

# You can call GET /weather?city=Mumbai to get weather directly
@app.get("/weather")
async def weather(city: str = Query(..., min_length=1)):
    return await run_local_mcp_tool(mcp, "get_current_weather", {"city": city})
```

### `async def` vs `def` — why does it matter?

Python normally runs one line at a time. When you do a network request (like calling the weather API), you'd normally have to **wait and do nothing** until it responds.

`async/await` lets Python say: _"While I'm waiting for the weather API, go handle other requests."_

```python
# BAD — blocks everything while waiting for weather API
def fetch_weather():
    result = requests.get("https://api.weather.com/...")  # everyone waits here
    return result

# GOOD — yields control while waiting
async def fetch_weather():
    async with httpx.AsyncClient() as client:
        result = await client.get("https://api.weather.com/...")  # Python does other work here
    return result
```

This is why the project uses `httpx` (async HTTP client) instead of `requests`, and `asyncio.sleep` instead of `time.sleep`.

---

## 3. Pydantic

### What is it?

Pydantic is a library for **validating and structuring data**. Instead of working with raw dictionaries, you define a class that describes the shape of your data, and Pydantic checks that incoming data matches.

### Basic example

```python
from pydantic import BaseModel

class ChatRequest(BaseModel):
    message: str    # required, must be a string

# If someone sends {"message": 123}, Pydantic converts 123 → "123"
# If someone sends {}, Pydantic raises a validation error automatically
```

### How it's used in this project

In `coordinator_agent.py`:
```python
class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1)   # required, at least 1 character

@app.post("/chat")
async def chat(request: ChatRequest):         # FastAPI auto-parses the JSON body
    ...
```

When you run `curl -d '{"message":"hello"}'`, FastAPI reads the JSON body, creates a `ChatRequest` object, and validates it — all automatically.

Pydantic is also used for **all the A2A data structures** in `common/a2a.py` — `Task`, `TaskStatus`, `Artifact`, etc.

---

## 4. LangGraph

### What is it?

LangGraph is a library for building **stateful, multi-step workflows** where the sequence of steps can depend on previous results.

Think of it as a **flowchart you can code**. Each box in the flowchart is a "node" (a Python function). Arrows between boxes are "edges". Some arrows are conditional — they point to different boxes depending on the result.

### Core concepts

#### State
A shared dictionary that gets passed from node to node and can be updated at each step.

```python
from typing_extensions import TypedDict

class CoordinatorState(TypedDict, total=False):
    user_message: str           # set at the start
    trace_id: str               # set at the start
    route: dict                 # set by route_node
    weather_payload: dict       # set by weather_node
    packing_payload: dict       # set by packing_node
    assistant_payload: dict     # set by assistant_node
    final_answer: str           # set by finalize_node
```

Each node **reads from** and **writes to** this dictionary. The dictionary flows through the entire graph.

#### Nodes
Functions that receive the current state and return a partial update:

```python
async def weather_node(state: CoordinatorState) -> CoordinatorState:
    city = state["route"]["weather_city"]
    payload = await call_weather_agent(city)
    return {"weather_payload": payload}   # only return what changed
```

#### Edges
Connections between nodes. Can be fixed or conditional.

```python
# Fixed edge: assistant always goes to finalize
graph_builder.add_edge("assistant", "finalize")

# Conditional edge: after routing, WHERE you go depends on the result
def next_after_route(state) -> str:
    sequence = state["route"]["agent_sequence"]
    if "weather-agent" in sequence:
        return "weather"      # go to weather node
    if "assistant-agent" in sequence:
        return "assistant"    # go to assistant node
    return "finalize"

graph_builder.add_conditional_edges(
    "route",           # from this node...
    next_after_route,  # call this function to decide...
    {
        "weather":   "weather",    # if it returns "weather", go to weather node
        "assistant": "assistant",  # if it returns "assistant", go to assistant node
        "finalize":  "finalize",   # if it returns "finalize", go to finalize node
    }
)
```

### The complete graph in coordinator_agent.py

```
         START
           │
           ▼
       [route]          ← Calls LLM to decide which agents to use
           │
    ┌──────┴───────┐
    │              │
    ▼              ▼
[weather]      [assistant]   ← If no weather needed, skip straight to assistant
    │              │
    ├──────┐        │
    │      │        │
    ▼      ▼        │
[packing] [assistant] ◄──────┘
    │
    ▼
[assistant]
    │
    ▼
[finalize]           ← Picks the best answer from whatever agents ran
    │
    ▼
   END
```

### How you build and run a graph

```python
from langgraph.graph import StateGraph, END

# 1. Create the graph builder with your state type
graph_builder = StateGraph(CoordinatorState)

# 2. Add nodes (name → function)
graph_builder.add_node("route",     route_node)
graph_builder.add_node("weather",   weather_node)
graph_builder.add_node("packing",   packing_node)
graph_builder.add_node("assistant", assistant_node)
graph_builder.add_node("finalize",  finalize_node)

# 3. Set where the graph starts
graph_builder.set_entry_point("route")

# 4. Add edges
graph_builder.add_conditional_edges("route",   next_after_route,   {...})
graph_builder.add_conditional_edges("weather", next_after_weather, {...})
graph_builder.add_conditional_edges("packing", next_after_packing, {...})
graph_builder.add_edge("assistant", "finalize")
graph_builder.add_edge("finalize",  END)

# 5. Compile into a runnable graph
coordinator_graph = graph_builder.compile()

# 6. Run it
result = await coordinator_graph.ainvoke({
    "user_message": "What should I wear in Mumbai?",
    "trace_id": "abc-123",
})
```

`.ainvoke()` runs the whole graph asynchronously and returns the final state dictionary.

---

## 5. MCP — Model Context Protocol

### What is it?

MCP (Model Context Protocol) is a standard way for a program to **advertise which tools it can perform** and let other programs **call those tools** over HTTP.

Think of it like a restaurant menu:
- The restaurant (MCP server) has a **menu of dishes** (list of tools)
- A customer (MCP client) can **ask for the menu** (`tools/list`) or **order a dish** (`tools/call`)

### The two MCP calls

```
POST /mcp
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "tools/list"   ← "What can you do?"
}

→ Response:
{
  "result": {
    "tools": [
      {
        "name": "get_current_weather",
        "description": "Fetch current weather for a city.",
        "inputSchema": {
          "type": "object",
          "properties": { "city": {"type": "string"} },
          "required": ["city"]
        }
      }
    ]
  }
}
```

```
POST /mcp
{
  "jsonrpc": "2.0",
  "id": 2,
  "method": "tools/call",   ← "Give me the weather for Mumbai"
  "params": {
    "name": "get_current_weather",
    "arguments": { "city": "Mumbai" }
  }
}
```

### How MCP is implemented in this project

`common/mcp.py` defines a lightweight `McpServer` class:

```python
class McpServer:
    def __init__(self):
        self._tools = {}     # tool name → McpTool metadata
        self._handlers = {}  # tool name → Python function

    def tool(self, name, description, schema):
        """Decorator: registers a function as an MCP tool"""
        def decorator(fn):
            self._tools[name] = McpTool(name=name, description=description, ...)
            self._handlers[name] = fn
            return fn
        return decorator

    async def call_tool(self, name, arguments):
        """Actually run the tool function"""
        return await self._handlers[name](arguments)
```

In `weather_agent.py`, you register a tool using the `@mcp.tool(...)` decorator:

```python
mcp = McpServer()

@mcp.tool(
    name="get_current_weather",
    description="Fetch current weather for a city.",
    schema={
        "properties": {
            "city": {"type": "string", "description": "City name"}
        },
        "required": ["city"],
    },
)
async def get_current_weather(arguments: dict) -> McpToolResult:
    city = arguments["city"]
    weather = await fetch_weather(city)   # real API call
    return McpToolResult(
        content=[
            {"type": "text", "text": f"Weather in {city}: 28°C"},
            {"type": "json_data", "data": {"city": city, "temp": 28}},
        ]
    )
```

The `McpToolResult` always has a `content` list. Each item is either:
- `{"type": "text", "text": "..."}` — a human-readable string
- `{"type": "json_data", "data": {...}}` — structured data for machines

### `mount_worker_protocols` wires MCP into FastAPI

At the bottom of each agent file:
```python
mount_worker_protocols(
    app=app,     # the FastAPI app
    mcp=mcp,     # the MCP server with registered tools
    ...
)
```

This function (in `common/worker_runtime.py`) adds a `/mcp` route to the FastAPI app so the MCP tools are accessible over HTTP.

### Why MCP?

MCP is a **standard interface**. If you write your tool as an MCP tool, any MCP-compatible client (LLMs, other agents, IDEs) can discover and call it without reading your source code. It's like a universal power plug adapter for AI tools.

---

## 6. A2A — Agent-to-Agent Protocol

### What is it?

A2A (Agent-to-Agent) is a protocol for **asynchronous communication between agents**. The key word is **asynchronous** — you send a task and poll for the result later, instead of waiting for an immediate response.

### Why asynchronous?

Agents can be slow. Getting weather, calling an LLM, doing analysis — these can take 2–10 seconds. If you used a normal synchronous HTTP call, the caller would have to hold the connection open the entire time.

A2A solves this with a 3-step dance:

```
Step 1:  Caller → POST /a2a  →  "Here's a task"
         Caller ← 200 OK     ←  {"task_id": "abc", "state": "submitted"}

Step 2:  Caller → POST /a2a  →  {"method": "tasks/get", "taskId": "abc"}
         Caller ← 200 OK     ←  {"state": "working"}   ← not done yet, try again

Step 3:  Caller → POST /a2a  →  {"method": "tasks/get", "taskId": "abc"}
         Caller ← 200 OK     ←  {"state": "completed", "artifacts": [...]}  ← done!
```

The agent processes the task in a **background coroutine** while the caller polls.

### Task states

```
submitted → working → completed
                    → failed
                    → canceled
```

### The JSON-RPC envelope

All A2A messages are wrapped in **JSON-RPC 2.0** format:

```json
{
  "jsonrpc": "2.0",
  "id": "some-unique-id",
  "method": "message/send",
  "params": { ... }
}
```

And responses always look like:
```json
{
  "jsonrpc": "2.0",
  "id": "some-unique-id",
  "result": { ... },
  "error": null
}
```

This is a widely used standard format. The `id` field links each response to its request.

### Sending a message — the full payload

```json
POST /a2a
{
  "jsonrpc": "2.0",
  "id": "req-001",
  "method": "message/send",
  "params": {
    "message": {
      "role": "user",
      "messageId": "msg-abc",
      "parts": [
        {"kind": "text", "text": "Get weather for Mumbai"},
        {"kind": "data", "data": {"city": "Mumbai"}}
      ]
    },
    "contextId": "trace-xyz"
  }
}
```

A message has `parts`. Each part is either:
- `{"kind": "text", "text": "..."}` — the human-readable instruction
- `{"kind": "data", "data": {...}}` — structured parameters

### The Task response

```json
{
  "jsonrpc": "2.0",
  "id": "req-001",
  "result": {
    "id": "task-001",
    "contextId": "trace-xyz",
    "status": {"state": "submitted"},
    "messages": [...],
    "artifacts": []
  }
}
```

When the task is **completed**, `artifacts` contains the result:

```json
"artifacts": [
  {
    "name": "weather-agent result",
    "parts": [
      {"kind": "text", "text": "Weather in Mumbai: 28C, Mainly clear"},
      {"kind": "data", "data": {"city": "Mumbai", "temp": 28, "..."": "..."}}
    ]
  }
]
```

### How A2A is implemented in this project

**Client side** (`common/a2a.py` — `A2AClient`):

```python
class A2AClient:
    def __init__(self, base_url, timeout=30.0):
        self.base_url = base_url

    async def send_message(self, text, parameters=None) -> Task:
        """Step 1: Submit the task"""
        # builds the JSON-RPC payload
        # POSTs to /a2a
        # returns a Task object with state="submitted"

    async def get_task(self, task_id) -> Task:
        """Step 2: Poll for result"""
        # POSTs {"method": "tasks/get", "taskId": task_id} to /a2a
        # returns the current Task

    async def wait_for_task(self, task_id) -> tuple[Task, list[Task]]:
        """Loops get_task() until state is completed/failed"""
        for _ in range(120):
            task = await self.get_task(task_id)
            if task.status.state in {COMPLETED, FAILED, CANCELED}:
                return task, polls
            await asyncio.sleep(0.4)   # wait 400ms before polling again
```

**Server side** (`common/worker_runtime.py` — the `/a2a` endpoint):

```python
@app.post("/a2a")
async def a2a_endpoint(request: Request):
    body = await request.json()
    rpc = JsonRpcRequest(**body)

    if rpc.method == "tasks/get":
        # Look up the task in the in-memory dictionary
        task = tasks.get(task_id)
        return JsonRpcResponse.ok(rpc.id, task.model_dump())

    if rpc.method == "message/send":
        # Create a new task record
        task = Task(status=TaskStatus(state=SUBMITTED))
        tasks[task.id] = task

        # Start processing in the background (non-blocking!)
        asyncio.create_task(run_task())

        # Return immediately with state="submitted"
        return JsonRpcResponse.ok(rpc.id, task.model_dump())
```

The critical line is `asyncio.create_task(run_task())`. This launches the actual work as a **background coroutine** and returns immediately. While the background task runs, the caller can poll via `tasks/get`.

### The Agent Card

Every A2A agent also serves a metadata document — the **agent card**:

```
GET /.well-known/agent-card.json

{
  "name": "weather-agent",
  "description": "Live weather agent backed by Open-Meteo API.",
  "url": "http://127.0.0.1:8112",
  "skills": [
    {"id": "get_current_weather", "name": "Get Current Weather", ...}
  ],
  "capabilities": {"streaming": false}
}
```

This is how agents **discover each other** — they fetch the card to learn what the other agent can do. It's like a business card for an AI agent.

---

## 7. How Agent Communication Works

Let's trace exactly what happens when the coordinator calls the weather agent.

### Step 1: coordinator calls `call_agent_via_a2a()`

```python
# coordinator_agent.py — weather_node
async def weather_node(state):
    city = state["route"]["weather_city"]   # e.g. "Mumbai"

    payload = await call_agent_via_a2a(
        agent_name="weather-agent",
        base_url="http://127.0.0.1:8112",
        text=f"Get current weather for {city}.",
        parameters={"city": city},
    )

    return {"weather_payload": payload}
```

### Step 2: `call_agent_via_a2a()` uses `A2AClient`

```python
async def call_agent_via_a2a(*, base_url, text, parameters, ...):
    client = A2AClient(base_url, timeout=30.0)

    # Send the message → returns Task with state="submitted"
    initial_task = await client.send_message(text, parameters=parameters)

    # Poll until done
    final_task, polls = await client.wait_for_task(initial_task.id)

    # Extract the data payload from the artifacts
    payload = extract_task_payload(final_task)
    return payload
```

### Step 3: Weather agent receives the A2A request

The `POST /a2a` endpoint in weather agent's server receives:
```json
{
  "method": "message/send",
  "params": {
    "message": {
      "parts": [
        {"kind": "text", "text": "Get current weather for Mumbai."},
        {"kind": "data", "data": {"city": "Mumbai"}}
      ]
    }
  }
}
```

It extracts:
- `text` = `"Get current weather for Mumbai."`
- `arguments` = `{"city": "Mumbai"}`

### Step 4: weather agent runs the MCP tool in the background

```python
async def run_task():
    task.status = TaskStatus(state=WORKING)

    # This calls the @mcp.tool registered function
    payload = await execute(text, arguments)
    # execute = weather agent's execute_a2a_message function
    # which calls: run_local_mcp_tool(mcp, "get_current_weather", {"city": "Mumbai"})
    # which calls: the actual get_current_weather() function you decorated with @mcp.tool

    task.artifacts = [Artifact(name="result", parts=[
        {"kind": "text", "text": "Weather in Mumbai: 28°C"},
        {"kind": "data", "data": {"agent": "weather-agent", "weather": {...}}}
    ])]
    task.status = TaskStatus(state=COMPLETED)
```

### Step 5: coordinator extracts the result

```python
def extract_task_payload(task):
    if task.status.state != TaskState.COMPLETED:
        raise HTTPException(502, f"Task failed: {task.status.lastError}")

    for artifact in task.artifacts:
        for part in artifact.parts:
            if part.get("kind") == "data":
                return part["data"]   # {"agent": "weather-agent", "weather": {...}}
```

### The complete communication diagram

```
Coordinator                          Weather Agent
    │                                      │
    │  POST /a2a (message/send)            │
    │ ────────────────────────────────────► │ creates Task{state: submitted}
    │ ◄──────────────────────────────────── │ asyncio.create_task(run_task()) ─► [background]
    │  {task_id: "t1", state: "submitted"}  │                                         │
    │                                       │                                   awaits sleep(0.8)
    │  POST /a2a (tasks/get, id=t1)         │                                         │
    │ ────────────────────────────────────► │                                   fetch_weather()
    │ ◄──────────────────────────────────── │                                         │
    │  {state: "working"}                   │                                         │
    │  (wait 400ms)                         │                                   sets COMPLETED
    │                                       │
    │  POST /a2a (tasks/get, id=t1)         │
    │ ────────────────────────────────────► │
    │ ◄──────────────────────────────────── │
    │  {state: "completed",                 │
    │   artifacts: [{data: {weather:...}}]} │
    │                                       │
    │  extracts weather data                │
    │  passes to packing node               │
```

---

## 8. The Full Request Flow

Let's trace a complete request end-to-end.

**Input:** `curl -X POST /chat -d '{"message":"What should I wear in Mumbai?"}'`

```
1. FastAPI receives POST /chat
   └── coordinator_agent.py: chat() function
       └── starts LangGraph graph with initial state:
           {user_message: "What should I wear in Mumbai?",
            trace_id: "uuid-abc"}

2. LangGraph runs: route_node
   └── calls Azure OpenAI LLM with the user message
   └── LLM returns JSON:
       {"agent_sequence": ["weather-agent", "packing-agent", "assistant-agent"],
        "weather_city": "Mumbai",
        "activity": "general outing"}
   └── state now has: route = {above dict}

3. LangGraph runs: next_after_route()
   └── "weather-agent" is in sequence → returns "weather"
   └── LangGraph goes to weather_node

4. LangGraph runs: weather_node
   └── calls call_agent_via_a2a() → A2AClient → POST /a2a to :8112
   └── weather agent calls get_current_weather() MCP tool
   └── MCP tool calls Open-Meteo API → gets real weather data
   └── returns: {temperature_c: 28.7, humidity: 83%, condition: "Mainly clear"}
   └── state now has: weather_payload = {above dict}

5. LangGraph runs: next_after_weather()
   └── "packing-agent" is in sequence → returns "packing"
   └── LangGraph goes to packing_node

6. LangGraph runs: packing_node
   └── calls call_agent_via_a2a() → A2AClient → POST /a2a to :8113
   └── packing agent receives weather_payload + activity
   └── runs build_packing_advice() (pure Python logic, no LLM)
   └── returns: {clothing: ["t-shirt", "shorts"], extras: ["water bottle"]}
   └── state now has: packing_payload = {above dict}

7. LangGraph runs: next_after_packing()
   └── "assistant-agent" is in sequence → returns "assistant"
   └── LangGraph goes to assistant_node

8. LangGraph runs: assistant_node
   └── calls call_agent_via_a2a() → A2AClient → POST /a2a to :8111
   └── assistant agent receives: user_message + weather_payload + packing_payload
   └── calls Azure OpenAI LLM with all this context
   └── LLM writes a nice natural-language answer
   └── state now has: assistant_payload = {message: "In Mumbai today..."}

9. LangGraph runs: finalize_node
   └── picks assistant_payload (highest priority)
   └── state now has: final_answer = "In Mumbai today, it's 28.7°C..."

10. chat() returns the final JSON response to curl:
    {
      "answer": "In Mumbai today, it's 28.7°C...",
      "weather": {temperature_c: 28.7, ...},
      "packing": {clothing_items: [...], ...},
      "route": {agent_sequence: [...]}
    }
```

Total time: ~5–8 seconds (LLM routing + weather API + LLM synthesis + asyncio.sleep delays).

---

## 9. The Common Module

`common/` is shared code used by all agents. Here's what each file does:

### `common/config.py` — Settings

```python
@dataclass(frozen=True)
class Settings:
    azure_openai_base_url: str = os.getenv("AZURE_OPENAI_BASE_URL", "")
    weather_agent_url: str = os.getenv("WEATHER_AGENT_URL", "http://127.0.0.1:8112")
    packing_agent_url: str = os.getenv("PACKING_AGENT_URL", "http://127.0.0.1:8113")
    ...

settings = Settings()   # singleton, imported by other files
```

All configuration comes from **environment variables** (set in `.env`). This means you can change which URL the coordinator calls by just changing `.env` — no code changes needed. This is the standard [12-factor app](https://12factor.net/) pattern.

`load_local_env()` reads the `.env` file and injects the values into `os.environ` before `Settings` is created.

### `common/a2a.py` — Data models + A2AClient

Contains:
- **Pydantic models**: `Task`, `TaskStatus`, `Artifact`, `A2AMessage`, `AgentCard`
- **`A2AClient`**: sends messages and polls for results
- **Helper functions**: extract text/parameters from messages

### `common/mcp.py` — The MCP server

Contains:
- **`McpServer`**: registers tools (`@mcp.tool` decorator) and dispatches calls
- **`McpToolResult`**: the return type for tool functions
- The `/mcp` HTTP endpoint (mounted via `mcp.mount(app)`)

### `common/worker_runtime.py` — Worker plumbing

The `mount_worker_protocols()` function adds 3 things to any FastAPI app:
1. `GET /.well-known/agent-card.json` — the agent's "business card"
2. `POST /a2a` — receives tasks, runs them in background, stores results
3. `POST /mcp` — the MCP endpoint (via `mcp.mount(app)`)

`run_local_mcp_tool()` is a convenience function to call an MCP tool directly from Python (without going through HTTP):
```python
# Instead of: POST /mcp → JSON-RPC → tool function
# Just do:
result = await run_local_mcp_tool(mcp, "get_current_weather", {"city": "Mumbai"})
```

### `common/tracing.py` — The trace store

Records every event during a request (routing decisions, A2A calls, results) in memory. You can view these with `GET /traces/{trace_id}` or get a human-readable story with `GET /story/{trace_id}`.

### `common/llm.py` — Azure OpenAI wrapper

A thin wrapper around the OpenAI Python SDK that connects to Azure OpenAI. Used only by:
- `coordinator_agent.py` — for routing decisions
- `assistant_agent.py` — for generating the final answer

---

## 10. Mental Model Summary

### The stack in one diagram

```
┌─────────────────────────────────────────────────────┐
│                   USER / curl                        │
└───────────────────────┬─────────────────────────────┘
                        │ POST /chat
                        ▼
┌─────────────────────────────────────────────────────┐
│              COORDINATOR AGENT (FastAPI)             │
│                                                      │
│  ┌──────────────────────────────────────────────┐    │
│  │            LANGGRAPH WORKFLOW                │    │
│  │                                              │    │
│  │  route → weather → packing → assistant →    │    │
│  │  finalize                                    │    │
│  └──────────────────────────────────────────────┘    │
│                        │                             │
│            A2AClient.send_message()                  │
└────────────────────────┼─────────────────────────────┘
                         │ POST /a2a (JSON-RPC)
          ┌──────────────┼───────────────────┐
          ▼              ▼                   ▼
┌──────────────┐ ┌──────────────┐ ┌──────────────────┐
│ WEATHER AGENT│ │PACKING AGENT │ │ ASSISTANT AGENT  │
│  (FastAPI)   │ │  (FastAPI)   │ │   (FastAPI)      │
│              │ │              │ │                  │
│ /a2a endpoint│ │ /a2a endpoint│ │  /a2a endpoint   │
│ runs task in │ │ runs task in │ │  runs task in    │
│ background   │ │ background   │ │  background      │
│              │ │              │ │                  │
│  MCP tool:   │ │  MCP tool:   │ │  MCP tool:       │
│  get_weather │ │  rec_packing │ │  answer_request  │
└──────┬───────┘ └──────────────┘ └────────┬─────────┘
       │                                   │
       ▼                                   ▼
Open-Meteo API                      Azure OpenAI
(free, no key)                      (needs API key)
```

### The three protocols and when each is used

| Protocol | What it does | Where in this project |
|---|---|---|
| **HTTP / FastAPI** | Handles incoming web requests | Every `@app.get()` and `@app.post()` |
| **MCP** | Advertises and calls tools within/across processes | `/mcp` endpoint, `@mcp.tool` decorator |
| **A2A** | Async task queue between agents | `/a2a` endpoint, `A2AClient` |

### The key insight — the restaurant analogy

The system is like a **restaurant**:
- **LangGraph** = the head chef deciding which station prepares what
- **Coordinator** = the manager taking your order and coordinating the kitchen
- **A2A** = the waiter carrying orders back and forth between stations
- **MCP** = the recipe card that tells each station exactly what it can make and what ingredients it needs
- **FastAPI** = the kitchen infrastructure (ovens, counters) everything runs on

### Checklist: what to look at in each file

| File | Look for |
|---|---|
| `coordinator_agent.py` | `StateGraph`, `add_node`, `add_conditional_edges`, `call_agent_via_a2a` |
| `weather_agent.py` | `@mcp.tool`, `fetch_weather`, `execute_a2a_message`, `mount_worker_protocols` |
| `packing_agent.py` | `@mcp.tool`, `build_packing_advice` (pure logic), `execute_a2a_message` |
| `assistant_agent.py` | `@mcp.tool`, `generate_text` (LLM call), `execute_a2a_message` |
| `common/a2a.py` | `Task`, `TaskStatus`, `A2AClient.send_message`, `wait_for_task` |
| `common/mcp.py` | `McpServer.tool` (decorator), `McpServer.call_tool`, `McpToolResult` |
| `common/worker_runtime.py` | `mount_worker_protocols`, the `/a2a` endpoint, `run_task()` background coroutine |
| `common/config.py` | `Settings`, `load_local_env` |

---

## 11. Quick Reference: Key Terms

| Term | Simple definition |
|---|---|
| **Agent** | A Python program that listens for tasks on an HTTP port and does one thing (weather, packing, etc.) |
| **Coordinator** | The agent that receives user input, decides which other agents to call, and combines results |
| **FastAPI** | Library that makes it easy to create HTTP endpoints in Python |
| **Uvicorn** | The web server that runs FastAPI apps |
| **Pydantic** | Library that validates and structures data (like TypeScript types for Python) |
| **LangGraph** | Library for building step-by-step workflows where each step can branch based on results |
| **State** | The shared dictionary that LangGraph passes from node to node |
| **Node** | A single step in a LangGraph workflow (a Python function) |
| **Conditional Edge** | A branching path in LangGraph that chooses the next node based on a function's return value |
| **MCP** | A protocol for advertising what tools an agent has and calling them via JSON-RPC over HTTP |
| **A2A** | A protocol for sending tasks between agents asynchronously and polling for results |
| **JSON-RPC** | A standard message format: `{method, params, id}` for requests, `{result, error, id}` for responses |
| **asyncio** | Python's standard library for writing non-blocking, concurrent code |
| **`async/await`** | Keywords that let Python do other work while waiting for a slow operation (network, file I/O) |
| **`.env`** | A file with `KEY=VALUE` pairs that sets environment variables for local development |
| **Artifact** | The output of a completed A2A task — contains both text and structured data |
| **Agent Card** | A JSON document at `/.well-known/agent-card.json` that describes what an agent can do |
| **Trace** | A log of every event in a single request flow, viewable at `/traces/{trace_id}` |
