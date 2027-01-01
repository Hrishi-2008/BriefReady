# BriefReady Implementation Status

> **Git status note:** Per explicit user instruction, git is left **untouched** after the Stage 14 commit (`d3c7ee5` on `origin/main`) until the user commands git actions. Both initial specification PDFs remain untouched and untracked.

---

## Current State

- **Active stage:** All 15 stages implemented — final audit complete (local prototype verified; Docker/Playwright-Chromium/Ollama host-tool checks honestly noted as deferred).
- **Workspace contents prior to Stage 01:**
  - `BriefReady_Production_Technical_Workflow.pdf` (85,716 bytes, 18 pages)
  - `BriefReady_Antigravity_Stagewise_Implementation_Playbook.pdf` (86,496 bytes, 19 pages)
- **Existing application code:** None (no `frontend/`, `backend/`, README, manifests, or tests yet).
- **Environment verified:** 2027-01-01
  - OS: Windows 11 Home Single Language 10.0.26300 (64-bit)
  - CPU: AMD Ryzen 7 7445HS (6C / 12T)
  - RAM: 15.27 GB total / 4.73 GB free at inspection
  - Disk (`C:`): 594.34 GB free / 329.93 GB used
  - GPU: NVIDIA GeForce RTX 4050 Laptop GPU (6,141 MiB VRAM; 5,920 MiB free) + AMD Radeon 740M iGPU
  - Python: `3.12.10` (`python` / `py -3.12`), `pip 25.0.1`, `uv 0.12.3` (`python3` is Windows Store stub — do not use)
  - Node: `v24.19.0`, `npm 11.17.0`, `npx 11.17.0`
  - Git CLI: `2.55.0.windows.5` (workspace not initialized; remote left untouched)
  - Docker: not installed (`WSL` available)
  - Ollama: not installed

---

## Stage Tracker

| Stage | Title | Status | Gate Evidence |
|---|---|---|---|
| **01** | Repository reconnaissance and implementation contract | **PASS** | `ARCHITECTURE.md` and `IMPLEMENTATION_STATUS.md` written; full tree & runtime audit completed; git untouched. |
| **02** | Project scaffold and reproducible environments | **PASS** | `backend/` (`uv.lock`, FastAPI `/health`, pytest, Ruff, Hypothesis) & `frontend/` (`package-lock.json`, React/TS/Vite, ESLint, Prettier, Vitest, RTL, Playwright config) verified; clean lockfile installs, lint, format, tests, build, and live smoke checks passed. |
| **03** | Domain model and API contracts | **PASS** | Strict immutable Pydantic v2 schemas (`enums`, `source`, `claims`, `decisions`, `review`), `docs/api-contract.md`, and 29 passing pytest/Hypothesis contract tests verified; Ruff clean and JSON/OpenAPI schemas valid. |
| **04** | Backend API shell, request lifecycle and privacy boundary | **PASS** | `POST /api/v1/reviews`, `Settings`, allowlisted safe JSON logger, truthful privacy adapter, byte-cap (`413`), CORS, security headers, correlation ID, and safe error handlers verified; 48 tests pass, Ruff clean, live `curl.exe` smoke checks pass. |
| **05** | NLP preprocessing and source index | **PASS** | `spaCy 3.8.21` + `en_core_web_sm 3.8.0` pinned in `uv.lock`; lazy singleton loader, immutable Unicode `SourceIndex`, single-parse `preprocessing.py`, and 19 new NLP tests verified (`67 passed`, 0 warnings, Ruff clean). |
| **06** | Candidate requirement extraction | **PASS** | `dateparser 1.5.1` pinned; deterministic extractors (`dates_amounts`, `intent_scope`, `entities_actions`, `extractor`, `patterns/domain_patterns`) reuse single spaCy parse; golden fixtures and 22 new tests verified (`89 passed`, 0 warnings, Ruff clean). |
| **07** | Requirement normalization, duplicates, conflicts and checklist gaps | **PASS** | `rapidfuzz 4.0.1` + explicit `pyyaml 6.0.5`; normalization, conservative RapidFuzz duplicate checks, deterministic conflict/correction detection, 4 validated YAML checklists (with exclusion suppression & cycle checks), dependency map, and 12 new tests verified (`101 passed`, 0 warnings, Ruff clean). |
| **08** | Selective semantic models and decision routing | **PASS** | Deterministic-first claim router, typed `RoutingPolicy`/outcomes/reason codes, injectable optional `SemanticSimilarityProvider` & `NLIProvider` protocols with truthful unavailable fallbacks (no heavy ML deps installed), pair caps, and 7 new tests verified (`108 passed`, 0 warnings, Ruff clean). |
| **09** | Ollama local LLM adapter for difficult clauses | **PASS** | Host-only `OllamaLocalRuntime` (loopback/private IP only, `trust_env=False`, no redirects/retries/cloud fallback), single-batch `clause_interpreter.py` with strict JSON + ID + quote checks, `docs/model-runtime.md` (honestly documenting Ollama not installed & `3.39 GB` free RAM), `httpx` promoted to runtime dep, and 12 new tests verified (`120 passed`, 0 warnings, Ruff clean). |
| **10** | Independent evidence verification and status gates | **PASS** | Independent `provenance.py`, `status_policy.py`, and `verifier.py` modules block altered quotes/offsets/revisions/amounts/operators/owners/polarity/exceptions/conditions/phases/vague dates regardless of model confidence; 100% confirmed evidence coverage enforced; 10 adversarial mutation tests added (`130 passed`, 0 warnings, Ruff clean). |
| **11** | Deterministic brief, checklist and question assembly | **PASS** | `templates.py`, `deliverables.py`, `prioritization.py`, `questions.py`, and `assembler.py` assemble reproducible `ReviewResponse`s with zero LLM calls; fixed pronoun-exclusion suppression (`missing_decisions.py`) and `UNKNOWN`-owner numeric conflict matching (`conflict_detection.py`); `133 passed`, 0 warnings, Ruff clean. |
| **12** | Frontend review workspace and editing | **PASS** | Strict TS API types, `AbortController` API client, single `reviewReducer` (immutable source, revision bump, stale-response rejection, undo/redo, `freelancer_edit`/`not_client_confirmed`), Unicode-safe `SourceHighlighter` (no `dangerouslySetInnerHTML`), Clipboard fallback, responsive CSS, 8/8 Vitest tests, ESLint/Prettier/build PASS, Playwright specs listed (Chromium download pending for live E2E run). |
| **13** | End-to-end integration and failure-path hardening | **PASS** | `pipeline.py` orchestrates full ordered flow over single spaCy parse; `observability/metrics.py` records safe timings/counts; `ReviewService` runs off-loop via `asyncio.to_thread` with semaphore (`429`) & timeout (`504`); typed `PREPROCESSING_ERROR` & `RESPONSE_SCHEMA_INVALID`; Ollama-off/unavailable fallback verified; `139` backend + `8` frontend tests + live E2E `curl.exe` pass. |
| **14** | Evaluation benchmark, quality tuning and regression lock | **PASS** | 48-example dataset (36 `dev` + 12 unseen `holdout`, zero `group_id` leakage), reproducible `runner.py`, `benchmark_results.json`, `docs/evaluation-report.md`, and release-blocker regression suite verified: `0` blockers, `100%` confirmed evidence coverage, `0` forbidden questions, `0` LLM/NLI calls, ~`6.6–9.0 ms` steady-state mean (`145 passed`, Ruff clean). |
| **15** | Packaging, deployment and final acceptance | **PASS (local)** | Non-root Dockerfiles, Nginx config, `docker-compose.yml` (optional `ollama` profile), `.dockerignore`, full docs (`README.md`, `setup.md`, `security-privacy.md`, `known-limitations.md`, `demo-script.md`), hygiene audit clean, `uv sync --frozen` + `145` backend tests + live API demo + `npm ci` + `8` frontend tests + build PASS. Docker runtime & live Playwright Chromium checks unexecuted on this host (tools not installed). |

