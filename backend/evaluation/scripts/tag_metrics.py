"""One-to-one set scoring; no models, database or external calls."""
from __future__ import annotations

from statistics import mean
from math import isfinite

from evaluation.scripts._common import f1


def maximum_matches(scores: list[list[float]], threshold: float) -> int:
    """Maximum-cardinality bipartite matching above the inclusive threshold.

    Each prediction and reference can contribute at most one true positive.
    Augmenting paths avoid the undercount produced by greedy pair selection.
    """
    owners: dict[int, int] = {}

    def assign(prediction: int, visited: set[int]) -> bool:
        for reference, score in enumerate(scores[prediction]):
            if not isfinite(score) or score < threshold or reference in visited:
                continue
            visited.add(reference)
            if reference not in owners or assign(owners[reference], visited):
                owners[reference] = prediction
                return True
        return False

    return sum(assign(prediction, set()) for prediction in range(len(scores)))


def summarize_counts(rows: list[tuple[int, int, int]]) -> dict:
    """Rows are (TP, unique prediction count, unique reference count).

    Macro means the unweighted mean over documents, not over tag classes.
    Empty denominators score zero. No documents yields unavailable metrics.
    """
    if not rows:
        return {"n": 0, "macro": None, "micro": None}
    ps = [tp / predicted if predicted else 0.0 for tp, predicted, _ in rows]
    rs = [tp / gold if gold else 0.0 for tp, _, gold in rows]
    tp = sum(row[0] for row in rows)
    predicted = sum(row[1] for row in rows)
    gold = sum(row[2] for row in rows)
    p = tp / predicted if predicted else 0.0
    r = tp / gold if gold else 0.0
    return {
        "n": len(rows),
        "macro": {"precision": mean(ps), "recall": mean(rs),
                  "f1": mean(f1(p, r) for p, r in zip(ps, rs))},
        "micro": {"precision": p, "recall": r, "f1": f1(p, r),
                  "tp": tp, "fp": predicted - tp, "fn": gold - tp},
    }
