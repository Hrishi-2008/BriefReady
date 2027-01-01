# BriefReady Architecture Contract

> Authoritative baseline created in **Stage 01** from `BriefReady_Production_Technical_Workflow.pdf` (18 pp.) and `BriefReady_Antigravity_Stagewise_Implementation_Playbook.pdf` (19 pp.).

---

## 1. Product Boundary

BriefReady is a requirement-clarification assistant for freelancers and small teams. It converts **one pasted client project request** into three coordinated, evidence-linked outputs:

1. An **editable draft project brief** (overview, confirmed scope, client responsibilities, exclusions, open decisions)
2. A **builder-only deliverables checklist** (current, unconditional, builder-owned confirmed tasks only)
3. **Prioritised clarification questions** for the client (up to 3 surfaced first; 0 allowed when nothing material is unresolved)

### In Scope (MVP)
- Accept one approved project request string and retain its exact original wording with Unicode code-point offsets.
- Extract candidate actors, actions, objects, quantities, units, operators, dates, constraints, conditions, negation, exceptions, modality, phase, and ownership.
- Classify candidates as `confirmed`, `inferred`, `unclear`, `missing`, or `rejected`.
- Detect duplicate candidates and deterministic conflicts conservatively without auto-merging dissimilar scope.
- Use versioned YAML project-type checklists (`business_website`, `portfolio`, `ecommerce`, `generic`) to surface relevant unanswered decisions without inventing requirements.
- Support browser-local editing, undo/redo, reset, source quote highlighting, and copy actions (Clipboard API + selectable fallback).
- Run completely deterministically with zero external integrations and zero mandatory LLM dependency.

### Out of Scope (Deferred)
- Client messaging, email, PM integrations, or automated follow-ups.
- Persistent database (`PostgreSQL`), user accounts, authentication, billing, or multi-tenant administration.
- Document-corpus retrieval, web search, vector database, or RAG index.
- Autonomous multi-agent orchestration (plain Python service pipeline first; `LangGraph` only if conditional flow later justifies it).
- Cloud LLM APIs or automatic cloud fallbacks.
- Automatic interpretation of freelancer UI edits as new client-confirmed facts.

---

## 2. Non-Negotiable Product Invariants

These invariants must hold across every stage:

1. **Exact evidence for confirmation:** Every `confirmed` requirement links to at least one exact quote in the immutable original text matching the active `source_id` and `revision_id`.
2. **Confidence separation:** *Extraction confidence* (did the parser read the clause correctly?) is strictly separate from *requirement confirmation* (did the client explicitly commit to it?).
3. **Missing vs. Unclear distinction:** `missing` means no answer exists in the request; `unclear` means the topic is mentioned but wording/reference is ambiguous.
4. **Checklists suggest questions, never scope:** A YAML checklist entry can only produce a `missing` decision candidate—never a requested/confirmed requirement. Explicit exclusions suppress irrelevant checklist questions.
5. **Strict deliverables gating:** Only current, unconditional, builder-owned `confirmed` claims enter the builder deliverables checklist.
6. **Ownership separation:** Client-provided content, assets, access, or decisions remain under **Client responsibilities**, never builder tasks.
7. **No final LLM rewrite:** Brief, checklist, and questions are assembled deterministically from verified structured records sharing the same `claim_id`s.
8. **Failure honesty:** Inference/runtime failures produce processing warnings (`unclear` on affected claims only), never proof that a client decision is `missing` and never fabricated success.
9. **Edit provenance:** User edits are tagged `origin = freelancer_edit` and `confirmation_status = not_client_confirmed`; they never overwrite the original client quote.

---

## 3. System Architecture

BriefReady uses a **modular monolith**: one React + TypeScript browser workspace and one Python + FastAPI API service. Processing is ephemeral by default; the browser owns the working copy, edits, and undo history.