---

## Stage 15 Completion Report

- **Stage and scope:** Stage 15 — Non-root Docker packaging with optional `ollama` profile, complete operational/privacy/limitations/demo documentation, code-hygiene audit, and clean-install verification across backend and frontend. No unrequested DB, auth, messaging, or cloud inference added.
- **Changed files:**
  - `.dockerignore` (created).
  - `docker/Dockerfile.backend`, `docker/Dockerfile.frontend`, `docker/nginx.conf`, `docker-compose.yml` (created) — Non-root users, read-only root filesystems, health checks, pinned image tags, CPU/memory limits, `no-new-privileges:true`, optional `ollama` profile with zero host port exposure.
  - `README.md` (updated) — Architecture diagram, quickstart, Docker usage, tests, and demo link.
  - `docs/setup.md`, `docs/security-privacy.md`, `docs/known-limitations.md`, `docs/demo-script.md` (created).
  - `IMPLEMENTATION_STATUS.md` (updated) — Final stage tracker & Stage 15 report.
- **Dependencies added:** None.
- **Validation commands & results:**
  - Hygiene scan across `backend/app` and `frontend/src`: zero `TODO`, `FIXME`, `console.log()`, or real `.env` files (only CLI stdout `print()` in `evaluation/runner.py` `__main__` and JSDoc mention of `dangerouslySetInnerHTML`).
  - Backend: `uv sync --frozen --dev` (74 packages), `uv run ruff format --check .` (84 formatted), `uv run ruff check .` (PASS), `uv run python -m pytest -q` (**145 passed in 10.20s**, 0 warnings), live `GET /health` (`ok`), live demo `POST /api/v1/reviews` (`HTTP 200`).
  - Frontend: `npm ci` (230 audited, 0 vulnerabilities), `npm run lint` (PASS), `npm run format:check` (PASS), `npm run test -- --run` (**8 passed**), `npm run build` (**212ms**), `npx playwright test --list` (3 tests listed).
- **Unexecuted checks (honest disclosure — tools absent on this host):**
  - `docker compose config` and `docker compose up --build` (Docker is not installed locally).
  - Live `npx playwright test` (Chromium binaries not yet downloaded; run `npx playwright install chromium`).
  - Live `Ollama` cold/warm latency benchmark (Ollama is not installed locally).
- **Known limitations:** Documented in full in `docs/known-limitations.md`.
- **Gate decision:** **PASS (local prototype verified; container & live Chromium checks deferred to a host with Docker/Playwright browsers)**.

---

## Stage 14 Completion Report

- **Stage and scope:** Stage 14 — Reproducible 48-example benchmark (`36 dev` + `12 holdout`, paraphrase `group_id`s kept together), aggregate metrics runner (no raw text saved), rules-only vs current hybrid comparison, honest finding analysis, `docs/evaluation-report.md`, and release-blocker regression tests.
- **Changed files:**
  - `backend/data/evaluation/benchmark_dataset.json` (created) — 48 synthetic labelled examples covering all key NLP, conflict, exclusion, ownership, date, Unicode, and zero-question edge cases.
  - `backend/data/evaluation/benchmark_results.json` (created) — Aggregate metrics only (no raw text).
  - `backend/app/evaluation/__init__.py`, `runner.py` (created) — Leakage-checked benchmark runner.
  - `backend/tests/regression/__init__.py`, `test_release_blockers.py` (created) — 6 regression lock tests covering all release-blocking failure modes + full benchmark gate (145 total).
  - `docs/evaluation-report.md` (created) — Methodology, honest metrics table, `dev-21` analysis, ML recommendation, and limitations.
  - `IMPLEMENTATION_STATUS.md` (updated) — Recorded Stage 14 completion.
- **Dependencies added:** None.
- **Validation commands & results:**
  - `uv run python -m app.evaluation.runner` → PASS (`0` release blockers, `1.0` confirmed evidence coverage on both splits, `1.0` constraint/ownership/conflict P&R/question-topic/zero-question accuracy, `0` forbidden questions, `0` NLI/LLM calls, steady-state mean `8.98 ms` / p95 `10.73 ms`, cold start `1,328.36 ms`).
  - `uv run ruff format . && uv run ruff check .` → `84 files` clean, `All checks passed!`.
  - `uv run python -m pytest -q` → `145 passed in 4.95s` (0 warnings).
- **Honest findings / limitations:**
  - Single non-blocker finding `dev-21` (`"Add payments. No payments."`) flagged `exclusion_miss` because the system safely treated the contested clause as an unresolved polarity conflict rather than a confirmed exclusion.
  - Dataset is synthetic; live `Ollama`/`NLI`/`Sentence Transformers` comparison was not run because those optional models are not installed locally. Keeping deterministic rules as the MVP default is justified by zero blockers and sub-11 ms p95 latency.
  - Git repository intentionally left untouched.
- **Gate decision:** **PASS**.

---

## Stage 13 Completion Report

