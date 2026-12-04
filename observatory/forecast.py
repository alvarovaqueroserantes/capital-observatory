"""Point-in-time, deterministic forecasting baselines over captured 13F snapshots.

This is deliberately conservative. It builds weight vectors from the captured
13F history, evaluates simple predictors (persistence, momentum, uniform) with a
chronological walk-forward that never uses a later snapshot, and reports the
result honestly. It does **not** claim a trading edge: there are no prices or
returns here, so the target is next-quarter weights, not profit. Any learned
model must beat persistence under the evaluation harness before it is shown.
"""

from __future__ import annotations

from . import trends

NOT_VALIDATED = (
    "Deterministic baseline over disclosed holdings only. Predicting next-quarter "
    "weights is not a return forecast, not investment advice, and no edge is claimed."
)

LIMITATIONS = [
    "13F is a delayed (up to 45 days) long-only snapshot; weights are not returns.",
    "There are no prices or transaction costs in this layer, so no profit is measured.",
    "Samples are short (a handful of quarter-ends per manager); treat results as a harness.",
]


def weight_vector(holdings: list[dict]) -> dict[str, float]:
    total = sum(item["value"] for item in holdings)
    if total <= 0:
        raise ValueError("holdings total value must be positive")
    return {item["key"]: item["value"] / total for item in holdings}


def snapshot_weights(series: list[dict]) -> list[dict]:
    return [weight_vector(snapshot["holdings"]) for snapshot in series if snapshot["holdings"]]


def walk_forward_splits(n_snapshots: int, min_train: int = 2) -> list[int]:
    """Indices of test snapshots, each predicted from strictly earlier data."""
    if n_snapshots < 1:
        raise ValueError("n_snapshots must be at least 1")
    if min_train < 1:
        raise ValueError("min_train must be at least 1")
    return list(range(min_train, n_snapshots))


def persistence_predict(previous: dict[str, float]) -> dict[str, float]:
    return dict(previous)


def momentum_predict(previous2: dict[str, float], previous: dict[str, float]) -> dict[str, float]:
    raw = {}
    for key, weight in previous.items():
        delta = weight - previous2.get(key, 0.0)
        raw[key] = max(0.0, weight + delta)
    total = sum(raw.values())
    if total <= 0:
        return dict(previous)
    return {key: value / total for key, value in raw.items()}


def uniform_predict(previous: dict[str, float]) -> dict[str, float]:
    if not previous:
        raise ValueError("previous weights must not be empty")
    share = 1.0 / len(previous)
    return {key: share for key in previous}


def l1_error(predicted: dict[str, float], actual: dict[str, float]) -> float:
    keys = set(predicted) | set(actual)
    return sum(abs(predicted.get(key, 0.0) - actual.get(key, 0.0)) for key in keys)


def evaluate(cik: str, max_filings: int = 8) -> dict:
    """Walk-forward comparison of the baselines; lower L1 is better."""
    series = trends.captured_13f_series(cik, max_filings=max_filings)
    weights = snapshot_weights(series)
    rows = []
    for index in walk_forward_splits(len(weights), min_train=2):
        actual = weights[index]
        rows.append({
            "period": series[index]["period_end_at"],
            "persistence_l1": round(l1_error(persistence_predict(weights[index - 1]), actual), 6),
            "momentum_l1": round(l1_error(momentum_predict(weights[index - 2], weights[index - 1]), actual), 6),
            "uniform_l1": round(l1_error(uniform_predict(weights[index - 1]), actual), 6),
        })
    if not rows:
        return {"cik": cik, "quarters": 0, "note": "not enough captured snapshots to evaluate"}
    persistence = sum(row["persistence_l1"] for row in rows) / len(rows)
    momentum = sum(row["momentum_l1"] for row in rows) / len(rows)
    uniform = sum(row["uniform_l1"] for row in rows) / len(rows)
    return {
        "cik": cik,
        "quarters": len(rows),
        "mean_persistence_l1": round(persistence, 6),
        "mean_momentum_l1": round(momentum, 6),
        "mean_uniform_l1": round(uniform, 6),
        "best_baseline": min(
            (("persistence", persistence), ("momentum", momentum), ("uniform", uniform)),
            key=lambda item: item[1],
        )[0],
        "rows": rows,
        "limitations": LIMITATIONS,
        "notice": NOT_VALIDATED,
    }


