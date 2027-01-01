# BriefReady Evaluation Report (Stage 14)

> Generated on **2027-01-01** from `backend/data/evaluation/benchmark_dataset.json` via `uv run python -m app.evaluation.runner`.
> Aggregate results (no raw client text) are stored in `backend/data/evaluation/benchmark_results.json`.

---

## 1. Methodology & Split Discipline

- **Dataset size:** **48 synthetic examples** — **36 `dev`** + **12 unseen `holdout`**.
- **Leakage prevention:** Paraphrase variants share a `group_id`. `load_benchmark_dataset()` asserts zero `group_id` overlap between `dev` and `holdout`.
- **Coverage:** Vague requests, combined underspecified requests, numeric/currency operators & ranges (`INR`, `₹`, `USD`, `EUR`), negation/exceptions (`no login except for staff`), explicit exclusions, exclusion-suppressed checklist gaps, ambiguous pronouns (0 / 1 / ≥2 antecedents), numeric/date/polarity conflicts, explicit corrections, future/optional/preference/conditional claims, client-owned inputs, duplicates vs false duplicates (`customer login` vs `staff login`), relative dates with/without `reference_date`, complete zero-question requests, multiline chat messages, and Unicode emojis.
- **No tuning on holdout:** No thresholds or rules were tuned against the `holdout` split.

---

## 2. Aggregate Metrics (Rules-Only Baseline vs. Current Hybrid Default)

Because `Ollama`, `NLI`, and `Sentence Transformers` are **not installed** on this host, the current hybrid default runs with optional models disabled — matching the rules-only path with zero unnecessary model calls or latency.

| Metric | `dev` (n=36) | `holdout` (n=12) | Gate |
|---|---|---|---|
| **Confirmed evidence coverage** | **1.0000** | **1.0000** | **1.0000 (PASS)** |
| **Release-blocking failures** | **0** | **0** | **0 (PASS)** |
| Constraint preservation accuracy | 1.0000 | 1.0000 | — |
| Client ownership accuracy | 1.0000 | 1.0000 | — |
| Exclusion recall | 0.8889 | 1.0000 | See Finding `dev-21` below |
| Conflict precision | 1.0000 (TP=5, FP=0) | 1.0000 (TP=2, FP=0) | — |
| Conflict recall | 1.0000 (FN=0, TN=31) | 1.0000 (FN=0, TN=10) | — |
| Question topic recall | 1.0000 | 1.0000 | — |
| Zero-question accuracy | 1.0000 | 1.0000 | — |
| Forbidden question hits | **0** | **0** | **0 (PASS)** |
| NLI / LLM invocations | **0 / 0** (`0` tokens) | **0 / 0** (`0` tokens) | Zero unnecessary calls |

### Latency Profile (Windows 11, Ryzen 7 7445HS)
- **Cold first request (spaCy model load):** `1,328.36 ms`
- **Steady-state mean:** `8.98 ms` (`rules_only`) / `6.65 ms` (warm second pass)
- **Steady-state p95:** `10.73 ms` (`rules_only`) / `9.96 ms` (warm second pass)

---

## 3. Finding Analysis (Honest Reporting)

- **`dev-21` (`exclusion_miss` on `"Add payments. No payments."`):**
  - The system correctly detected the **unresolved polarity conflict** (`TP`), kept both claims out of confirmed scope/exclusions, and raised a **blocking conflict question** first.
  - The dataset annotation marked `expected_has_exclusion: true`, which caused the single non-blocker finding. This is conservative, **safe behavior** — a contested requirement must not be displayed as a confirmed exclusion until the client resolves the conflict.

---

## 4. Recommendation on Optional ML Models

Keep **deterministic rules + independent evidence gate** as the production MVP baseline:
- Zero release blockers, 100% confirmed evidence coverage, ~7–10 ms steady-state latency, and `0` token cost across all 48 synthetic cases.
- Do **not** add `torch`, `transformers`, `sentence-transformers`, or always-on `Ollama` until real-world user requests demonstrate recurring paraphrase, implicit contradiction, or multi-clause reference failures that deterministic rules miss.

---

## 5. Limitations (Do Not Claim Perfect Accuracy)

- All 48 benchmark cases are **synthetic**; real client chat/email messages will contain slang, typos, fragmented threads, implicit idioms, and domain terminology outside current patterns.
- No live `Ollama` / `NLI` / `Sentence Transformers` comparison was executed because those models are not installed locally.
- Release blockers locked in `backend/tests/regression/test_release_blockers.py` must be expanded whenever any real-world failure is discovered.