- **Stage and scope:** Stage 13 — Full end-to-end integration wiring `POST /api/v1/reviews` through one ordered orchestrator (`validate → privacy → single spaCy parse → extract → requirement intelligence → route → optional bounded local LLM → independent evidence gate → deterministic assembly → response validation`), privacy-safe per-stage metrics, bounded concurrency (`429`), off-loop `asyncio.to_thread` execution, timeout (`504`), and graceful Ollama-unavailable fallback.
- **Changed files:**
  - `backend/app/observability/__init__.py`, `metrics.py` (created) — `MetricsCollector` recording non-sensitive timings & counts only.
  - `backend/app/pipeline.py` (created) — `run_review_pipeline`, `PipelinePreprocessingError`, `EvidenceCoverageError`, 100% confirmed-evidence invariant check, `REFERENCE_DATE_MISSING` warning.
  - `backend/app/core/config.py` (updated) — Added `max_concurrent_reviews`, `enable_local_llm`, `ollama_base_url`, `ollama_model`.
  - `backend/app/services/review_service.py` (updated) — Pre-loads validated YAML checklists, enforces `asyncio.Semaphore`, runs pipeline in `asyncio.to_thread`, passes optional `OllamaLocalRuntime`.
  - `backend/app/main.py` (updated) — Added safe handlers for `RateLimitedError` (`429`), `PipelinePreprocessingError` (`500`), and `EvidenceCoverageError` (`500`).
  - `backend/tests/test_api.py` (updated) — Updated valid-request assertion now that real pipeline outputs are returned.
  - `backend/tests/test_pipeline_integration.py` (created) — 6 new integration/hardening tests (139 total).
  - `IMPLEMENTATION_STATUS.md` (updated) — Recorded Stage 13 completion.
- **Dependencies added:** None.
- **Validation commands & results:**
  - Backend: `uv run ruff format --check .` (80 formatted), `uv run ruff check .` (PASS), `uv run python -m pytest -q` (**139 passed in 4.16s**, 0 warnings).
  - Frontend: `npm run lint` (PASS), `npm run format:check` (PASS), `npm run test -- --run` (**8 passed**), `npm run build` (**133ms**).
  - Live `uvicorn` + `curl.exe` E2E check: `POST /api/v1/reviews` with Appendix B demo request returned `HTTP 200` with real evidence-linked brief, single builder deliverable (`"up to five pages"`), client responsibilities (`photos`), exclusions (`"Leave it out."`), 5 ranked deduplicated questions (top 3 `surface_immediately=true`, zero payment questions), truthful `privacy_scan_unavailable` warning, zero NLI/LLM calls, and full `stage_timings_ms`.
- **Bug caught & fixed during Stage 13:**
  - Captured final `assemble` stage duration and updated `total_ms` after the `with collector.stage("assemble"):` block exited so `assemble` timing appears in `stage_timings_ms`.
- **Known limitations / notes:**
  - Playwright Chromium browser binary is still not downloaded locally (`npx playwright install chromium` required for live browser execution in Stage 15).
  - Git repository intentionally left untouched.
- **Gate decision:** **PASS**.

---

## Stage 12 Completion Report

- **Stage and scope:** Stage 12 — Responsive React + TypeScript review workspace with immutable approved-text preview, Unicode code-point-safe quote highlighting, single reducer for edits & undo/redo, `freelancer_edit` / `not_client_confirmed` provenance tagging, Clipboard API + selectable textarea fallback, stale-response rejection, cancellation, accessible controls, Vitest tests, and Playwright E2E specs. Zero new runtime/dev dependencies, zero auth/DB/integrations, zero `dangerouslySetInnerHTML`.
- **Changed files:**
  - `frontend/src/types/api.ts` (created) — Strict TS mirror of Stage 03 Pydantic contracts.
  - `frontend/src/api/reviews.ts` (created) — `submitReview` client using `VITE_API_BASE_URL`, `AbortSignal`, and typed `ReviewApiError`.
  - `frontend/src/state/reviewReducer.ts` (created) — Single reducer managing immutable source, revision ID bumping, stale-response rejection, working copy edits, provenance, undo/redo, highlights, question toggle, and reset.
  - `frontend/src/utils/clipboard.ts` (created) — Clipboard API + fallback helper and deterministic plain-text export formatters.
  - `frontend/src/components/StatusBadge.tsx`, `SourceHighlighter.tsx`, `CopyControl.tsx`, `EditableTextItem.tsx` (created).
  - `frontend/src/features/review/ReviewWorkspace.tsx` (created).
  - `frontend/src/App.tsx`, `frontend/src/index.css` (updated) — Mounted workspace and responsive accessible styles.
  - `frontend/src/state/reviewReducer.test.ts`, `frontend/src/features/review/ReviewWorkspace.test.tsx`, `frontend/src/App.test.tsx` (created/updated) — 8 Vitest tests.
  - `frontend/tests/e2e/review.spec.ts` (created) — Playwright E2E specs for desktop flow & mobile error state.
  - `IMPLEMENTATION_STATUS.md` (updated) — Recorded Stage 12 completion.
- **Dependencies added:** None.
- **Validation commands & results:**
  - `npm run lint` → PASS (0 errors, 0 warnings).
  - `npm run format:check` → PASS (`All matched files use Prettier code style!`).
  - `npm run test -- --run` → PASS (`3 passed`, `8 passed`).
  - `npm run build` (`tsc -b && vite build`) → PASS (built in `127ms`, bundle `239.12 kB` JS / `6.29 kB` CSS).
  - `npx playwright test --list` → PASS (3 tests listed across `review.spec.ts` and `smoke.spec.ts`).
- **Fixes caught during verification:**
  - Removed unused initial assignment on `parsed` in `api/reviews.ts` (ESLint `no-useless-assignment`).
  - Narrowed `Confirmed` badge query in tests (`getAllByText`) since both confirmed scope and deliverables render `Confirmed`.
  - Replaced mutable callback variable with `resolvers` array in `ReviewWorkspace.test.tsx` for strict TypeScript 6 narrowing.
- **Known limitations / notes:**
  - Playwright Chromium browser binaries are not yet downloaded locally (`%LOCALAPPDATA%\ms-playwright` absent), so live Chromium execution is deferred until `npx playwright install chromium` is run (Stage 13/15).
  - Backend `POST /api/v1/reviews` still returns Stage 04 empty scaffold until Stage 13 wires the full pipeline together.
  - Git repository intentionally left untouched.
- **Gate decision:** **PASS**.

---

## Stage 11 Completion Report

- **Stage and scope:** Stage 11 — Deterministic assembly of project brief sections, builder-only unconditional deliverables checklist, client responsibilities, exclusions, open decisions, and deduplicated/ranked clarification questions (`P(q) = w_s S + w_c C + w_t T + w_u U`, up to 3 surfaced immediately, 0 allowed). Zero LLM calls.
- **Changed files:**
  - `backend/app/brief/__init__.py`, `prioritization.py`, `deliverables.py`, `templates.py`, `questions.py`, `assembler.py` (created).
  - `backend/app/requirements/missing_decisions.py` (updated) — Resolved immediately preceding object for pronoun-only exclusions (`"We have a shop. Leave it out."`) so irrelevant e-commerce/payment questions stay suppressed.
  - `backend/app/requirements/conflict_detection.py` (updated) — Allowed numeric conflict matching when either claim has `owner=UNKNOWN` on the same unit/currency and phase (catches `"Build up to five pages. Need at least 8 pages."`).
  - `backend/tests/brief/__init__.py`, `test_assembly.py` (created) — 3 comprehensive end-to-end golden assembly tests (133 total).
  - `IMPLEMENTATION_STATUS.md` (updated) — Recorded Stage 11 completion.
