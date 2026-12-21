import pytest

from data_engine.edge_discovery import run_walk_forward_edge_discovery, _outcome


def make_candles(count=1800):
    rows = []
    price = 100.0
    for i in range(count):
        # Deterministic alternating swings; valid OHLC bars.
        phase = (i // 12) % 2
        change = 0.003 if phase == 0 else -0.002
        previous = price
        price *= 1 + change
        rows.append({
            "open_time": i * 3_600_000,
            "open": previous,
            "high": max(previous, price) * 1.004,
            "low": min(previous, price) * 0.996,
            "close": price,
            "volume": 100.0,
        })
    return rows


def test_same_candle_target_stop_tie_is_stop_first():
    candles = [
        {"close": 100, "high": 100, "low": 100},
        {"close": 100, "high": 102, "low": 98},
    ]
    assert _outcome(candles, 0, "LONG", 0.01, 0.01, 1) is False


def test_nested_edge_discovery_is_chronological_and_never_places_orders():
    report = run_walk_forward_edge_discovery(
        make_candles(), train_lookback=600, test_size=300,
        targets=(0.005, 0.01), stops=(0.005, 0.01),
        horizons=(3, 6), min_train_trades=10,
        fee_bps=1, slippage_bps=0.5,
    )
    assert report["training_test_windows_disjoint"] is True
    assert report["test_outcome_windows_non_overlapping"] is True
    assert report["forecast"] is False
    assert report["order_placed"] is False
    assert report["candidate_grid_size"] == 8
    for side in ("LONG", "SHORT"):
        assert len(report[side]["folds"]) >= 2
        assert report[side]["out_of_sample"]["trades"] >= 0
        assert set(report[side]["cost_sensitivity"]) == {
            "0.5x", "1.0x", "1.5x", "2.0x"
        }
        for fold in report[side]["folds"]:
            assert 0 < len(fold["top_training_candidates"]) <= 5
            assert len(fold["top_eligible_candidates"]) <= 5
            assert fold["test_signal_range"][0] > fold["training_signal_range"][1]
            assert fold["selection"].get("status") == "NO_TRADE" or (
                fold["selection"]["lower_confidence_bound_net_pct"] > 0
            )


def test_edge_discovery_rejects_invalid_grids_and_short_history():
    with pytest.raises(ValueError, match="not enough candles"):
        run_walk_forward_edge_discovery(
            make_candles(300), train_lookback=200, test_size=100,
            targets=(0.01,), stops=(0.005,), horizons=(24,),
        )
    with pytest.raises(ValueError, match="between 0 and 1"):
        run_walk_forward_edge_discovery(
            make_candles(), train_lookback=600, test_size=300,
            targets=(0,), stops=(0.005,), horizons=(6,),
        )