```mermaid
flowchart LR
    UI["Browser Workspace<br/>(React + TS + Vite)"] -->|POST /api/v1/reviews| API["Review API<br/>(FastAPI + Pydantic strict)"]
    API --> PRIV["Privacy Scan Adapter<br/>(Truthful status / Presidio)"]
    PRIV --> NLP["Single-Pass NLP<br/>(spaCy en_core_web_sm + rules)"]
    NLP --> REQ["Requirement Intelligence<br/>(RapidFuzz, conflicts, YAML)"]
    REQ --> ROUTE["Claim Decision Router<br/>(Rules -> optional NLI / Ollama)"]
    ROUTE --> GATE["Independent Evidence Gate<br/>(Quote, offset, owner, constraints, rev)"]
    GATE --> ASM["Deterministic Assembler<br/>(Templates, checklist, ranked Qs)"]
    ASM -->|Versioned JSON| UI

    YAML["Versioned YAML Checklists"] -.-> REQ
    LLM["Optional Local Ollama<br/>(Host-only, batched, bounded)"] -.-> ROUTE
```

### Component Ownership & Restrictions

| Component | Responsibility | Must Not Do |
|---|---|---|
| React client (`frontend/`) | Collect request, preview approved text/masking, manage edits & undo/redo in one reducer, render highlights safely, copy sections, reject stale responses. | Never call Ollama or model endpoints directly; never use `dangerouslySetInnerHTML` for user text. |
| FastAPI Review API (`backend/app/api/reviews.py`) | Validate payloads (strict Pydantic, forbid extra fields), enforce size limits & CORS, generate `run_id` / correlation IDs, coordinate pipeline, return typed JSON. | Never log raw request text, prompts, PII, or full model payloads; never persist content by default. |
| Privacy adapter (`backend/app/privacy/`) | Run secondary host-side privacy scan (Presidio once verified) and report truthful adapter state; halt model calls if a secret is suspected. | Never report a skipped/unavailable scan as successful. |
| NLP services (`backend/app/nlp/`) | Parse approved text **once** with `spaCy`; maintain immutable original text + Unicode code-point offsets; extract structured candidates. | Never silently rewrite source wording or compute UI offsets from normalized text. |
| Requirement services (`backend/app/requirements/`) | Normalize safely, propose duplicates via `RapidFuzz`, check deterministic conflicts/corrections, load & validate YAML checklists, map explicit dependencies/ownership. | Never merge on similarity alone; never promote checklist items into confirmed requirements. |
| Decision router (`backend/app/decision/`) | Route each claim individually: deterministic rules first, optional NLI for selected pairs, optional batched local LLM for difficult clauses, or `missing`/`unclear`. | Never send the entire request to an LLM by default; never use model scores to override rules/evidence. |
| Local LLM adapter (`backend/app/llm/`) | Backend-only HTTPX client to Ollama with strict timeouts, token bounds, schema validation, no retries, no cloud fallback. | Never expose external tools, web access, or unverified model output. |
| Evidence verifier (`backend/app/evidence/`) | Independently check exact quote substring, offsets, `revision_id`, actor/owner, operator/quantity/unit, negation/conditions/exceptions, conflicts, and policy status. | Never trust confidence/output from the proposing model. |
| Brief assembler (`backend/app/brief/`) | Deterministically fill templates for brief, builder deliverables, client responsibilities, exclusions, open decisions, and deduplicated/ranked questions. | Never invoke an LLM to rewrite outputs. |

---

## 4. API Boundary & Data Flow

### Primary Endpoint
- `POST /api/v1/reviews` — accepts strict payload (`source_id`, `revision_id`, `approved_text`, optional `language`, optional masking metadata; extra fields forbidden). Returns versioned `ReviewResponse` (`run_id`, `source_revision_id`, processing `status`, `claims`, brief sections, `deliverables`, `questions`, `warnings`, safe `processing_metrics`).
- `GET /health` — liveness check (added in Stage 02).