- **Dependencies added:** None.
- **Validation commands & results:**
  - `uv run ruff format --check .` → `76 files already formatted`
  - `uv run ruff check .` → `All checks passed!`
  - `uv run python -m pytest -q` → `133 passed in 3.77s` (0 warnings).
- **Golden scenarios verified:**
  - Combined demo scenario (`"Build up to five pages. We have a shop. Leave it out. Launch ASAP. We will send the photos."`) produces identical JSON across runs, keeps `"up to five pages"` on the single builder deliverable, separates photos to `client_responsibilities`, keeps `"Leave it out."` in `exclusions`, deduplicates launch-date question, and asks zero payment questions.
  - `"No login except for staff."` stays in `exclusions` (never deliverable); `"Add analytics in phase 2."` stays in `assumptions_for_review` (`INFERRED`); `"Budget is under INR 50,000."` stays verbatim.
  - Complete request yields `questions == ()`; conflicting request puts blocking conflict first (`is_blocking_conflict=True`, `surface_immediately=True`).
- **Known limitations / notes:**
  - Git repository intentionally left untouched.
- **Gate decision:** **PASS**.

---

## Stage 10 Completion Report

- **Stage and scope:** Stage 10 — Independent deterministic evidence verification gate completely decoupled from proposing models/routers. Verifies exact quote substring, offsets, `source_id`/`revision_id`, owner/actor, quantities/operators/units/currencies, vague timing vs fabricated dates, polarity/negation, exceptions, conditions, phase promotion, object grounding, unresolved conflicts, ambiguous references, and processing failures. No brief assembly yet (Stage 11).
- **Changed files:**
  - `backend/app/evidence/__init__.py`, `provenance.py`, `status_policy.py`, `verifier.py` (created).
  - `backend/tests/evidence/__init__.py`, `test_evidence_verifier.py` (created) — 10 new tests covering single-field adversarial mutations and 100% confirmed evidence coverage (130 total).
  - `IMPLEMENTATION_STATUS.md` (updated) — Recorded Stage 10 completion.
- **Dependencies added:** None.
- **Validation commands & results:**
  - `uv run ruff format --check .` → `68 files left unchanged`
  - `uv run ruff check .` → `All checks passed!`
  - `uv run python -m pytest -q` → `130 passed in 7.99s` (0 warnings).
- **Key mutations blocked even at `extraction_confidence=0.99`:**
  - Altered `exact_quote` (`quote_mismatch`)
  - Shifted `start_char`/`end_char` (`quote_mismatch`)
  - Stale `revision_id` (`span_revision_mismatch`)
  - Altered numeric value (`constraint_altered`) and altered operator `up_to` → `exact` (`constraint_altered`)
  - Ungrounded object (`object_ungrounded`)
  - Swapped client-input owner to builder (`owner_mismatch_client_input`)
  - Reversed negation polarity (`polarity_reversed`)
  - Dropped `except` exception (`exception_dropped`) and dropped `if` condition (`condition_dropped`)
  - Fabricated calendar date on vague `ASAP` (`fabricated_date_from_vague_timing`)
  - Promoted `phase 2` future claim to `CURRENT` (`phase_promoted_to_current`)
  - Unresolved conflicts & processing failures stay `UNCLEAR` (never `CONFIRMED`, never `MISSING`).
- **Known limitations / notes:**
  - Brief/checklist/question assembly starts in Stage 11.
  - Git repository intentionally left untouched.
- **Gate decision:** **PASS**.

---

## Stage 09 Completion Report

- **Stage and scope:** Stage 09 — Host-only local Ollama adapter for bounded, single-batch difficult-clause interpretation. Verified target host honestly (Ollama **not installed**, `3.39 GB` free RAM of `15.27 GB`, RTX 4050 `6,141 MiB` VRAM / `5,913 MiB` free), so no model was downloaded or forced as default.
- **Changed files:**
  - `backend/pyproject.toml`, `backend/uv.lock` (updated) — Promoted `httpx==0.29.0` from dev to runtime dependency.
  - `backend/app/llm/__init__.py`, `local_runtime.py`, `clause_interpreter.py`, `prompts/interpret_clause.txt` (created).
  - `backend/tests/llm/__init__.py`, `test_local_llm.py` (created) — 12 new tests (120 total).
  - `docs/model-runtime.md` (created) — Host audit, isolation rules, and model-benchmarking/licence checklist.
  - `IMPLEMENTATION_STATUS.md` (updated) — Recorded Stage 09 completion.
- **Dependencies changed:** Promoted existing `httpx==0.29.0` from dev to runtime; zero new heavy ML packages or model weights installed.
- **Validation commands & results:**
  - `uv run ruff format --check .` → `62 files already formatted`
  - `uv run ruff check .` → `All checks passed!`
  - `uv run python -m pytest -q` → `120 passed in 7.09s` (0 warnings).
- **Key safety checks verified:**
  - Rejects public/cloud URLs (`https://api.openai.com`, `http://8.8.8.8:11434`); allows loopback/private only.
  - `trust_env=False`, `follow_redirects=False`, zero automatic retries.
  - Empty eligible IDs, disabled runtime, and over-budget batches make `0` HTTP calls.
  - Single batch call per review containing only disputed, neighboring, and contrary clauses.
  - Malformed JSON, unknown/hallucinated `claim_id`, missing items, and altered/fabricated `exact_quote` keep affected claims `UNCLEAR` with `OLLAMA_INVALID_OUTPUT`.
  - Valid LLM interpretations never return `CONFIRMED` directly (`INFERRED` or `UNCLEAR` only).
- **Known limitations / notes:**
  - Ollama is **not installed** on this host, so hardware cold/warm latency benchmarking is deferred until Ollama is installed.
  - Git repository intentionally left untouched.
- **Gate decision:** **PASS**.

---

## Stage 08 Completion Report

- **Stage and scope:** Stage 08 — Per-claim deterministic-first decision router, typed routing outcomes and reason codes, configurable `RoutingPolicy` trial defaults, injectable optional `SemanticSimilarityProvider` and `NLIProvider` interfaces with truthful `Unavailable*` default adapters, pair capping, invocation/timing metrics, and safe failure fallbacks (`unavailable`, `timeout`, `invalid_output`, `memory_error`). No heavy ML packages (`torch`, `transformers`, `sentence-transformers`) installed — not justified before Stage 14 benchmarks.
- **Changed files:**
  - `backend/app/decision/__init__.py`, `routing_types.py`, `rules.py`, `router.py` (created).
  - `backend/app/models/__init__.py`, `interfaces.py` (created) — Injectable specialist model protocols and truthful unavailable defaults.
  - `backend/tests/decision/__init__.py`, `test_router.py` (created) — 7 new tests (108 total).
  - `IMPLEMENTATION_STATUS.md` (updated) — Recorded Stage 08 completion.