def _solve(matrix: list[list[float]], vector: list[float]) -> list[float]:
    """Solve a small linear system by Gaussian elimination with pivoting."""
    n = len(vector)
    a = [row[:] + [vector[i]] for i, row in enumerate(matrix)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(a[r][col]))
        if abs(a[pivot][col]) < 1e-12:
            raise ValueError("singular system")
        a[col], a[pivot] = a[pivot], a[col]
        for row in range(n):
            if row == col:
                continue
            factor = a[row][col] / a[col][col]
            for k in range(col, n + 1):
                a[row][k] -= factor * a[col][k]
    return [a[i][n] / a[i][i] for i in range(n)]


def _learning_samples(history: list[dict]) -> tuple[list[list[float]], list[float]]:
    samples: list[list[float]] = []
    targets: list[float] = []
    for index in range(1, len(history) - 1):
        previous, current, nxt = history[index - 1], history[index], history[index + 1]
        for key, weight in current.items():
            prior = previous.get(key, 0.0)
            samples.append([weight, weight - prior, 1.0])
            targets.append(nxt.get(key, 0.0))
    return samples, targets


def _ridge(samples: list[list[float]], targets: list[float], alpha: float = 1.0) -> list[float]:
    n = len(samples[0])
    xtx = [[0.0] * n for _ in range(n)]
    xty = [0.0] * n
    for x, y in zip(samples, targets):
        for i in range(n):
            xty[i] += x[i] * y
            for j in range(n):
                xtx[i][j] += x[i] * x[j]
    for i in range(n):
        xtx[i][i] += alpha
    return _solve(xtx, xty)


def learned_predict(history: list[dict], alpha: float = 1.0) -> dict[str, float]:
    """Ridge prediction of the next weights from the manager's own history."""
    if len(history) < 3:
        raise ValueError("at least three snapshots are required to learn")
    samples, targets = _learning_samples(history)
    if not samples:
        raise ValueError("no learnable samples")
    weights = _ridge(samples, targets, alpha=alpha)
    latest, previous = history[-1], history[-2]
    predicted = {}
    for key, weight in latest.items():
        delta = weight - previous.get(key, 0.0)
        predicted[key] = max(0.0, weights[0] * weight + weights[1] * delta + weights[2])
    total = sum(predicted.values())
    if total <= 0:
        return dict(latest)
    return {key: value / total for key, value in predicted.items()}


def evaluate_learned(cik: str, max_filings: int = 12, min_train: int = 4, alpha: float = 1.0) -> dict:
    """Walk-forward: does a learned ridge baseline beat persistence?"""
    series = trends.captured_13f_series(cik, max_filings=max_filings)
    weights = snapshot_weights(series)
    rows = []
    for index in range(max(min_train, 3), len(weights)):
        try:
            predicted = learned_predict(weights[:index], alpha=alpha)
        except ValueError:
            continue
        actual = weights[index]
        rows.append({
            "period": series[index]["period_end_at"],
            "persistence_l1": round(l1_error(persistence_predict(weights[index - 1]), actual), 6),
            "learned_l1": round(l1_error(predicted, actual), 6),
        })
    if not rows:
        return {"cik": cik, "quarters": 0, "note": "not enough captured snapshots to evaluate a learned model"}
    mean_persistence = sum(row["persistence_l1"] for row in rows) / len(rows)
    mean_learned = sum(row["learned_l1"] for row in rows) / len(rows)
    return {
        "cik": cik,
        "quarters": len(rows),
        "mean_persistence_l1": round(mean_persistence, 6),
        "mean_learned_l1": round(mean_learned, 6),
        "learned_beats_persistence": mean_learned < mean_persistence,
        "rows": rows,
        "limitations": LIMITATIONS + [
            "A learned model that does not beat persistence is not shown as a signal.",
        ],
        "notice": NOT_VALIDATED,
    }


def forecast_next(cik: str, max_filings: int = 8, top_n: int = 5) -> dict:
    """Naive next-quarter weight baselines from the latest two snapshots."""
    series = trends.captured_13f_series(cik, max_filings=max_filings)
    weights = snapshot_weights(series)
    if len(weights) < 2:
        raise ValueError("at least two captured snapshots are required")
    latest = weights[-1]
    momentum = momentum_predict(weights[-2], latest)
    top = sorted(latest.items(), key=lambda item: item[1], reverse=True)[:top_n]
    return {
        "cik": cik,
        "as_of_period": series[-1]["period_end_at"],
        "latest_top": [{"key": key, "weight": round(value, 6)} for key, value in top],
        "persistence_next": {key: round(value, 6) for key, value in latest.items()},
        "momentum_next": {key: round(value, 6) for key, value in momentum.items()},
        "method": "naive persistence and momentum baselines over disclosed 13F weights",
        "limitations": LIMITATIONS,
        "notice": NOT_VALIDATED,
    }