### Optional Session Endpoints (Deferred unless needed)
The Technical Workflow mentions `GET /api/v1/reviews/{run_id}`, `POST /api/v1/reviews/{run_id}/edits`, and `DELETE /api/v1/reviews/{run_id}`. In the MVP playbook, processing is ephemeral and edits live client-side in React state; these endpoints are **deferred** until a concrete session/polling need exists.

### Ordered Pipeline Execution
1. Strict request validation (size, schema, types, correlation ID)
2. Privacy scan / approval gate
3. Single `spaCy` parse & Unicode source indexing
4. Candidate extraction (entities/actions, dates/amounts with `Decimal`, intent/scope, ownership)
5. Safe normalization & requirement intelligence (duplicates, conflicts, YAML missing decisions, explicit dependencies)
6. Per-claim decision routing (rules → optional NLI → optional single-batch Ollama)
7. Independent evidence verification & status gating (100% evidence coverage for `confirmed`)
8. Deterministic brief, deliverables checklist, and ranked question assembly:
   $$P(q) = w_s S + w_c C + w_t T + w_u U$$
   (configurable prioritisation score, not a probability; surfaces up to 3 immediate questions, allowing 0)
9. Schema validation & response delivery (stale/late responses dropped client-side via `source_revision_id`)

---

## 5. Privacy, Security & Error Boundaries

- **Approved-text preview:** Browser shows exact text to be submitted; local masking retains display offset mapping before submission.
- **Second host-side scan:** Privacy adapter interface in Stage 04; integrate Presidio only once dependency compatibility and recognizer downloads are verified. Until then, report truthful disabled/unavailable status.
- **Secret handling:** Suspected secrets halt model inference and request redaction; raw text stays local.
- **Log hygiene:** Structured logs contain correlation IDs, stage durations, counts, and stable rule/error codes only—never raw request text, PII, prompts, or full model outputs.
- **CORS & limits:** Configured origin only (no wildcard in production), strict payload size/character caps, bounded concurrency, and per-stage timeouts.
- **Model isolation:** Ollama (when enabled in Stage 09) binds strictly to backend host / private network; browser has zero access.
- **Error separation:** Client decision states (`missing`, `unclear`) are strictly distinct from system/processing errors (`4xx`, privacy block, timeout, model unavailable, internal error).

---

## 6. Target Repository Structure

Standardized path convention reconciling the Workflow PDF (`api/review.py`) and Playbook (`backend/app/api/reviews.py`):

```text
BriefReady/
├── ARCHITECTURE.md
├── IMPLEMENTATION_STATUS.md
├── README.md
├── .env.example
├── .gitignore
├── docker-compose.yml                  # Stage 15 (Ollama optional profile)
├── docker/
│   ├── Dockerfile.backend              # Stage 15
│   └── Dockerfile.frontend             # Stage 15 (or frontend/Dockerfile)
├── docs/
│   ├── api-contract.md                 # Stage 03
│   ├── model-runtime.md                # Stage 09
│   ├── evaluation-report.md            # Stage 14
│   ├── setup.md                        # Stage 15
│   ├── security-privacy.md             # Stage 15
│   └── known-limitations.md            # Stage 15
├── backend/
│   ├── pyproject.toml                  # Stage 02 (uv lockfile)
│   ├── uv.lock                         # Stage 02
│   ├── app/
│   │   ├── main.py                     # Stage 02
│   │   ├── pipeline.py                 # Stage 13
│   │   ├── core/config.py              # Stage 04
│   │   ├── api/reviews.py              # Stage 04
│   │   ├── services/review_service.py  # Stage 04
│   │   ├── privacy/adapter.py          # Stage 04
│   │   ├── schemas/                    # Stage 03 (source, claims, decisions, review)
│   │   ├── nlp/                        # Stages 05–06 (loader, source_index, preprocessing, extractors, patterns/)
│   │   ├── requirements/               # Stage 07 (models, normalization, duplicate, conflict, missing, dependency)
│   │   ├── data/checklists/            # Stage 07 (business_website, portfolio, ecommerce, generic YAML)
│   │   ├── decision/                   # Stage 08 (routing_types, rules, router)
│   │   ├── models/                     # Stage 08 (optional lazy semantic_similarity, nli)
│   │   ├── llm/                        # Stage 09 (local_runtime, clause_interpreter, prompts/)
│   │   ├── evidence/                   # Stage 10 (verifier, provenance, status_policy)
│   │   ├── brief/                      # Stage 11 (templates, assembler, deliverables, questions, prioritization)
│   │   └── observability/metrics.py    # Stage 13
│   ├── data/evaluation/                # Stage 14 (>=48 labelled examples, 12 holdout)
│   └── tests/                          # Stage 02+ (unit, contract, nlp, requirements, decision, llm, evidence, brief, regression)
└── frontend/
    ├── package.json                    # Stage 02
    ├── package-lock.json               # Stage 02
    ├── src/
    │   ├── api/reviews.ts              # Stage 12
    │   ├── state/reviewReducer.ts      # Stage 12
    │   ├── components/                 # Stage 12
    │   └── features/review/            # Stage 12
    └── tests/                          # Stage 02+ (Vitest, RTL, Playwright E2E)
```

