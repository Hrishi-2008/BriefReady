# BriefReady Setup, Operations & Troubleshooting Guide

> **Deployed Backend API (Render):** `https://briefready-7sy6.onrender.com` (health: `/health`, docs: `/docs`).
> Set `VITE_API_BASE_URL=http://127.0.0.1:8000` in `.env` when testing against a local backend server.

## 1. Local Environment Setup

### Backend (`backend/`)
- Requires **Python 3.12.x** and **uv 0.12+**.
- On Windows, always use `python` or `uv run python` (never `python3`, which triggers the Microsoft Store alias stub).

```powershell
cd backend
uv sync --frozen --dev
```

Installed runtime baseline (`backend/uv.lock`):
- `fastapi`, `uvicorn[standard]`, `pydantic`, `pydantic-settings`, `httpx`
- `spacy==3.8.21` + `en-core-web-sm==3.8.0` (wheel URL pinned in `pyproject.toml`)
- `dateparser==1.5.1`, `rapidfuzz==4.0.1`, `pyyaml==6.0.5`

Start server:
```powershell
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Stop server: `Ctrl+C`.

### Frontend (`frontend/`)
- Requires **Node.js 24.x LTS** and **npm 11+**.

```powershell
cd frontend
npm ci
npm run dev
```

For production static build check:
```powershell
npm run build
npm run preview -- --host 127.0.0.1 --port 4173
```

### Playwright E2E Browser Setup
Playwright test specs are included in `frontend/tests/e2e/`. Install Chromium binaries once before executing live E2E runs:
```powershell
cd frontend
npx playwright install chromium
npx playwright test
```

---

## 2. Docker Compose Setup

```powershell
docker compose config
docker compose up --build
```

- Frontend listens on `http://127.0.0.1:5173` (unprivileged Nginx on container port `8080`).
- Backend listens on `http://127.0.0.1:8000` (non-root `appuser`, read-only filesystem, `/tmp` tmpfs).
- `ollama` is under the optional `ollama` profile with **no host port mapping** (internal Docker network only).
  - Note: `OllamaConfig` strictly accepts loopback or RFC1918 private IPs (not arbitrary hostnames) to prevent accidental cloud routing. When enabling `ENABLE_LOCAL_LLM=true` inside Compose, set `OLLAMA_BASE_URL` to the private container IP on `briefready_internal` (or bind Ollama on loopback in host mode).

Stop containers:
```powershell
docker compose down
```

---

## 3. Optional Local Ollama Setup (Not Required)

See [model-runtime.md](model-runtime.md) for the hardware audit (RTX 4050 6 GB VRAM, 3.39 GB free RAM at Stage 09 check) and licence verification checklist. BriefReady operates deterministically with `ENABLE_LOCAL_LLM=false`.

---

## 4. Data Handling & Ephemeral Processing

- Requests are processed **strictly in memory** for the lifetime of one `POST /api/v1/reviews` request.
- No database or disk cache stores pasted requests.
- Browser-side working edits and undo history live solely in React state and clear on **Reset** or tab refresh.
- Logs emit correlation IDs, stage timings, counts, and stable rule/error codes only — never raw request text, prompts, or secrets.

---

## 5. Troubleshooting

| Symptom | Cause / Fix |
|---|---|
| `python3` opens Microsoft Store | Use `python` or `uv run python` on Windows. |
| `SpacyModelNotFoundError` | Run `uv sync --frozen --dev` inside `backend/`. |
| Frontend cannot reach API | Confirm backend is running on `127.0.0.1:8000` and `ALLOWED_ORIGINS` includes the frontend origin. |
| `413 payload_too_large` | Request exceeded `MAX_BODY_BYTES` (128 KiB) or `MAX_REQUEST_CHARS` (20,000). |
| `400 privacy_blocked` | Secret-like token detected; redact credentials and resubmit. |
| `429 rate_limited` | Concurrent review cap (`MAX_CONCURRENT_REVIEWS`, default 4) reached; retry shortly. |
| `privacy_scan_unavailable` notice | Expected until Presidio is verified and installed; basic secret-pattern guard still ran. |
