import pytest

from data_engine.risk_controls import assess_trade_risk
from data_engine.walk_forward import run_walk_forward


def make_candles(count=320):
    rows = []
    price = 100.0
    for i in range(count):
        price *= 1.002 if (i // 35) % 2 == 0 else 0.998
        rows.append({"open_time": i * 3600000, "open": price * 0.999,
                     "high": price * 1.003, "low": price * 0.997,
                     "close": price, "volume": 100.0})
    return rows


def test_walk_forward_produces_sequential_oos_folds():
    rows = run_walk_forward(make_candles(), train_candles=120, test_candles=48)
    assert len(rows) == 5
    assert rows[0]["test_start_index"] == 120
    assert rows[0]["train_end_index_exclusive"] == 120
    assert rows[1]["test_start_index"] == rows[0]["test_end_index_exclusive"]
    assert all(row["selected_strategy"] in {"sma", "ema", "rsi", "flat"} for row in rows)


def test_walk_forward_uses_flat_when_training_trade_count_is_insufficient():
    rows = run_walk_forward(make_candles(), train_candles=120, test_candles=48,
                            min_train_trades=999)
    assert rows[0]["selected_strategy"] == "flat"
    assert rows[0]["selection_reason"] == "INSUFFICIENT_TRAINING_TRADES"
    assert rows[0]["test_trades"] == 0


def test_walk_forward_rejects_short_history():
    with pytest.raises(ValueError, match="not enough candles"):
        run_walk_forward(make_candles(100))


def test_risk_sizing_is_capped_by_one_x_notional_by_default():
    result = assess_trade_risk(equity=1000, price=100, stop_distance_pct=1)
    assert result["allowed"] is True
    assert result["notional"] == pytest.approx(1000)
    assert result["quantity"] == pytest.approx(10)
    assert result["risk_amount"] == pytest.approx(10)


@pytest.mark.parametrize("kwargs,reason", [
    ({"daily_loss_pct": 2.0}, "DAILY_LOSS_LIMIT"),
    ({"drawdown_pct": 10.0}, "MAX_DRAWDOWN_LIMIT"),
    ({"consecutive_losses": 3}, "LOSS_STREAK_LIMIT"),
])
def test_risk_guard_blocks_at_limits(kwargs, reason):
    result = assess_trade_risk(equity=1000, price=100, stop_distance_pct=1, **kwargs)
    assert result["allowed"] is False
    assert result["reason"] == reason
    assert result["quantity"] == 0


def test_risk_sizing_scales_down_for_wide_stop():
    result = assess_trade_risk(equity=1000, price=100, stop_distance_pct=5,
                               max_notional_multiple=3)
    assert result["notional"] == pytest.approx(100)
    assert result["risk_amount"] == pytest.approx(5)


def test_risk_guard_rejects_invalid_inputs():
    with pytest.raises(ValueError):
        assess_trade_risk(equity=1000, price=100, stop_distance_pct=0)
