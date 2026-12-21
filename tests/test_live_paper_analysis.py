import pytest

from analyze_live_paper import analyze_state


def sample_state():
    return {
        "config": {"initial_equity": 1000, "fee_bps": 5, "slippage_bps": 2},
        "cash": 989.5,
        "direction": 1,
        "quantity": 1,
        "entry_price": 100,
        "entry_fee": 0.5,
        "trades": [
            {"net_pnl": 10, "entry_fee": 0.5, "exit_fee": 0.5},
            {"net_pnl": -5, "entry_fee": 0.5, "exit_fee": 0.5},
        ],
        "equity_curve": [
            {"timestamp_ms": 1, "equity": 1000, "mark_price": 100},
            {"timestamp_ms": 2, "equity": 1008, "mark_price": 110},
            {"timestamp_ms": 3, "equity": 1003, "mark_price": 105},
        ],
        "blocked_entries": 1,
        "risk_checks": 4,
        "missed_signals": 2,
    }


def test_analyzer_separates_realized_and_open_pnl():
    report = analyze_state(sample_state())
    assert report["realized_net_pnl"] == 5
    assert report["closed_trades"] == 2
    assert report["win_rate_pct"] == 50
    assert report["open_unrealized_gross_pnl"] == 5
    assert report["open_net_pnl_if_closed_now_estimate"] < 5
    assert report["estimated_net_pnl_if_closed_now"] == pytest.approx(
        5 + report["open_net_pnl_if_closed_now_estimate"]
    )
    assert report["live_orders_enabled"] is False


def test_analyzer_drawdown_and_empty_trade_metrics():
    state = sample_state()
    state["trades"] = []
    report = analyze_state(state)
    assert report["max_drawdown_pct"] == pytest.approx((1008 - 1003) / 1008 * 100)
    assert report["win_rate_pct"] == 0
    assert report["profit_factor"] is None


def test_analyzer_rejects_invalid_initial_equity():
    state = sample_state()
    state["config"]["initial_equity"] = 0
    with pytest.raises(ValueError, match="initial_equity"):
        analyze_state(state)
