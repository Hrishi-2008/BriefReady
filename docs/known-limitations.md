# BriefReady Known Limitations (Stage 15 Audit)

> Honest list of current environment constraints, deferred capabilities, and scope limits.

1. **Docker not installed on this machine:** `docker compose config` and `docker compose up --build` could **not** be executed locally during Stage 15 verification. Dockerfiles and Compose manifests should be validated on a host with Docker Engine / Docker Desktop installed before container deployment.
2. **Playwright Chromium binary not installed locally:** Both E2E specs (`review.spec.ts`, `smoke.spec.ts`) are authored and verified with `npx playwright test --list`, but live headless Chromium execution requires running `npx playwright install chromium` first.
3. **Presidio PII scanner not installed:** Only high-signal credential/secret-pattern blocking is active. Names, phone numbers, addresses, and emails are **not** automatically redacted server-side yet; responses truthfully surface `privacy_scan_unavailable`.
4. **Ollama / optional ML models not installed:** `Ollama`, `Sentence Transformers`, and Hugging Face `NLI` are absent on this host. BriefReady operates purely via deterministic rules + independent evidence gate (`0` model calls, ~`7–10 ms` steady-state p95). System RAM headroom was tight (`3.39–4.73 GB` free of `15.27 GB` during audits).
5. **Docker DNS vs `OllamaConfig` IP check:** `OllamaConfig` permits only `localhost`, loopback, or RFC1918 private IPs (not arbitrary hostnames) to prevent accidental cloud routing. Using the optional `ollama` Compose service requires passing its private container IP or running Ollama on host loopback.
6. **Synthetic benchmark only:** Stage 14 evaluated 48 synthetic requests (`36 dev` + `12 holdout`). Real client chats containing typos, slang, multi-message threads, or niche jargon will expose new extraction gaps; add every discovered failure to `backend/tests/regression/`.
7. **Deterministic NLP coverage:** Rule/pattern extractors handle common English scoping phrases well, but nuanced implicit contradictions, multi-sentence coreference beyond simple single-antecedent pronouns, and non-English requests are not yet supported.
8. **Windows `python3` alias stub:** On this Windows host, `python3` triggers the Microsoft Store stub; always use `python` or `uv run python`.
9. **No persistence / auth / integrations (by design):** Saving briefs across sessions, accounts, email/Slack/PM integrations, and automatic client messaging are intentionally out of scope for the MVP.
