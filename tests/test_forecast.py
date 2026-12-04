import pytest

from observatory import forecast


def _series():
    return [
        {"period_end_at": "2026-03-31", "holdings": [
            {"key": "A", "value": 600}, {"key": "B", "value": 400}]},
        {"period_end_at": "2026-06-30", "holdings": [
            {"key": "A", "value": 700}, {"key": "C", "value": 300}]},
        {"period_end_at": "2026-09-30", "holdings": [
            {"key": "A", "value": 800}, {"key": "C", "value": 200}]},
    ]


def test_weight_vector_normalizes():
    weights = forecast.weight_vector([{"key": "A", "value": 3}, {"key": "B", "value": 1}])
    assert weights == {"A": 0.75, "B": 0.25}
    with pytest.raises(ValueError, match="positive"):
        forecast.weight_vector([{"key": "A", "value": 0}])


def test_predictors_and_l1_error():
    prev = {"A": 0.6, "B": 0.4}
    assert forecast.persistence_predict(prev) == prev
    momentum = forecast.momentum_predict({"A": 0.5, "B": 0.5}, prev)
    assert abs(sum(momentum.values()) - 1.0) < 1e-9
    assert forecast.l1_error({"A": 1.0}, {"A": 0.5}) == pytest.approx(0.5)
    assert forecast.l1_error({"A": 1.0}, {"B": 1.0}) == pytest.approx(2.0)


def test_uniform_predict():
    assert forecast.uniform_predict({"A": 0.7, "B": 0.3}) == {"A": 0.5, "B": 0.5}
    with pytest.raises(ValueError, match="empty"):
        forecast.uniform_predict({})


def test_walk_forward_splits_are_chronological():
    assert forecast.walk_forward_splits(4, min_train=2) == [2, 3]
    with pytest.raises(ValueError, match="n_snapshots"):
        forecast.walk_forward_splits(0)


def test_evaluate_uses_only_prior_snapshots(monkeypatch):
    monkeypatch.setattr(forecast.trends, "captured_13f_series", lambda cik, as_of=None, max_filings=8: _series())
    result = forecast.evaluate("1067983")
    assert result["quarters"] == 1
    assert result["rows"][0]["period"] == "2026-09-30"
    assert "mean_persistence_l1" in result
    assert result["best_baseline"] in {"persistence", "momentum", "uniform"}
    assert "not investment advice" in result["notice"].lower()


def test_evaluate_handles_insufficient_history(monkeypatch):
    monkeypatch.setattr(forecast.trends, "captured_13f_series", lambda cik, as_of=None, max_filings=8: _series()[:1])
    result = forecast.evaluate("1067983")
    assert result["quarters"] == 0


def test_solve_gaussian_elimination():
    assert forecast._solve([[2.0, 1.0], [1.0, 3.0]], [1.0, 2.0]) == pytest.approx([0.2, 0.6])


def test_learned_predict_returns_normalized_weights():
    history = [
        {"A": 0.6, "B": 0.4},
        {"A": 0.7, "B": 0.3},
        {"A": 0.8, "B": 0.2},
    ]
    predicted = forecast.learned_predict(history)
    assert set(predicted) == {"A", "B"}
    assert sum(predicted.values()) == pytest.approx(1.0)
    with pytest.raises(ValueError, match="three snapshots"):
        forecast.learned_predict(history[:2])


def _long_series():
    return [
        {"period_end_at": f"2026-{m:02d}-30", "holdings": [
            {"key": "A", "value": 600 + m}, {"key": "B", "value": 400}]}
        for m in range(3, 9)
    ]


def test_evaluate_learned_compares_against_persistence(monkeypatch):
    monkeypatch.setattr(forecast.trends, "captured_13f_series", lambda cik, as_of=None, max_filings=12: _long_series())
    result = forecast.evaluate_learned("1067983", max_filings=12, min_train=4)
    assert result["quarters"] >= 1
    assert "mean_persistence_l1" in result and "mean_learned_l1" in result
    assert isinstance(result["learned_beats_persistence"], bool)
    assert "not investment advice" in result["notice"].lower()


def test_forecast_next_returns_baselines(monkeypatch):
    monkeypatch.setattr(forecast.trends, "captured_13f_series", lambda cik, as_of=None, max_filings=8: _series())
    result = forecast.forecast_next("1067983")
    assert result["latest_top"][0]["key"] == "A"
    assert set(result["momentum_next"]) <= {"A", "C"}
    assert result["notice"]
