from data_engine.entry_edge_discovery import run_entry_edge_discovery


def make_candles(count=1800):
    rows = []
    price = 100.0
    for i in range(count):
        phase = (i // 12) % 2
        change = 0.003 if phase == 0 else -0.002
        previous = price
        price *= 1 + change
        rows.append({
            "open_time": i * 3_600_000, "open": previous,
            "high": max(previous, price) * 1.004,
            "low": min(previous, price) * 0.996,
            "close": price, "volume": 100.0 + (i % 7) * 10,
        })
    return rows


def test_entry_discovery_is_chronological_and_research_only():
    report = run_entry_edge_discovery(
        make_candles(), train_lookback=600, test_size=300,
        horizon=6, min_train_trades=10, fee_bps=1, slippage_bps=0.5,
    )
    assert report["training_test_windows_disjoint"] is True
    assert report["test_outcome_windows_non_overlapping"] is True
    assert report["features_use_signal_candle_and_prior_data_only"] is True
    assert report["forecast"] is False
    assert report["order_placed"] is False
    for side in ("LONG", "SHORT"):
        assert len(report[side]["folds"]) >= 2
        for fold in report[side]["folds"]:
            assert fold["candidate_filters"] >= 10
            assert 0 < len(fold["top_training_filters"]) <= 8
            assert fold["test_signal_range"][0] > fold["training_signal_range"][1]
            assert fold["selection"].get("status") == "NO_TRADE" or (
                fold["selection"]["lower_confidence_bound_net_pct"] > 0
            )


def test_entry_discovery_rejects_invalid_parameters():
    import pytest
    with pytest.raises(ValueError, match="target_pct and stop_pct"):
        run_entry_edge_discovery(make_candles(), train_lookback=600,
                                 test_size=300, target_pct=0, horizon=6)
    with pytest.raises(ValueError, match="not enough candles"):
        run_entry_edge_discovery(make_candles(300), train_lookback=200,
                                 test_size=100, horizon=6)
