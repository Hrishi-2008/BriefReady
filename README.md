# BriefReady

A deterministic-first, evidence-linked requirement-clarification website that turns **one pasted client project request** into:

1. An **editable draft project brief** separating confirmed requirements from inferred assumptions, client responsibilities, explicit exclusions, and open decisions (`Missing` vs `Unclear`).
2. A **builder-only deliverables checklist** (current, unconditional, builder-owned confirmed tasks only).
3. **Prioritised clarification questions** (blocking conflicts first, up to 3 surfaced immediately, 0 allowed).

BriefReady runs **100% deterministically** with zero database, zero cloud LLM APIs, and zero external integrations.

## Architecture

```text
Browser Workspace (React + TS + Vite)
  │  POST /api/v1/reviews (strict JSON, revision_id)
  ▼
FastAPI Review API (CORS, byte/char caps, security headers, correlation ID)
  │  Privacy Scan Adapter (secret-pattern block; truthful Presidio status)
  ▼
Single-Pass spaCy Parse (en_core_web_sm) + Unicode SourceIndex
  ▼
Deterministic Extractors (actors/actions, Decimal amounts, dates, intent/scope)
  ▼
Requirement Intelligence (normalization, RapidFuzz duplicates, conflicts, YAML checklists)
  ▼
Claim-Level Decision Router (rules first; optional NLI / host-only Ollama)
  ▼
Independent Evidence Verification Gate (100% confirmed evidence coverage)
  ▼
Deterministic Brief, Deliverables Checklist & Ranked Questions Assembler
```

See [ARCHITECTURE.md](ARCHITECTURE.md), [docs/api-contract.md](docs/api-contract.md), [docs/evaluation-report.md](docs/evaluation-report.md), [docs/security-privacy.md](docs/security-privacy.md), [docs/known-limitations.md](docs/known-limitations.md), and [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md).

## Live Deployment

- **Backend API (Render):** https://briefready-7sy6.onrender.com
- **Health Check:** https://briefready-7sy6.onrender.com/health
- **API Docs (Swagger UI):** https://briefready-7sy6.onrender.com/docs

## Quickstart (Local Development)

### Prerequisites
- **Python:** `3.12.x` (use `python` or `uv`, **not** `python3` on Windows where it resolves to the Store stub)
- **uv:** `0.12+`
- **Node.js:** `24.x` LTS (`npm 11+`)

```powershell
# 1. Copy example env file (never commit .env)
Copy-Item .env.example .env

# 2. Start Backend (Terminal 1)
cd backend
uv sync --frozen --dev
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000

# 3. Start Frontend (Terminal 2)
cd frontend
npm ci
npm run dev
```

Open `http://127.0.0.1:5173`, click **Load sample**, and click **Analyze request**.

## Docker Compose (Optional Local Deployment)

```powershell
docker compose up --build

# Optional local Ollama profile (never required for core functionality):
docker compose --profile ollama up --build
```

> See [docs/setup.md](docs/setup.md) for troubleshooting, optional Ollama configuration, and full test commands.

## Tests & Quality Gates

```powershell
# Backend
cd backend
uv run ruff format --check .
uv run ruff check .
uv run python -m pytest -q
uv run python -m app.evaluation.runner

# Frontend
cd frontend
npm run lint
npm run format:check
npm run test -- --run
npm run build
```

## Repeatable Demo

See [docs/demo-script.md](docs/demo-script.md) for the verified Appendix B walkthrough.
