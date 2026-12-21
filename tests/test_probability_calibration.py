from data_engine.probability_calibration import run_probability_walk_forward_calibration


def make_candles(count=900):
    rows = []
    for i in range(count):
        close = 100 + (i % 20) * 0.1
        rows.append({
            "open_time": i * 3_600_000,
            "open": close,
            "high": close * 1.02,
            "low": close * 0.99,
            "close": close,
            "volume": 100 + (i % 7),
        })
    return rows


def test_calibration_is_chronological_and_reports_both_sides():
    result = run_probability_walk_forward_calibration(
        make_candles(), start_index=500, lookback=450, horizon=5,
        min_samples=5, target_pct=0.01, stop_pct=0.005,
    )
    assert result["training_examples_strictly_prior"] is True
    assert result["test_outcome_windows_non_overlapping"] is True
    for side in ("LONG", "SHORT"):
        report = result[side]
        assert report["test_outcome_windows_non_overlapping"] is True
        assert report["evaluated_signals"] > 0
        assert 0 <= report["brier_score"] <= 1
        assert 0 <= report["calibration_error"] <= 1
        assert all(a["signal_index"] < b["signal_index"] for a, b in zip(report["records"], report["records"][1:]))


def test_calibration_rejects_invalid_start_index():
    import pytest
    with pytest.raises(ValueError, match="no future evaluation"):
        run_probability_walk_forward_calibration(make_candles(100), start_index=99, horizon=5)