- **Dependencies added:** None (zero heavy ML packages, cloud APIs, or vector DBs).
- **Validation commands & results:**
  - `uv run ruff format --check .` → `57 files already formatted`
  - `uv run ruff check .` → `All checks passed!`
  - `uv run python -m pytest -q` → `108 passed in 6.21s` (0 warnings).
- **Key behaviors verified:**
  - Routine explicit requests cause `0` semantic, `0` NLI, and `0` LLM calls.
  - Vague timing (`"Launch ASAP."`) routes deterministically to `UNCLEAR` with `0` LLM calls.
  - Ambiguous references queue in `eligible_llm_claim_ids` only when `enable_local_llm=True` (otherwise `UNCLEAR`).
  - Unresolved conflicts block `DETERMINISTIC_ACCEPTED`.
  - NLI pair caps are enforced and NLI results remain advisory only.
  - Timeout, memory error, exception, and unavailable model states degrade cleanly to `TECHNICAL_FAILURE` + warning without affecting deterministic claims.
- **Known limitations / notes:**
  - Thresholds in `RoutingPolicy` are starting trial defaults only and must be tuned against Stage 14 labelled evaluation (never holdout).
  - Git repository intentionally left untouched.
- **Gate decision:** **PASS**.

---

## Stage 07 Completion Report

- **Stage and scope:** Stage 07 — Requirement normalization, conservative `RapidFuzz` duplicate proposals/safe merging, deterministic numeric/date/polarity/correction conflict detection, versioned YAML checklists (`business_website`, `portfolio`, `ecommerce`, `generic`) with strict schema/duplicate-key/reference/cycle validation, exclusion-aware missing-decision detection, and explicit ownership/dependency mapping. No embeddings, NLI, or LLM added.
- **Changed files:**
  - `backend/pyproject.toml`, `backend/uv.lock` (updated) — Added `rapidfuzz==4.0.1` and explicitly declared `pyyaml==6.0.5`.
  - `backend/app/data/checklists/generic.yaml`, `business_website.yaml`, `portfolio.yaml`, `ecommerce.yaml` (created) — Versioned `1.0.0` checklists with quoted string years (`"2027"`, `"2028"`), `suppression_keywords`, and impact weights.
  - `backend/app/requirements/__init__.py`, `models.py`, `normalization.py`, `duplicate_detection.py`, `conflict_detection.py`, `missing_decisions.py`, `dependency_analysis.py` (created).
  - `backend/tests/requirements/__init__.py`, `test_normalization_duplicates.py`, `test_conflicts.py`, `test_checklists_and_dependencies.py` (created) — 12 new tests (101 total).
  - `IMPLEMENTATION_STATUS.md` (updated) — Recorded Stage 07 completion.
- **Dependencies added (`backend/uv.lock`):** `rapidfuzz==4.0.1` (and explicitly declared already-present `pyyaml==6.0.5`). Zero `torch`, `transformers`, `sentence-transformers`, or `ollama`.
- **Validation commands & results:**
  - `uv run ruff format --check .` → `49 files already formatted`
  - `uv run ruff check .` → `All checks passed!`
  - `uv run python -m pytest -q` → `101 passed in 4.57s` (0 warnings).
- **Bugs caught & fixed during Stage 07 testing:**
  - Strict Pydantic checklist validation caught bare YAML integers `2027`/`2028` inside `match_keywords`; quoted as strings across all 4 checklists.
- **Key invariants verified:**
  - `"customer login"` vs `"staff login"` never merges despite high RapidFuzz similarity.
  - Paraphrases merge only when actor/action/object/owner/phase/polarity/conditions/quantity/date all agree, preserving all `evidence_span_ids`.
  - Explicit corrections keep both claims and link `winning_claim_id` with `RESOLVED_BY_CORRECTION`.
  - Excluded `payments`/`shop` suppresses irrelevant checklist questions and falls back to `generic` rather than forcing `ecommerce`.
  - Checklists produce `DecisionRecord(state=MISSING)` only — never requirements.
- **Known limitations / notes:**
  - Git repository intentionally left untouched.
- **Gate decision:** **PASS**.

---

## Stage 06 Completion Report

- **Stage and scope:** Stage 06 — Candidate requirement extraction reusing the single parsed spaCy `Doc` and `SourceIndex` from Stage 05. Separate extractors for actor/action/object + grammatical ownership, regex + `Decimal` amounts/ranges/currencies + `dateparser` (strictly gated on explicit `reference_date`), and intent/polarity/phase/modality/conditions/pronoun-ambiguity. No embeddings, NLI, or LLM calls added.
- **Changed files:**
  - `backend/pyproject.toml`, `backend/uv.lock` (updated) — Added `dateparser==1.5.1`.
  - `backend/app/nlp/patterns/__init__.py`, `backend/app/nlp/patterns/domain_patterns.py` (created) — Curated word numbers, currency map, units, builder/client verbs & subjects, vague timing, date phrases, exclusion/negation/exception/condition/phase/modality patterns.
  - `backend/app/nlp/dates_amounts.py` (created) — `extract_amounts()` (`Decimal`, non-overlapping priority, ranges & qualifiers) and `extract_dates()` (`ASAP`/`quickly`/`soon` stay vague with `normalized_date=None`; `dateparser` called only with explicit `reference_date`; ISO dates parsed directly).
  - `backend/app/nlp/intent_scope.py` (created) — `analyze_clause_intent()` preserving positive exception scope (`no login except for staff`), explicit exclusions (`NEGATIVE` + `EXCLUDED`), future/optional/conditional/preference states, and antecedent-aware pronoun ambiguity.
  - `backend/app/nlp/entities_actions.py` (created) — `extract_actor_action_object()` reusing already-parsed spaCy tokens (`owner=CLIENT` for `"we will send the photos"` and existing-asset statements `"we have a shop"`, `owner=BUILDER` for builder/imperative verbs & scope constraints).
  - `backend/app/nlp/extractor.py` (created) — `CandidateExtraction`, `ExtractionResult`, `extract_candidates()` keeping `extraction_confidence` strictly separate from `suggested_status`.
  - `backend/data/fixtures/extraction_cases.json` (created) — 8 golden extraction cases.
  - `backend/tests/nlp/test_extraction_dates_amounts.py`, `backend/tests/nlp/test_extraction_intent_scope.py`, `backend/tests/nlp/test_extraction_entities_actions.py` (created) — 22 new tests (89 total).
  - `IMPLEMENTATION_STATUS.md` (updated) — Recorded Stage 06 completion.
- **Dependencies added (`backend/uv.lock`):** `dateparser==1.5.1` (plus `python-dateutil`, `pytz`, `regex`, `tzdata`, `tzlocal`). Zero `torch`, `transformers`, `sentence-transformers`, or `ollama`.
- **Validation commands & results:**
  - `uv run ruff format --check .` → `38 files already formatted`
  - `uv run ruff check .` → `All checks passed!`
  - `uv run python -m pytest -v` → `89 passed in 4.28s` (0 warnings).
