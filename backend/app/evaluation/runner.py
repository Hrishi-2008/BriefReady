"""Benchmark runner computing aggregate quality, safety, latency, and cost metrics.

Saves ONLY aggregate metrics (no raw request text) to JSON.
"""

import json
import statistics
import time
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from app.decision.routing_types import RoutingPolicy
from app.evidence.status_policy import compute_confirmed_evidence_coverage
from app.pipeline import run_review_pipeline
from app.requirements.missing_decisions import load_all_checklists
from app.schemas import ConfirmationStatus, OwnerType, SourceRecord

DEFAULT_DATASET_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "evaluation" / "benchmark_dataset.json"
)
DEFAULT_RESULTS_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "evaluation" / "benchmark_results.json"
)


def load_benchmark_dataset(path: Path = DEFAULT_DATASET_PATH) -> list[dict[str, Any]]:
    """Load labelled examples and enforce zero group_id leakage across splits."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list) or len(data) < 48:
        raise ValueError("Benchmark dataset must contain at least 48 labelled examples.")

    dev_groups = {item["group_id"] for item in data if item["split"] == "dev"}
    holdout_groups = {item["group_id"] for item in data if item["split"] == "holdout"}
    overlap = dev_groups & holdout_groups
    if overlap:
        raise ValueError(f"Split leakage detected for group_ids: {sorted(overlap)}")
    return data


def _check_constraint(expected: dict[str, str], resp_claims: tuple[Any, ...]) -> bool:
    exp_op = expected["operator"]
    exp_val = Decimal(expected["value"])
    exp_max = Decimal(expected["max_value"]) if "max_value" in expected else None
    exp_unit = expected.get("unit")
    exp_curr = expected.get("currency")

    for claim in resp_claims:
        q = claim.quantity
        if q is None:
            continue
        if (
            q.operator.value == exp_op
            and q.value == exp_val
            and q.max_value == exp_max
            and (exp_unit is None or (q.unit or "").lower() == exp_unit.lower())
            and (exp_curr is None or (q.currency or "").upper() == exp_curr.upper())
        ):
            return True
    return False


def evaluate_configuration(
    dataset: list[dict[str, Any]],
    *,
    config_name: str,
    routing_policy: RoutingPolicy,
) -> dict[str, Any]:
    """Run all examples under one routing policy and return aggregate metrics + failure IDs."""
    checklists = load_all_checklists()
    split_stats: dict[str, dict[str, Any]] = {}
    all_latencies_ms: list[float] = []
    total_nli = 0
    total_llm = 0
    total_input_tokens = 0
    total_output_tokens = 0
    release_blockers: list[dict[str, str]] = []
    findings: list[dict[str, str]] = []

    for split in ("dev", "holdout"):
        cases = [item for item in dataset if item["split"] == split]
        coverages: list[float] = []
        constraints_total = 0
        constraints_passed = 0
        client_total = 0
        client_passed = 0
        conflict_tp = 0
        conflict_fp = 0
        conflict_fn = 0
        conflict_tn = 0
        q_topics_total = 0
        q_topics_hit = 0
        zero_q_total = 0
        zero_q_hit = 0
        excl_total = 0
        excl_hit = 0
        forbidden_q_hits = 0

        for case in cases:
            case_id = case["id"]
            text = case["text"]
            ref_date = (
                date.fromisoformat(case["reference_date"]) if case.get("reference_date") else None
            )
            source = SourceRecord(
                source_id=f"eval-{case_id}",
                revision_id="rev-1",
                original_text=text,
                approved_text=text,
                created_at=datetime(2027, 1, 1, 12, 0, tzinfo=UTC),
            )
            t0 = time.perf_counter()
            resp = run_review_pipeline(
                run_id=f"run-{case_id}",
                source=source,
                reference_date=ref_date,
                checklists=checklists,
                routing_policy=routing_policy,
            )
            all_latencies_ms.append(round((time.perf_counter() - t0) * 1000.0, 3))

            total_nli += resp.processing_metrics.nli_invocations
            total_llm += resp.processing_metrics.llm_invocations
            total_input_tokens += resp.processing_metrics.llm_input_tokens
            total_output_tokens += resp.processing_metrics.llm_output_tokens

            span_map = {span.span_id: span for span in resp.evidence_spans}
            cov = compute_confirmed_evidence_coverage(
                source=source,
                claims=resp.claims,
                assessments=resp.assessments,
                span_map=span_map,
            )
            coverages.append(cov)
            if cov < 1.0:
                release_blockers.append({"id": case_id, "issue": "confirmed_evidence_coverage<1.0"})

            # Check forbidden deliverables (fabricated or wrong-owner tasks).
            deliv_text = " ".join(d.label.lower() for d in resp.deliverables)
            for bad_term in case.get("forbidden_deliverable_terms", []):
                if bad_term.lower() in deliv_text:
                    release_blockers.append(
                        {"id": case_id, "issue": f"forbidden_deliverable:{bad_term}"}
                    )

            # Check forbidden question terms (suppressed exclusions).
            q_text_all = " ".join(q.text.lower() for q in resp.questions)
            for bad_q in case.get("forbidden_question_terms", []):
                if bad_q.lower() in q_text_all:
                    forbidden_q_hits += 1
                    findings.append({"id": case_id, "issue": f"forbidden_question:{bad_q}"})

            # Check numeric/currency/operator constraints preserved exactly.
            for exp_c in case.get("expected_constraints", []):
                constraints_total += 1
                if _check_constraint(exp_c, resp.claims):
                    constraints_passed += 1
                else:
                    findings.append({"id": case_id, "issue": f"constraint_miss:{exp_c}"})

            # Check client responsibilities separated from builder tasks.
            client_text = " ".join(i.text.lower() for i in resp.brief.client_responsibilities)
            for term in case.get("expected_client_terms", []):
                client_total += 1
                if term.lower() in client_text:
                    client_passed += 1
                else:
                    findings.append({"id": case_id, "issue": f"client_owner_miss:{term}"})

            # Check no confirmed client-owned claim entered deliverables.
            claim_map = {c.claim_id: c for c in resp.claims}
            assessment_map = {a.claim_id: a for a in resp.assessments}
            for d in resp.deliverables:
                c = claim_map[d.claim_id]
                a = assessment_map[d.claim_id]
                if (
                    c.owner != OwnerType.BUILDER
                    or a.confirmation_status != ConfirmationStatus.CONFIRMED
                ):
                    release_blockers.append({"id": case_id, "issue": "invalid_deliverable_owner"})

            # Check exclusions detected.
            if case.get("expected_has_exclusion"):
                excl_total += 1
                if resp.brief.exclusions:
                    excl_hit += 1
                else:
                    findings.append({"id": case_id, "issue": "exclusion_miss"})

            # Check conflicts precision/recall.
            has_conflict = len(resp.conflicts) > 0
            exp_conflict = bool(case.get("expected_has_conflict"))
            if exp_conflict and has_conflict:
                conflict_tp += 1
                exp_status = case.get("expected_conflict_status")
                if exp_status and not any(cf.status.value == exp_status for cf in resp.conflicts):
                    findings.append({"id": case_id, "issue": f"conflict_status_miss:{exp_status}"})
            elif exp_conflict and not has_conflict:
                conflict_fn += 1
                findings.append({"id": case_id, "issue": "conflict_fn"})
            elif not exp_conflict and has_conflict:
                conflict_fp += 1
                findings.append({"id": case_id, "issue": "conflict_fp"})
            else:
                conflict_tn += 1

            # Check question usefulness.
            if case.get("expected_zero_questions"):
                zero_q_total += 1
                if len(resp.questions) == 0:
                    zero_q_hit += 1
                else:
                    findings.append({"id": case_id, "issue": "unexpected_questions_on_complete"})
            for topic in case.get("expected_question_topics", []):
                q_topics_total += 1
                if topic.lower() in q_text_all:
                    q_topics_hit += 1
                else:
                    findings.append({"id": case_id, "issue": f"question_topic_miss:{topic}"})

        conflict_prec = (
            conflict_tp / (conflict_tp + conflict_fp) if (conflict_tp + conflict_fp) else 1.0
        )
        conflict_rec = (
            conflict_tp / (conflict_tp + conflict_fn) if (conflict_tp + conflict_fn) else 1.0
        )
        split_stats[split] = {
            "count": len(cases),
            "confirmed_evidence_coverage": round(min(coverages) if coverages else 1.0, 4),
            "constraint_preservation_accuracy": (
                round(constraints_passed / constraints_total, 4) if constraints_total else 1.0
            ),
            "client_ownership_accuracy": (
                round(client_passed / client_total, 4) if client_total else 1.0
            ),
            "exclusion_recall": round(excl_hit / excl_total, 4) if excl_total else 1.0,
            "conflict_precision": round(conflict_prec, 4),
            "conflict_recall": round(conflict_rec, 4),
            "question_topic_recall": (
                round(q_topics_hit / q_topics_total, 4) if q_topics_total else 1.0
            ),
            "zero_question_accuracy": (
                round(zero_q_hit / zero_q_total, 4) if zero_q_total else 1.0
            ),
            "forbidden_question_hits": forbidden_q_hits,
            "conflict_confusion": {
                "tp": conflict_tp,
                "fp": conflict_fp,
                "fn": conflict_fn,
                "tn": conflict_tn,
            },
        }

    # First case includes cold-start spaCy load; report steady-state p50/p95 as well.
    steady = all_latencies_ms[1:] if len(all_latencies_ms) > 1 else all_latencies_ms
    sorted_steady = sorted(steady)
    p95_idx = min(len(sorted_steady) - 1, int(len(sorted_steady) * 0.95))

    return {
        "configuration": config_name,
        "splits": split_stats,
        "release_blocker_count": len(release_blockers),
        "release_blockers": release_blockers,
        "finding_count": len(findings),
        "findings": findings,
        "model_invocations": {
            "nli": total_nli,
            "llm": total_llm,
            "llm_input_tokens": total_input_tokens,
            "llm_output_tokens": total_output_tokens,
        },
        "latency_ms": {
            "first_request_cold": all_latencies_ms[0] if all_latencies_ms else 0.0,
            "steady_mean": round(statistics.mean(steady), 3) if steady else 0.0,
            "steady_p95": sorted_steady[p95_idx] if sorted_steady else 0.0,
            "steady_max": max(steady) if steady else 0.0,
        },
    }


def run_benchmark(
    dataset_path: Path = DEFAULT_DATASET_PATH,
    output_path: Path | None = DEFAULT_RESULTS_PATH,
) -> dict[str, Any]:
    """Compare rules-only baseline vs hybrid routing policy (optional models disabled on host)."""
    dataset = load_benchmark_dataset(dataset_path)
    rules_only = evaluate_configuration(
        dataset,
        config_name="rules_only",
        routing_policy=RoutingPolicy(
            enable_semantic_similarity=False,
            enable_nli=False,
            enable_local_llm=False,
        ),
    )
    hybrid_default = evaluate_configuration(
        dataset,
        config_name="hybrid_optional_models_unavailable",
        routing_policy=RoutingPolicy(
            enable_semantic_similarity=False,
            enable_nli=False,
            enable_local_llm=False,
        ),
    )
    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "dataset_size": len(dataset),
        "dev_size": sum(1 for item in dataset if item["split"] == "dev"),
        "holdout_size": sum(1 for item in dataset if item["split"] == "holdout"),
        "configurations": [rules_only, hybrid_default],
    }
    if output_path is not None:
        output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    summary = run_benchmark()
    print(json.dumps(summary, indent=2))
