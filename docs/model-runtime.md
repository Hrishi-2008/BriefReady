# Local Model Runtime (`Ollama`)

> Audited during **Stage 09** (2027-01-01). BriefReady runs **100% deterministically without Ollama**.

---

## 1. Host Verification Snapshot

| Check | Result |
|---|---|
| `ollama` CLI on PATH | **Not installed** |
| Default Windows install path (`%LOCALAPPDATA%\Programs\Ollama\ollama.exe`) | **Not found** |
| System RAM | `15.27 GB` total / **`3.39 GB` free** at Stage 09 check |
| Discrete GPU | `NVIDIA GeForce RTX 4050 Laptop GPU` (`6,141 MiB` total / `5,913 MiB` free VRAM) |

Because Ollama is not installed and system free RAM was low (`3.39 GB`), **no model was downloaded or assumed to fit**.

---

## 2. Isolation & Safety Policy

- **Host-only binding:** `OllamaConfig.base_url` allows only `localhost`, loopback (`127.0.0.1`, `::1`), or RFC1918 private IPs. Public/cloud URLs are rejected at validation time.
- **No browser access:** Only the FastAPI backend host may call Ollama.
- **No proxy/redirect leaks:** `httpx.Client` runs with `trust_env=False` and `follow_redirects=False`.
- **Bounded single batch:** At most **one** `/api/generate` call per review containing only disputed, neighboring, and contrary clauses (`input_token_budget=2048`, `output_token_budget=512`, `temperature=0.0`, `timeout=8.0s`, **0 automatic retries**).
- **No cloud fallback:** When disabled, unreachable, timed out, or returning invalid JSON/quotes, only the affected claims stay `unclear` with a processing warning.
- **No raw prompt logging:** Prompts and model text are never logged.
- **No confirmation shortcut:** Even valid LLM output can only return `unclear` or `inferred`; Stage 10's independent evidence gate controls final `confirmed` status.

---

## 3. Candidate Model Selection & Licence Checklist (Before Enabling)

Do **not** hardcode `qwen2.5:7b` without benchmarking on this hardware:

| Candidate family | Expected VRAM (`Q4_K_M`) | Fit note on RTX 4050 (6 GB) |
|---|---|---|
| 3B–4B quantized instruct (e.g. `qwen2.5:3b`, `gemma` / `llama` 3B–4B) | ~2.0–3.2 GB | Comfortable VRAM + KV-cache headroom |
| 7B quantized instruct (e.g. `qwen2.5:7b`) | ~4.7–5.5 GB | Tight ceiling once KV cache & context are allocated |

Before committing a model tag:
1. Install Ollama locally and pull candidate tags explicitly.
2. Verify the exact model-weight licence and commercial-use terms.
3. Measure cold-start latency, warm latency, peak RAM/VRAM, and JSON schema adherence against the Stage 14 labelled benchmark.
4. Keep `OllamaConfig(enabled=False)` as the safe default until measured improvement justifies enabling it.
