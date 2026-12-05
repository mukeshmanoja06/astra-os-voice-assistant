# ASTRA OS

ASTRA OS is a voice-first executive assistant demo built with FastAPI. It coordinates conversational agents, appointment workflows, verification and recovery, role-based access, memory, and a self-improvement workflow that requires operator approval.

## Highlights

- Live chat and voice interface with speech input/output adapters
- Appointment booking, rescheduling, cancellation, and verification flows
- Agent orchestration, MCP tool integration, and knowledge-base lookup
- Role-based access control, session ownership, and customer data isolation
- Cognitive state, memory graph, and latency/cost observability panels
- Operator-reviewed improvement proposals with rollback support

## Demo

Watch the [ASTRA appointment scheduling demo](Visuals/Executive%20Health%20Checkup%20Scheduling%20Confirmation%20and%20Options.mp4).

## Run locally

Requires Python 3.12.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

Open [http://localhost:8000](http://localhost:8000), then create an account in the sign-in dialog. The app creates its SQLite database on first startup and works without external provider keys.

To provision optional operator or administrator accounts, copy `.env.example` to `.env`, set the corresponding email and password values, and start Uvicorn with:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000 --env-file .env
```

Set a unique `ASTRA_AUTH_SECRET` for deployments. If it is unset, a random process-local key is generated; existing sessions will not survive an application restart.

## Run with Docker

```powershell
docker compose up --build
```

Open [http://localhost:8000](http://localhost:8000). Docker Compose reads optional settings from `.env`. Stop the service with `docker compose down`. The SQLite database persists in the `astra-data` volume.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

The tests cover authentication and authorization, session isolation, appointment scenarios, MCP synchronization, observability, and the self-improvement approval and rollback flow.

## Project structure

- `app/agents/` — specialized conversational and task agents
- `app/cognitive_engine/` — intent, confidence, frustration, and goal tracking
- `app/orchestration/` — request routing and agent coordination
- `app/memory/` — working, episodic, and semantic memory
- `app/tools/` — database, booking, knowledge-base, and MCP tools
- `app/voice/` — speech-to-text, text-to-speech, and voice pipeline adapters
- `app/web/` — browser-based console
- `docs/architecture.md` — architecture notes

Demo customer records use synthetic values. Local `.env` files, virtual environments, caches, and SQLite databases are excluded from Git.