- **Bugs caught & fixed during Stage 06 testing:**
  - Ensured explicit exclusions (`"Payments are out of scope."`) always carry `Polarity.NEGATIVE` even without a `not`/`no` token.
  - Combined nested `if` in `intent_scope.py` to satisfy Ruff `SIM102`.
- **Known limitations / notes:**
  - `suggested_status` is a candidate proposal only; Stage 10 independent evidence verification remains authoritative for final `confirmed` status.
  - Git repository intentionally left untouched.
- **Gate decision:** **PASS**.

---

## Stage 05 Completion Report

- **Stage and scope:** Stage 05 — Lazy singleton `spaCy` loader, immutable Unicode `SourceIndex` with matching-only normalization, single-pass preprocessing producing reusable `Doc` + sentence/clause spans + token metadata, and comprehensive NLP preprocessing/index tests. No requirement extraction, embeddings, NLI, or LLM calls added yet.
- **Changed files:**
  - `backend/pyproject.toml`, `backend/uv.lock` (updated) — Added `spacy 3.8.21` and `en-core-web-sm 3.8.0` wheel URL.
  - `backend/app/nlp/__init__.py` (created) — Package initializer.
  - `backend/app/nlp/spacy_loader.py` (created) — Thread-safe lazy singleton loader, `SpacyModelNotFoundError` with actionable install hint, `get_model_metadata()`, `clear_spacy_cache()`.
  - `backend/app/nlp/source_index.py` (created) — `normalize_for_matching()` (strictly matching-only), `SentenceSpan`, `ClauseSpan`, and `SourceIndex` (`extract_exact_quote`, `make_evidence_span`, `validate_span`, `find_all_occurrences`, sentence/clause lookup, `get_context_window`, `matches_source_record`).
  - `backend/app/nlp/preprocessing.py` (created) — `TokenInfo`, `PreprocessedDocument`, `preprocess_text()` (injectable parser, guaranteed single parse), and `preprocess_source()`. Preserves negation, exception, condition, and pronoun markers without splitting away `except`/`unless`/`not`/`before`/`after`.
  - `backend/tests/nlp/__init__.py`, `backend/tests/nlp/test_source_index.py`, `backend/tests/nlp/test_preprocessing.py` (created) — 19 new tests including Hypothesis Unicode round-trip property test, repeated phrases, contractions, multiline bullets, `\r\n`, single-parse spy test, singleton cache, and missing-model diagnostic.
  - `IMPLEMENTATION_STATUS.md` (updated) — Recorded Stage 05 completion.
- **Dependencies added (`backend/uv.lock`):** `spacy==3.8.21`, `en-core-web-sm==3.8.0` (plus transitive packages including `numpy==2.6.0`, `thinc==10.0.0`, `httpx2==2.18.4`). Explicitly **excluded**: `torch`, `transformers`, `sentence-transformers`, `ollama`.
- **Validation commands & results:**
  - `uv run ruff check .` → `All checks passed!`
  - `uv run ruff format --check .` → `29 files already formatted`
  - `uv run python -m pytest -v` → `67 passed in 3.70s` (0 warnings — `httpx2` resolved the earlier Starlette deprecation warning).
  - Model smoke test → `spaCy: 3.8.21 model: ('core_web_sm', '3.8.0') pipes: ['tok2vec', 'tagger', 'parser', 'attribute_ruler', 'lemmatizer', 'ner']`.
- **Manual checks:** Verified exact slice equality across all sentence, clause, and token offsets on Unicode (`\u2019`, `—`, `₹`, `🚀`), `\r\n` multiline bullets, and repeated phrases; confirmed injected parser invoked exactly once (`parse_count == 1`).
- **Known limitations / notes:**
  - `preprocess_text` is tested and ready for Stages 06–11 and will be wired into `POST /api/v1/reviews` during Stage 13 (orchestrator integration) or once downstream stages are ready.
  - Git repository intentionally left untouched.
- **Gate decision:** **PASS**.

---

## Stage 04 Completion Report

- **Stage and scope:** Stage 04 — Versioned `POST /api/v1/reviews` boundary, typed `pydantic-settings` config, strict byte-level body limit (`413`), runtime character cap (`413`), origin-restricted CORS (no `*` in production), security headers + sanitized `X-Correlation-ID`, allowlisted JSON logging (zero raw user text/secrets), request timeout (`504`), safe `ErrorResponse` handlers (omitting raw `input`), ephemeral in-memory `ReviewService`, and truthful privacy scanner adapter interface. No NLP, database, or Presidio download added yet.
- **Changed files:**
  - `backend/app/core/__init__.py`, `backend/app/core/config.py` (created) — `Settings` (`app_env`, `log_level`, `allowed_origins`, `max_request_chars`, `max_body_bytes`, `request_timeout_seconds`, `privacy_scan_enabled`, `presidio_enabled`).
  - `backend/app/core/logging.py` (created) — `SAFE_LOG_FIELDS` allowlist + `log_safe_event()`.
  - `backend/app/privacy/__init__.py`, `backend/app/privacy/adapter.py` (created) — `PrivacyScanner` protocol, `DisabledPrivacyScanner` (`SKIPPED_DISABLED`), and `BasicSecretPatternScanner` (blocks AWS/GitHub/API-key/Bearer/private-key patterns while truthfully reporting `UNAVAILABLE` / `PRIVACY_SCAN_UNAVAILABLE` because Presidio is not installed).
  - `backend/app/services/__init__.py`, `backend/app/services/review_service.py` (created) — Ephemeral in-memory `ReviewService` with timeout guard, privacy gate, `run_id` generation, and truthful `ProcessingStatus.PARTIAL` when full PII scanning is skipped/unavailable.
  - `backend/app/api/__init__.py`, `backend/app/api/reviews.py` (created) — `POST /api/v1/reviews` route.
  - `backend/app/main.py` (updated) — `create_app()` factory, `BodySizeLimitMiddleware`, `CORSMiddleware`, `SecurityHeadersAndCorrelationMiddleware`, and typed exception handlers.
  - `backend/tests/test_api.py`, `backend/tests/test_privacy_boundary.py` (created) — 19 new API and privacy boundary tests (48 total across suite).
  - `docs/api-contract.md` (updated) — Marked `POST /api/v1/reviews` active.
  - `IMPLEMENTATION_STATUS.md` (updated) — Recorded Stage 04 completion.
