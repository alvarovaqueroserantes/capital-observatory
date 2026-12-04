"""Evaluation harness for any experimental forecast or pattern signal.

Pure, deterministic helpers that enforce point-in-time discipline and penalize
backtest overfitting before a result may be shown. None of this proves an edge;
it exists to make unsupported performance claims harder to make by accident.

References: Bailey & Lopez de Prado (Deflated Sharpe Ratio, 2014; Probability of
Backtest Overfitting, 2015). Implementations here are simplified and documented
as such.
"""

from __future__ import annotations

import math
import statistics
from itertools import combinations

_NORMAL = statistics.NormalDist()


def sharpe_ratio(returns: list[float], periods_per_year: float = 1.0) -> float:
    """Annualized sample Sharpe ratio (risk-free rate assumed zero)."""
    if len(returns) < 2:
        raise ValueError("returns must contain at least two observations")
    deviation = statistics.stdev(returns)
    if deviation == 0:
        return 0.0
    return statistics.fmean(returns) / deviation * math.sqrt(periods_per_year)


def deflated_sharpe_ratio(
    observed_sharpe: float,
    n_trials: int,
    trial_sharpe_variance: float,
    n_observations: int,
    skew: float = 0.0,
    kurtosis: float = 3.0,
) -> float:
    """Probability the observed Sharpe exceeds the expected max under the null.

    ``n_trials`` is the number of independent configurations tried, and
    ``trial_sharpe_variance`` the variance of their Sharpe ratios. Reporting a
    Sharpe without both is an overfitting risk.
    """
    if n_trials < 1:
        raise ValueError("n_trials must be at least 1")
    if n_observations < 2:
        raise ValueError("n_observations must be at least 2")
    if trial_sharpe_variance < 0:
        raise ValueError("trial_sharpe_variance must not be negative")
    if n_trials == 1:
        expected_max = 0.0
    else:
        euler = 0.5772156649015329
        expected_max = math.sqrt(trial_sharpe_variance) * (
            (1 - euler) * _NORMAL.inv_cdf(1 - 1 / n_trials)
            + euler * _NORMAL.inv_cdf(1 - 1 / (n_trials * math.e))
        )
    denominator = math.sqrt(
        max(1e-12, 1 - skew * observed_sharpe + (kurtosis - 1) / 4 * observed_sharpe ** 2)
    )
    z = (observed_sharpe - expected_max) * math.sqrt(n_observations - 1) / denominator
    return _NORMAL.cdf(z)


def purged_kfold_indices(
    n_samples: int, n_splits: int, embargo: int = 0
) -> list[tuple[list[int], list[int]]]:
    """Contiguous test folds with an embargo gap removed from each train set.

    A simplified purged k-fold: each test block is contiguous, and ``embargo``
    samples on either side are excluded from training to reduce leakage.
    """
    if n_samples < 2:
        raise ValueError("n_samples must be at least 2")
    if not 2 <= n_splits <= n_samples:
        raise ValueError("n_splits must be between 2 and n_samples")
    if isinstance(embargo, bool) or not isinstance(embargo, int) or embargo < 0:
        raise ValueError("embargo must be a non-negative integer")
    indices = list(range(n_samples))
    base, remainder = divmod(n_samples, n_splits)
    splits: list[tuple[list[int], list[int]]] = []
    start = 0
    for fold in range(n_splits):
        size = base + (1 if fold < remainder else 0)
        test = indices[start:start + size]
        low = start - embargo
        high = start + size + embargo
        train = [i for i in indices if i < low or i >= high]
        splits.append((train, test))
        start += size
    return splits


def probability_of_backtest_overfitting(
    performance: list[list[float]], n_splits: int = 8
) -> float:
    """Combinatorially Symmetric Cross-Validation estimate of overfitting.

    ``performance`` is a time x trial matrix of per-period returns. The matrix is
    split into ``n_splits`` contiguous blocks; for each half-in/half-out
    combination the in-sample best trial is ranked out-of-sample. PBO is the
    fraction of combinations where that trial lands in the bottom half. ~0.5 is
    consistent with noise; lower means the in-sample winner tended to hold up.
    """
    if not performance or not performance[0]:
        raise ValueError("performance matrix must not be empty")
    columns = len(performance[0])
    if any(len(row) != columns for row in performance):
        raise ValueError("performance matrix must be rectangular")
    if n_splits < 2 or n_splits % 2 != 0:
        raise ValueError("n_splits must be an even integer of at least 2")
    rows = len(performance)
    block = rows // n_splits
    if block < 2:
        raise ValueError("not enough rows per block for the requested n_splits")
    usable = block * n_splits

    def column_sharpe(rows_index: list[int], column: int) -> float:
        values = [performance[i][column] for i in rows_index]
        deviation = statistics.stdev(values) if len(values) > 1 else 0.0
        if deviation == 0:
            return 0.0
        return statistics.fmean(values) / deviation

    blocks = list(range(n_splits))
    combos = list(combinations(blocks, n_splits // 2))
    below_median = 0
    for in_sample in combos:
        in_set = set(in_sample)
        is_index = [i for b in in_sample for i in range(b * block, (b + 1) * block)]
        oos_index = [
            i for b in blocks if b not in in_set
            for i in range(b * block, (b + 1) * block)
        ]
        is_scores = [column_sharpe(is_index, c) for c in range(columns)]
        best = max(range(columns), key=lambda c: is_scores[c])
        oos_scores = [column_sharpe(oos_index, c) for c in range(columns)]
        rank = sum(1 for c in range(columns) if oos_scores[c] <= oos_scores[best])
        if rank / columns <= 0.5:
            below_median += 1
    return below_median / len(combos)