---

## 7. Repository Gap Analysis (Stage 01)

Current workspace contains **only** the two specification PDFs and no `.git` directory, source code, manifests, or tests.

| Asset | Action | Reason |
|---|---|---|
| `BriefReady_Production_Technical_Workflow.pdf` | **Keep** | Authoritative architecture specification. |
| `BriefReady_Antigravity_Stagewise_Implementation_Playbook.pdf` | **Keep** | Authoritative stage-wise execution & gating specification. |
| `ARCHITECTURE.md` | **Add** (Stage 01) | Captures agreed contract, boundaries, and environment baseline. |
| `IMPLEMENTATION_STATUS.md` | **Add** (Stage 01) | Tracks stage status, gate results, and risks across stages. |
| `backend/` (FastAPI + Pydantic + NLP pipeline + tests) | **Add** (Stages 02–13) | Not yet present. |
| `frontend/` (React + TS + Vite + tests) | **Add** (Stages 02, 12–13) | Not yet present. |
| `docs/`, `docker/`, `docker-compose.yml`, `README.md`, `.env.example`, `.gitignore` | **Add** (Stages 02–15) | Not yet present. |
| Git repo initialization / remote sync (`https://github.com/Hrishi-2008/BriefReady.git`) | **Defer** | User explicitly instructed to leave the git repo untouched until commanded. |
| Existing code to adapt/remove | **None** | Workspace has no existing application code or stale files. |

---

## 8. Technology Baseline

| Layer | Baseline Choice | Notes |
|---|---|---|
| Frontend | React + TypeScript + Vite | ESLint, Prettier, Vitest, React Testing Library, Playwright. |
| Backend API | FastAPI + Uvicorn + Pydantic (strict) + `pydantic-settings` | `pytest`, `httpx`, `ruff`, `hypothesis`. |
| Python tooling | Python 3.12.10 + `uv 0.12.3` | Always invoke `python` or `uv` (not `python3` on Windows). |
| NLP foundation | `spaCy` (`en_core_web_sm`), regex, `Decimal`, `dateparser` | Added in Stages 05–06; single parse per request. |
| Requirement intelligence | `RapidFuzz` + PyYAML versioned checklists | Added in Stage 07. |
| Optional ML (benchmark-gated) | `Sentence Transformers`, small HF `NLI`, `Ollama` | **Not installed** until Stages 08–09 prove necessity and hardware fit. |
| Privacy | Adapter interface + optional `Presidio Analyzer` | Added in Stage 04 with truthful availability status. |
| Packaging | Docker Compose (non-root, Ollama optional profile) | Stage 15 (requires Docker/WSL setup). |