- **Dependencies:** None added (reused Stage 02 environment; Stage 03 `app/schemas/` untouched).
- **Validation commands & results:**
  - `uv run ruff check .` → `All checks passed!`
  - `uv run ruff format --check .` → `22 files already formatted`
  - `uv run python -m pytest -v` → `48 passed, 1 warning` (`StarletteDeprecationWarning` on `httpx`, unchanged).
  - OpenAPI paths verified: `/health`, `/api/v1/reviews`.
  - Live `curl.exe` smoke checks run against `uvicorn app.main:app` on `127.0.0.1:8000` (see final response).
- **Known limitations / privacy honesty:**
  - **Presidio PII scanner is NOT installed yet** — only high-signal secret-pattern detection runs when `privacy_scan_enabled=True`. Responses truthfully return `status="partial"` with `WarningCode.PRIVACY_SCAN_UNAVAILABLE` (or `PRIVACY_SCAN_SKIPPED` when disabled); never `status="ok"` unless a full PII scanner reports `CLEAN`.
  - No NLP extraction yet (`claims`, `deliverables`, and `questions` remain empty until Stages 05–11).
  - Git repository intentionally left untouched.
- **Gate decision:** **PASS**.

---

## Stage 03 Completion Report

- **Stage and scope:** Stage 03 — Strict domain models, shared enums, Unicode code-point offset contracts, `Decimal` numeric/monetary rules, error envelope, `docs/api-contract.md`, and contract tests. No NLP, inference, API endpoint wiring, or fake outputs added.
- **Changed files:**
  - `backend/app/schemas/__init__.py` (created) — Public re-exports for all contract models and enums.
  - `backend/app/schemas/enums.py` (created) — 16 strict `StrEnum` types covering confirmation status, decision state, modality, phase, quantity operator, owner, polarity, condition type, processing status, route used, conflict type/status, editor type, item confirmation, warning codes, and error codes.
  - `backend/app/schemas/source.py` (created) — `ContractBase`, `SafeId`, `LanguageTag`, `MaskingSpan`, `SourceRecord`, `EvidenceSpan` (with Unicode offset & `matches_source()` validation), and non-overlapping span check.
  - `backend/app/schemas/claims.py` (created) — `QuantityValue` (strict `Decimal`, rejects `bool`/`float`/`NaN`/`Infinity`, range checks), `ConditionClause`, `RequirementClaim`, `ClaimAssessment` (separates `extraction_confidence` from `confirmation_status`), and `ConflictRecord`.
  - `backend/app/schemas/decisions.py` (created) — `DecisionRecord`, `DeliverableItem`, `ClarificationQuestion`, and `ReviewEdit` (enforces `not_client_confirmed` for `freelancer_edit`).
  - `backend/app/schemas/review.py` (created) — `ReviewRequest`, `BriefSectionItem`, `BriefSections`, `ProcessingWarning`, `ProcessingMetrics`, `ReviewResponse` (cross-record referential integrity, revision match, confirmed evidence coverage, deliverable owner/phase/polarity gating, max 3 immediate questions), `ErrorFieldDetail`, and `ErrorResponse`.
  - `backend/tests/test_contracts.py` (created) — 28 contract & Hypothesis property tests (plus 1 existing health test = 29 total).
  - `docs/api-contract.md` (created) — Concise `v1` contract reference.
  - `IMPLEMENTATION_STATUS.md` (updated) — Recorded Stage 03 completion.
- **Dependencies:** None added (reused Pydantic `2.14.4`, pytest `9.2.0`, Hypothesis `6.179.0`, Ruff `0.17.8`).
- **Validation commands & results:**
  - `uv run ruff format . && uv run ruff check . && uv run ruff format --check .` (PASS — 11 files already formatted, 0 lint issues).
  - `uv run python -m pytest -q` (PASS — 29 passed, 1 existing Starlette `httpx` deprecation warning).
  - JSON/OpenAPI schema smoke check (PASS — `ReviewRequest`: 1,591 B, `ReviewResponse`: 21,070 B, `ErrorResponse`: 1,428 B, OpenAPI paths: `['/health']`).
- **Manual checks:** Verified strict rejection of extra fields, malformed IDs, naive timestamps, overlapping masking spans, wrong Unicode offsets, `bool`/`float`/`NaN`/`Infinity` quantities, `confirmed` without `verifier_passed=True`, freelancer edits claiming `client_confirmed`, client-owned deliverables, stale revision spans, and >3 immediate questions. Verified exact `Decimal` and full `ReviewResponse` JSON round-trips.
- **Known limitations / notes:**
  - `POST /api/v1/reviews` endpoint is intentionally deferred to Stage 04.
  - Existing `StarletteDeprecationWarning` regarding `httpx` vs `httpx2` remains unchanged.
  - Git repository intentionally left untouched (no staging, commit, or push).
- **Gate decision:** **PASS**.

---

## Stage 02 Completion Report

- **Stage and scope:** Stage 02 — Project scaffold, reproducible lockfiles, formatting/linting/testing setup, minimal `/health` endpoint, minimal React shell, `.gitignore`, `.env.example`, and `README.md`. No product/NLP logic, databases, external integrations, or heavy ML packages added.
- **Changed files:**
  - `.gitignore` (created) — Ignores Python/Node artifacts, `.venv/`, `node_modules/`, `.env` (keeps `.env.example`), build outputs, logs, and IDE/OS files.
  - `.env.example` (created) — Safe example runtime config (no secrets).
  - `README.md` (created) — Setup, lockfile install, lint, test, and server run commands.
  - `backend/pyproject.toml` & `backend/uv.lock` (created) — Python `>=3.12,<3.13`, runtime/dev deps separated, pytest & Ruff config (`known-first-party = ["app"]`).
  - `backend/app/__init__.py`, `backend/app/main.py` (created) — Minimal FastAPI app with strict `HealthResponse` on `GET /health`.
  - `backend/tests/__init__.py`, `backend/tests/test_health.py` (created) — `/health` smoke test.
  - `frontend/package.json`, `frontend/package-lock.json` (created) — Node `>=24,<25`, React/Vite/TS/ESLint/Prettier/Vitest/RTL/Playwright scripts and lockfile.
  - `frontend/index.html`, `frontend/vite.config.ts`, `frontend/tsconfig*.json`, `frontend/eslint.config.js`, `frontend/.prettierrc.json`, `frontend/.prettierignore`, `frontend/playwright.config.ts` (created) — Strict TS, flat ESLint, Prettier, Vitest (`globals: true`, `jsdom`), and Playwright config.
  - `frontend/src/vite-env.d.ts`, `frontend/src/main.tsx`, `frontend/src/App.tsx`, `frontend/src/index.css`, `frontend/src/test/setup.ts`, `frontend/src/App.test.tsx`, `frontend/tests/e2e/smoke.spec.ts` (created) — Minimal React shell, unit test, and Playwright-ready E2E spec.
  - `IMPLEMENTATION_STATUS.md` (updated) — Recorded Stage 02 completion.
