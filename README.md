# Night Watch

A real-time banking fraud decision service for **BYTE CITY AI Hackathon — RUET CSE Fest 2K27**.

The service reads the rules the bank's risk desk speaks in plain English, compiles them into
exact rule structures, and decides every event of a simulated night in order: money in,
money out, holds, freezes, and the analysts' verdicts.

## Non-negotiable engineering rules

- Treat the official Problem Statement and Rule Language as the source of truth.
- Do not invent fraud heuristics, keywords, feature windows, or event semantics.
- Isolate all night state by `session_id`.
- Process events by `seq`, not by `received_at`.
- Make duplicate replay, sequence advancement, stored responses, and money effects deterministic.
- Keep event history independent of the active ruleset so a later `RULES_UPDATE` can read earlier history.
- Never let two concurrent requests overspend the same account.
- Keep original files in `problem_set/` unchanged.

## Stack

- Python 3.12+ (use a supported interpreter available on the deployment platform)
- FastAPI + Uvicorn
- Pydantic for request/data validation
- Pytest + HTTPX for tests

Use the standard library for core rule evaluation and feature calculations unless a dependency has a clear benefit.

## Setup

```bash
python3 --version
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -e ".[dev]"
```

## Running the tests

```bash
pytest -q
ruff check .
```

## Running the API

For development, with the reload watcher:

```bash
uvicorn night_watch.main:app --reload --host 127.0.0.1 --port 8000
```

## Deployment

The service is a **single process with a single worker**. It keeps all night state in memory,
so a second worker would give a different answer. Deploy it as one process behind whatever
HTTPS host the platform provides, and point the health check at `GET /health`.

```bash
uvicorn night_watch.main:app --host 0.0.0.0 --port 8000 --workers 1
```

Check that it is up:

```bash
curl -i http://127.0.0.1:8000/health
```

Expected body:

```json
{"status":"ok"}
```

The platform must terminate TLS in front of this process and forward to port 8000. There is no
database, no cache, and no external service: the service reads nothing but the events it is
given.

## Repository workflow

Work on feature branches. Do not commit directly to `main`.

```bash
git switch main
git pull --ff-only origin main
git switch -c feature/<short-name>
# implement and test
git add .
git commit -m "feat: <short description>"
git push -u origin feature/<short-name>
```

Open a pull request and review it before merging.

## Repository layout

```text
.
├── AGENTS.md
├── README.md
├── pyproject.toml
├── docs/
├── problem_set/                 # official inputs; preserve unchanged
├── src/night_watch/
│   ├── api/
│   ├── domain/
│   ├── engine/
│   ├── state/
│   └── main.py
└── tests/
```

See `docs/architecture.md`, `docs/api-contract.md`, and `docs/development-workflow.md` before implementing features.
