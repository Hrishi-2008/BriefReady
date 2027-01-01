# BriefReady

A deterministic-first, evidence-linked project brief generator that turns one pasted client request into an editable draft brief, a builder deliverables checklist, and prioritised clarification questions — without presenting assumptions as facts.

See [ARCHITECTURE.md](ARCHITECTURE.md) for the authoritative system contract and [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) for the current build stage.

## Prerequisites

- **Python:** `3.12.x` (use `python` or `uv`, **not** `python3` on Windows where it resolves to the Microsoft Store stub)
- **uv:** `0.12+` (used to manage the backend virtual environment and `backend/uv.lock`)
- **Node.js:** `24.x` LTS (with `npm 11+`)

> No database, cloud LLM API, vector DB, or model weights are required for the Stage 02 baseline.

## Environment Setup

Copy the example environment file before running locally (never commit `.env`):

```powershell
Copy-Item .env.example .env
```

## Backend Setup & Checks (`backend/`)

```powershell
cd backend
uv sync --frozen --dev

# Run tests
uv run python -m pytest

# Lint and format checks
uv run ruff check .
uv run ruff format --check .

# Start development server
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Health check endpoint:

```powershell
curl http://127.0.0.1:8000/health
```

## Frontend Setup & Checks (`frontend/`)

```powershell
cd frontend
npm ci

# Lint, format check, unit tests, and production build
npm run lint
npm run format:check
npm run test -- --run
npm run build

# Start development server
npm run dev
```

Playwright end-to-end test runner is configured (`npm run test:e2e`). Install browser binaries only when running E2E specs:

```powershell
npx playwright install chromium
```

## Current Status

- **Stage 01:** Repository reconnaissance and architecture contract (`PASS`)
- **Stage 02:** Project scaffold, lockfiles, `/health` skeleton, lint/test setup (`PASS`)
- Product/NLP features start in Stage 03+.