- **Dependencies:**
  - **Backend runtime (`backend/uv.lock`):** `fastapi 0.170.9`, `pydantic 2.14.4`, `pydantic-settings 2.16.4`, `uvicorn[standard] 0.58.0`.
  - **Backend dev:** `httpx 0.29.0`, `hypothesis 6.179.0`, `pytest 9.2.0`, `pytest-cov 7.1.0`, `ruff 0.17.8`.
  - **Frontend runtime (`frontend/package-lock.json`):** `react ^19.3.1`, `react-dom ^19.3.1`.
  - **Frontend dev:** `@eslint/js ^10.0.1`, `@playwright/test ^1.66.1`, `@testing-library/jest-dom ^8.0.0`, `@testing-library/react ^16.3.3`, `@types/node ^26.6.12`, `@types/react ^19.3.4`, `@types/react-dom ^19.3.0`, `@vitejs/plugin-react ^6.4.0`, `eslint ^10.17.0`, `eslint-plugin-react-hooks ^7.1.1`, `eslint-plugin-react-refresh ^0.5.8`, `globals ^17.15.1`, `jsdom ^31.3.0`, `prettier ^3.10.3`, `typescript ^6.0.3`, `typescript-eslint ^8.79.0`, `vite ^8.4.6`, `vitest ^5.1.2`.
  - Explicitly **excluded**: `torch`, `transformers`, `sentence-transformers`, `ollama`, `spacy`, `presidio`, databases, cloud APIs.
- **Validation commands & results:**
  - `backend`: `uv sync --frozen --dev` (PASS — 34 packages), `uv run python -m pytest -v` (1 passed, 1 Starlette warning), `uv run ruff check .` (All checks passed), `uv run ruff format --check .` (4 files already formatted).
  - `frontend`: `npm ci` (PASS — 230 audited, 0 vulnerabilities), `npm run lint` (PASS), `npm run format:check` (PASS), `npm run test -- --run` (1 passed), `npm run build` (`tsc -b && vite build` PASS — built in 140ms), `npx playwright test --list` (1 test listed).
- **Manual checks:**
  - Started `uvicorn app.main:app` on `127.0.0.1:8000` and verified `GET /health` returned `{"status":"ok","service":"briefready-api","version":"0.1.0"}` (stopped afterward).
  - Started Vite dev server on `127.0.0.1:5173` and verified `HTTP 200` with `<title>BriefReady</title>` (stopped afterward).
- **Known limitations / notes:**
  - `StarletteDeprecationWarning`: `starlette.testclient` warned that using `httpx` is deprecated in favor of `httpx2` (kept `httpx` per Playbook Stage 02 spec; monitor in later stages).
  - Playwright Chromium browser binary was not downloaded yet (`npx playwright install chromium` is documented in `README.md` for when E2E execution starts in Stage 12/13).
  - Node `v24.19.0`, React `19.3`, TypeScript `6.0`, Vite `8.4`, Vitest `5.1`, ESLint `10.17` all interoperated cleanly.
  - Git repository intentionally left untouched (no staging, commit, or push).
- **Gate decision:** **PASS**.

---

## Stage 01 Completion Report

- **Stage and scope:** Stage 01 — Repository reconnaissance, environment audit, gap analysis, and architecture/status contract only. Zero application code, dependencies, or git operations performed.
- **Changed files:**
  - `ARCHITECTURE.md` (created) — Product boundary, invariants, modular-monolith architecture, Mermaid diagram, API/data flow, privacy/security rules, target tree, gap analysis, hardware feasibility, and stage order.
  - `IMPLEMENTATION_STATUS.md` (created) — Current workspace/environment snapshot, stage tracker, Stage 01 report, decisions, and risks.
- **Dependencies:** None added. Already present globally: Python 3.12.10, pip 25.0.1, uv 0.12.3, Node v24.19.0, npm 11.17.0, Git 2.55.0.windows.5.
- **Validation commands run:**
  - `Get-ChildItem -Force -Recurse` — confirmed only the 2 PDFs existed (no `.git`, no code).
  - OS/CPU/RAM/Disk/GPU CIM queries + `nvidia-smi` — recorded hardware specs above.
  - `python --version`, `py --list`, `pip --version`, `uv --version`, `node --version`, `npm --version`, `npx --version`, `git --version` — verified runtimes.
  - Checked `docker`, `ollama` (PATH + default Windows install path), `wsl` — confirmed Docker and Ollama are absent; WSL is available.
- **Manual checks:** Verified both PDFs against the problem statement image and reconciled minor naming/endpoint differences below.
- **Known limitations / risks / blockers:**
  1. **No `.git` directory in workspace:** Remote `https://github.com/Hrishi-2008/BriefReady.git` was not cloned/initialized per explicit user instruction. Stage 01 checkpoint commit intentionally skipped.
  2. **Windows `python3` alias stub:** `python3` triggers the Microsoft Store stub; Stage 02+ scripts and docs must use `python` or `uv`.
  3. **Low free RAM at inspection (~4.73 GB of 15.27 GB):** Running heavy local ML models concurrently with IDE/browser/Docker may pressure memory. Keep ML optional/lazy and monitor headroom.
  4. **Ollama not installed & tight 6 GB VRAM:** Stage 09 will need Ollama installed (optional) and smaller quantized candidate models (e.g., 3B–4B vs 7B Q4_K_M) benchmarked on actual VRAM and licences before selection.
  5. **Docker not installed:** Required for Stage 15 container build/compose verification (`docker compose config` / `up --build`).
  6. **Node `v24.19.0`:** Confirm compatibility with chosen Vite/ESLint/Vitest/Playwright versions during Stage 02 scaffold.
- **Gate decision:** **PASS** (Stage 01 exit criteria met; git checkpoint intentionally deferred by user instruction).

---

## Key Decisions & Reconciled Spec Differences

| Topic | Decision |
|---|---|
| Review API module path | Standardize on `backend/app/api/reviews.py` (Playbook convention) rather than `app/api/review.py` (Workflow PDF). |
| Optional session endpoints | Start with `POST /api/v1/reviews` (+ `GET /health`). Defer `GET/POST edits/DELETE` session endpoints unless needed. |
| Python package manager | Prefer `uv` (`pyproject.toml` + `uv.lock`) with Python 3.12.10 for reproducible lockfile installs. |
| Question count surfaced | Show up to 3 highest-priority questions first (allow 0 when nothing material is unresolved); retain remaining ranked questions if present. |
| Demo acceptance scenario | Combine Workflow §14 and Playbook Appendix B: *"Build up to five pages. We have a shop. Leave it out. Launch ASAP. We will send the photos."* |
| Presidio privacy scan | Build truthful adapter interface in Stage 04; enable Presidio only once dependency compatibility and recognizer downloads are verified. |
| Heavy ML dependencies | Defer `torch`, `transformers`, `sentence-transformers`, and Ollama client until Stages 08–09 prove necessity via benchmarks. |
