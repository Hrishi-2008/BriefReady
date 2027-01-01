# BriefReady Security & Privacy Architecture

## 1. Ephemeral Data Boundary

- **No persistent storage:** Requests are processed purely in memory during `POST /api/v1/reviews` and discarded immediately after serialization.
- **No external integrations:** No emails, chat APIs, analytics beacons, web search, vector DBs, or cloud LLM calls exist.
- **Immutable source:** Browser-local edits live in a separate working copy tagged `freelancer_edit` / `not_client_confirmed`. Original client quotes are never overwritten.

## 2. Privacy Screening & Truthful Status

- **Secret-pattern guard (active):** Blocks high-signal credential patterns (private key blocks, AWS `AKIA...` keys, GitHub tokens, `sk-...` API keys, Bearer tokens) with HTTP `400` (`privacy_blocked`) **without echoing or logging** the secret.
- **Full PII scanner (Presidio):** **Not yet installed.** When `PRIVACY_SCAN_ENABLED=true` and Presidio is absent, the API truthfully returns `status="partial"` with `WarningCode.PRIVACY_SCAN_UNAVAILABLE` — never claiming full PII scanning succeeded.
- **Disabled state:** When `PRIVACY_SCAN_ENABLED=false`, responses truthfully report `status="partial"` with `WarningCode.PRIVACY_SCAN_SKIPPED`.

## 3. API & Transport Hardening

- **Strict validation:** Pydantic v2 `strict=True`, `extra="forbid"`, `frozen=True` on all domain models; `SafeId` regex restricts identifiers.
- **Bounded input:** Byte-level ASGI body cap (`128 KiB` default, returns `413` before JSON parsing), character cap (`20,000` chars), bounded concurrency semaphore (`429`), and request timeout (`504`).
- **CORS:** Explicit configured origins only; wildcard `*` is rejected when `APP_ENV=production`.
- **Security headers:** `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store` on `/api/`, and sanitized `X-Correlation-ID`.
- **Safe error responses:** `RequestValidationError` omits raw `input` values; unexpected `500` errors never leak stack traces or client text.

## 4. Log Hygiene

`backend/app/core/logging.py` enforces an explicit `SAFE_LOG_FIELDS` allowlist (`event`, `correlation_id`, `run_id`, `source_id`, `revision_id`, `status_code`, `processing_status`, `error_code`, `privacy_status`, `warning_count`, `duration_ms`, `method`, `path`). Raw request text, PII, prompts, and model payloads are **never** logged.

## 5. Model & Browser Isolation

- **Backend-only Ollama:** Browser never contacts Ollama. `OllamaConfig.base_url` rejects public/cloud URLs; `httpx.Client` sets `trust_env=False` and `follow_redirects=False` with zero retries.
- **Untrusted data prompting:** Client text is wrapped inside `<untrusted_clauses>` delimiters; model output is strictly schema-checked against active claim IDs and verbatim quotes.
- **XSS-safe rendering:** Frontend uses pure React text nodes and `<mark>` elements with Unicode code-point slicing (`Array.from`). Zero `dangerouslySetInnerHTML`.

## 6. Container Hardening

- Non-root runtime users (`appuser` UID `10001` for backend; UID `101` for unprivileged Nginx frontend).
- `read_only: true` root filesystems with `/tmp` tmpfs mounts.
- `no-new-privileges:true`, pinned image tags, explicit CPU/memory limits, and zero baked-in secrets, `.env` files, or model weights.