---

## 9. Environment Constraints & Hardware Feasibility

Verified on **2027-01-01**:

- **OS:** Windows 11 Home Single Language 10.0.26300 (64-bit)
- **CPU:** AMD Ryzen 7 7445HS (6 cores / 12 logical processors)
- **RAM:** 15.27 GB total (~4.73 GB free at inspection time)
- **Disk (`C:`):** 594.34 GB free / 329.93 GB used
- **GPU:** NVIDIA GeForce RTX 4050 Laptop GPU — **6,141 MiB VRAM** (5,920 MiB free via `nvidia-smi`); AMD Radeon 740M iGPU (512 MB reported)
- **Runtimes installed:**
  - `python`: **3.12.10** (`C:\Users\Hrishikesh\AppData\Local\Programs\Python\Python312\python.exe`)
  - `py`: `-V:3.12 *` (64-bit)
  - `pip`: **25.0.1**
  - `uv`: **0.12.3** (`C:\Users\Hrishikesh\.local\bin\uv.exe`)
  - `node`: **v24.19.0** | `npm` / `npx`: **11.17.0**
  - `git`: **2.55.0.windows.5** (workspace itself has no `.git`)
- **Not installed:**
  - `poetry`: not found
  - `docker`: not found (WSL is available)
  - `ollama`: not found on PATH or default Windows install location
- **Caveats:**
  - `python3` resolves to the Microsoft Store alias stub—scripts/docs must use `python` or `uv run python`.
  - **Local Ollama feasibility:** RTX 4050 (6 GB VRAM) can run quantized 3B–4B models comfortably and Q4_K_M 7B models *tightly* (near VRAM ceiling once KV cache is loaded). Stage 09 must benchmark actual candidate tags, RAM/VRAM headroom, latency, and exact model-weight licences before choosing a default.
  - **Node 24 compatibility:** Verify Vite/ESLint/Vitest/Playwright compatibility cleanly during Stage 02.

---

## 10. Staged Implementation Order

| Stage | Goal | Key Gate |
|---|---|---|
| **01** | Repository reconnaissance & contract | `ARCHITECTURE.md` & `IMPLEMENTATION_STATUS.md` created; baseline verified |
| **02** | Project scaffold & lockfiles | Clean install, `/health`, frontend build, lint & smoke tests (no ML deps) |
| **03** | Domain model & API contracts | Strict Pydantic schemas, enums, offsets, `Decimal`, error envelope |
| **04** | API boundary & privacy adapter | `POST /api/v1/reviews`, size caps, CORS, no raw-text logs, truthful privacy state |
| **05** | NLP preprocessing & source index | Single `spaCy` parse, exact Unicode offsets & clause context |
| **06** | Candidate extraction | Actors/actions, `Decimal` amounts/operators, vague dates, negation/exceptions, ownership |
| **07** | Requirement intelligence | `RapidFuzz` duplicates, deterministic conflicts/corrections, YAML checklists |
| **08** | Claim-level decision router | Deterministic default; optional lazy `Sentence Transformers` / `NLI` |
| **09** | Ollama local LLM adapter | Host-only, 1 bounded batch, strict JSON, safe failure fallback |
| **10** | Independent evidence gate | Mutation tests pass; 100% evidence coverage for `confirmed` |
| **11** | Deterministic brief assembly | Brief, builder checklist, client responsibilities, ranked questions; no LLM rewrite |
| **12** | Frontend review workspace | Safe rendering, highlights, reducer undo/redo, edit provenance, copy, a11y |
| **13** | End-to-end integration & hardening | Full pipeline wired, metrics safe, stale/cancel/no-model verified |
| **14** | Evaluation benchmark & regression lock | ≥48 examples (12 holdout), rules vs hybrid, zero release blockers |
| **15** | Packaging, deployment & acceptance | Non-root Docker Compose (Ollama optional profile), clean-install audit, demo |
