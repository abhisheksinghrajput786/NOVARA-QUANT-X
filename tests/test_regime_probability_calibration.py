from data_engine.regime_probability_calibration import run_regime_probability_calibration


def make_candles(count=900):
    rows = []
    price = 100.0
    for i in range(count):
        # Alternating trends create more than one directional regime.
        phase = (i // 80) % 2
        price *= 1.001 if phase == 0 else 0.999
        rows.append({
            "open_time": i * 3_600_000,
            "open": price * 0.999,
            "high": price * 1.012,
            "low": price * 0.992,
            "close": price,
            "volume": 100 + (i % 13),
        })
    return rows


def test_regime_calibration_reports_both_sides_and_past_only_rules():
    report = run_regime_probability_calibration(
        make_candles(), start_index=500, lookback=450, horizon=5,
        min_samples=2, ema_period=10, slope_lookback=2,
        trend_threshold_pct=0.01, volatility_period=5, volatility_history=10,
    )
    assert report["training_examples_strictly_prior"] is True
    assert report["test_outcome_windows_non_overlapping"] is True
    assert report["forecast"] is False
    assert report["order_placed"] is False
    for side in ("LONG", "SHORT"):
        side_report = report[side]
        assert "overall" in side_report
        assert "by_regime" in side_report
        assert side_report["test_outcome_windows_non_overlapping"] is True
        for regime, metrics in side_report["by_regime"].items():
            assert regime != "UNKNOWN"
            assert metrics["evaluated_signals"] >= 1
            assert 0 <= metrics["brier_score"] <= 1


def test_regime_calibration_rejects_no_future_window():
    import pytest
    with pytest.raises(ValueError, match="no future evaluation"):
        run_regime_probability_calibration(
            make_candles(100), start_index=99, horizon=5,
            ema_period=10, volatility_period=5, volatility_history=10,
        )


def test_regime_calibration_uses_labelled_global_fallback_when_groups_are_sparse():
    report = run_regime_probability_calibration(
        make_candles(), start_index=500, lookback=450, horizon=5,
        min_samples=50, ema_period=10, slope_lookback=2,
        trend_threshold_pct=0.01, volatility_period=5, volatility_history=10,
    )
    for side in ("LONG", "SHORT"):
        side_report = report[side]
        assert side_report["training_match_counts"]["all_prior_regimes_baseline"] > 0
        assert sum(side_report["training_match_counts"].values()) == side_report["overall"]["evaluated_signals"]
        assert side_report["overall"]["evaluated_signals"] > 0
        for regime_report in side_report["by_regime"].values():
            assert sum(regime_report["training_match_counts"].values()) == regime_report["evaluated_signals"]



def test_profitability_audit_partitions_signals_by_tier_and_period():
    report = run_regime_probability_calibration(
        make_candles(), start_index=500, lookback=450, horizon=5,
        min_samples=2, fee_bps=5, slippage_bps=2,
        ema_period=10, slope_lookback=2,
        trend_threshold_pct=0.01, volatility_period=5, volatility_history=10,
    )
    for side in ("LONG", "SHORT"):
        side_report = report[side]
        audit = side_report["profitability_audit"]
        assert sum(
            item["evaluated_signals"]
            for item in audit["by_training_match"].values()
        ) == side_report["overall"]["evaluated_signals"]
        assert sum(
            item["evaluated_signals"]
            for item in audit["by_evaluation_period"].values()
        ) == side_report["overall"]["evaluated_signals"]
        assert set(audit["cost_sensitivity"]) == {"0.5x", "1.0x", "1.5x", "2.0x"}
        assert audit["cost_sensitivity"]["1.0x"]["round_trip_cost_pct"] == 0.14
        for scenario in audit["cost_sensitivity"].values():
            assert 0 < scenario["break_even_win_rate"] < 1
