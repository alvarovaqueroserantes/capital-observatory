import math

import pytest

from observatory import evaluation


def test_sharpe_ratio_basic_properties():
    assert evaluation.sharpe_ratio([0.01, 0.01, 0.01]) == 0.0
    positive = evaluation.sharpe_ratio([0.02, 0.01, 0.03, 0.015])
    assert positive > 0
    scaled = evaluation.sharpe_ratio([0.02, 0.01, 0.03, 0.015], periods_per_year=252)
    assert scaled == pytest.approx(positive * math.sqrt(252))
    with pytest.raises(ValueError, match="at least two"):
        evaluation.sharpe_ratio([0.01])


def test_deflated_sharpe_penalizes_more_trials():
    common = dict(observed_sharpe=0.5, trial_sharpe_variance=0.25, n_observations=60)
    few = evaluation.deflated_sharpe_ratio(n_trials=1, **common)
    many = evaluation.deflated_sharpe_ratio(n_trials=1000, **common)
    assert 0.0 <= many < few <= 1.0
    assert few > 0.5


def test_deflated_sharpe_validates_inputs():
    with pytest.raises(ValueError, match="n_trials"):
        evaluation.deflated_sharpe_ratio(1.0, 0, 0.01, 100)
    with pytest.raises(ValueError, match="n_observations"):
        evaluation.deflated_sharpe_ratio(1.0, 1, 0.01, 1)
    with pytest.raises(ValueError, match="trial_sharpe_variance"):
        evaluation.deflated_sharpe_ratio(1.0, 2, -0.1, 100)


def test_purged_kfold_covers_all_and_embargoes_train():
    splits = evaluation.purged_kfold_indices(20, n_splits=4, embargo=1)
    assert len(splits) == 4
    all_test = sorted(index for _train, test in splits for index in test)
    assert all_test == list(range(20))
    for train, test in splits:
        assert not set(train) & set(test)
        # No training index sits within the embargo band of the test block.
        assert all(index < test[0] - 1 or index > test[-1] + 1 for index in train)


def test_purged_kfold_validates_inputs():
    with pytest.raises(ValueError, match="n_samples"):
        evaluation.purged_kfold_indices(1, 2)
    with pytest.raises(ValueError, match="n_splits"):
        evaluation.purged_kfold_indices(10, 1)
    with pytest.raises(ValueError, match="embargo"):
        evaluation.purged_kfold_indices(10, 2, embargo=-1)


def _regime_matrix():
    first = [[0.03, -0.01], [0.01, -0.03]] * 4   # block 0: col0 good, col1 bad
    second = [[-0.01, 0.03], [-0.03, 0.01]] * 4  # block 1: col0 bad, col1 good
    return first + second


def test_pbo_is_low_when_the_in_sample_winner_persists():
    persistent = [[0.03, -0.01], [0.01, -0.03]] * 8  # col0 best everywhere
    assert evaluation.probability_of_backtest_overfitting(persistent, n_splits=2) == 0.0


def test_pbo_is_high_when_the_in_sample_winner_reverses():
    assert evaluation.probability_of_backtest_overfitting(_regime_matrix(), n_splits=2) == 1.0


def test_pbo_validates_inputs():
    with pytest.raises(ValueError, match="rectangular"):
        evaluation.probability_of_backtest_overfitting([[0.1, 0.2], [0.1]])
    with pytest.raises(ValueError, match="even integer"):
        evaluation.probability_of_backtest_overfitting([[0.1, 0.2]] * 8, n_splits=3)
