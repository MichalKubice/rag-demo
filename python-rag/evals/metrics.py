import math
from statistics import median

from evals.models import EvaluationError


def retrieval_metrics(rows: list[dict], *, k: int) -> dict:
    if k < 1:
        raise EvaluationError("k must be positive")
    recalls, reciprocals = [], []
    for row in rows:
        if not row["answerable"]:
            continue
        relevant = set(row["relevant_chunk_ids"])
        if not relevant:
            raise EvaluationError("Answerable retrieval case requires nonempty relevance")
        ranked = row["retrieved_chunk_ids"][:k]
        recalls.append(len(relevant.intersection(ranked)) / len(relevant))
        reciprocals.append(next((1 / rank for rank, chunk_id in enumerate(ranked, 1) if chunk_id in relevant), 0))
    return {"k": k, "answerable_cases": len(recalls),
            "recall_at_k": sum(recalls) / len(recalls) if recalls else None,
            "mrr_at_k": sum(reciprocals) / len(reciprocals) if reciprocals else None}


def refusal_metrics(rows: list[dict]) -> dict:
    unknown = [row for row in rows if not row["answerable"]]
    reviewed = [row for row in unknown if row.get("manual_refusal_correct") is not None]
    return {"unanswerable_cases": len(unknown), "manually_reviewed": len(reviewed),
            "correct_refusals": sum(row["manual_refusal_correct"] for row in reviewed) if reviewed else None,
            "refusal_accuracy": sum(row["manual_refusal_correct"] for row in reviewed) / len(reviewed) if reviewed else None,
            "model_declared_insufficient": sum(bool((row.get("response") or {}).get("insufficient_evidence")) for row in unknown)}


def latency_metrics(rows: list[dict]) -> dict:
    times = sorted(row["latency_ms"] for row in rows)
    return {"median_ms": median(times) if times else None,
            "p95_ms": times[max(0, math.ceil(0.95 * len(times)) - 1)] if times else None}
