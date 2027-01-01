# BriefReady API & Domain Contract (`v1`)

> Established in **Stage 03**. Source of truth: `backend/app/schemas/` (Pydantic v2 strict models, `extra="forbid"`, immutable `frozen=True`).

---

## 1. Global Validation Rules

- **Strict mode:** No silent coercion (`bool` rejected for `int`/`float`/`Decimal`; `float` rejected for exact `Decimal` quantities; unknown keys forbidden).
- **Identifiers (`SafeId`):** `^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$` (1–64 chars; no whitespace, slashes, or control characters).
- **Request text bound:** `1 <= len(approved_text) <= 20,000` characters, non-blank after `.strip()`.
- **Unicode offsets:** All `start_char` / `end_char` spans use 0-based, half-open `[start_char, end_char)` **Unicode code-point** indices against the untouched `approved_text` of the active `(source_id, revision_id)`.
- **Decimal precision:** Monetary and numeric quantities use `Decimal` (serialized as exact JSON strings). `NaN`, `Infinity`, `bool`, and `float` are rejected.
- **Timezone-aware timestamps:** `SourceRecord.created_at` and `ReviewEdit.timestamp` require explicit timezone info.
- **Confidence separation:** `ClaimAssessment.extraction_confidence` (`0.0–1.0 | null`) is strictly separate from `ClaimAssessment.confirmation_status`. Marking a claim `confirmed` requires `verifier_passed=true`.
- **Edit provenance:** Any `ReviewEdit` or `DeliverableItem` with `editor_type="freelancer_edit"` must carry `confirmation_status="not_client_confirmed"`.

---

## 2. Core Endpoints (Planned / Implemented)

| Method | Path | Stage | Purpose |
|---|---|---|---|
| `GET` | `/health` | Stage 02 (active) | Service liveness check (`HealthResponse`). |
| `POST` | `/api/v1/reviews` | Stage 04 (active) | Submit one approved request (`ReviewRequest`) and return `ReviewResponse` or typed `ErrorResponse`. Enforces byte cap (`413`), CORS, safe headers, correlation ID, secret-pattern block (`400`), timeout (`504`), and truthful privacy warning (`status="partial"` until Presidio is installed). |

---

## 3. Core Models

| Model | Module | Role |
|---|---|---|
| `SourceRecord` | `schemas/source.py` | Immutable snapshot of original + approved text, timezone-aware timestamp, language tag, and non-overlapping client masking spans. |
| `MaskingSpan` | `schemas/source.py` | Client-side redaction span `[start_char, end_char)` + label. |
| `EvidenceSpan` | `schemas/source.py` | Exact quote anchored to `(source_id, revision_id, start_char, end_char)` with length invariant and `matches_source()`. |
| `QuantityValue` | `schemas/claims.py` | Raw text, `QuantityOperator`, exact `Decimal` `value`, optional `max_value` (RANGE only), unit, ISO-4217 currency code. |
| `ConditionClause` | `schemas/claims.py` | `ConditionType`, text, `Polarity`, optional scope. |
| `RequirementClaim` | `schemas/claims.py` | Normalized candidate requirement with actor, action, object, quantity, raw/normalized date, phase, modality, polarity, conditions, owner, and non-empty `evidence_span_ids`. |
| `ClaimAssessment` | `schemas/claims.py` | Separate `extraction_confidence`, `confirmation_status`, ambiguity reason, conflict IDs, `route_used`, `verifier_passed`, and reason codes. |
| `ConflictRecord` | `schemas/claims.py` | Distinct pair/group of claims with `conflict_type`, `status`, optional `winning_claim_id` (only for `resolved_by_correction`). |
| `DecisionRecord` | `schemas/decisions.py` | `missing`, `unclear`, or `resolved` decision; unresolved states require `suggested_question`. |
| `DeliverableItem` | `schemas/decisions.py` | Builder-owned deliverable linked to a `confirmed`, `current`, `positive` claim and valid evidence spans. |
| `ClarificationQuestion` | `schemas/decisions.py` | Ranked question anchored to at least one decision, conflict, or claim; configurable impact scores; `surface_immediately` capped at 3 per response. |
| `ReviewEdit` | `schemas/decisions.py` | Working-copy edit record enforcing `not_client_confirmed` for `freelancer_edit`. |
| `ReviewRequest` | `schemas/review.py` | Input payload: `source_id`, `revision_id`, `approved_text`, optional `language`, `reference_date`, `masking_spans`. |
| `ReviewResponse` | `schemas/review.py` | Output payload enforcing cross-record referential integrity, revision match, evidence coverage for `confirmed` claims/items, and deliverable gating. |
| `ErrorResponse` | `schemas/review.py` | Stable `error_code`, safe message, `correlation_id`, `retryable`, and optional field details without raw user input. |

---

## 4. Enumerations (`schemas/enums.py`)

- `ConfirmationStatus`: `confirmed` | `inferred` | `unclear` | `missing` | `rejected`
- `DecisionState`: `missing` | `unclear` | `resolved`
- `Modality`: `must` | `should` | `may` | `prefer` | `unknown`
- `Phase`: `current` | `future` | `optional` | `conditional` | `excluded` | `unknown`
- `QuantityOperator`: `exact` | `up_to` | `at_least` | `under` | `over` | `approx` | `range` | `unknown`
- `OwnerType`: `builder` | `client` | `shared` | `third_party` | `unknown`
- `Polarity`: `positive` | `negative`
- `ConditionType`: `if` | `unless` | `before` | `after` | `except` | `when` | `other`
- `ProcessingStatus`: `ok` | `partial` | `blocked_privacy` | `error`
- `RouteUsed`: `deterministic` | `nli` | `local_llm` | `unanswered` | `fallback_error`
- `ConflictType`: `quantity` | `date` | `scope` | `polarity` | `correction` | `semantic` | `unknown`
- `ConflictStatus`: `unresolved` | `resolved_by_correction` | `dismissed`
- `EditorType`: `system` | `freelancer_edit`
- `ItemConfirmation`: `client_confirmed` | `not_client_confirmed`
- `WarningCode`: non-fatal processing warnings (distinct from client `missing`/`unclear` states)
- `ErrorCode`: `validation_error` | `invalid_request` | `payload_too_large` | `privacy_blocked` | `rate_limited` | `preprocessing_error` | `processing_timeout` | `response_schema_invalid` | `not_found` | `internal_error`
