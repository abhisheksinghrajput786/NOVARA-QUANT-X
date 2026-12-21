import pytest

from data_engine.order_flow import analyze_order_flow


def sample_inputs():
    book = {
        "bids": [["99.9", "10"], ["99.8", "5"]],
        "asks": [["100.1", "4"], ["100.2", "3"]],
    }
    trades = [
        {"price": "100", "qty": "2", "quoteQty": "200", "isBuyerMaker": False},
        {"price": "100", "qty": "1", "quoteQty": "100", "isBuyerMaker": True},
    ]
    candles = [{
        "open": 99, "high": 101, "low": 98, "close": 100,
        "volume": 20, "taker_buy_base_volume": 12,
    }]
    oi = [{"sumOpenInterest": "100"}, {"sumOpenInterest": "110"}]
    funding = [{"fundingRate": "0.0006"}]
    return book, trades, candles, oi, funding


def test_order_flow_splits_aggressive_buy_and_sell_correctly():
    book, trades, candles, oi, funding = sample_inputs()
    report = analyze_order_flow(
        book, trades, candles, open_interest_history=oi, funding_history=funding
    )
    flow = report["executed_trade_flow"]
    assert flow["buy_taker_notional"] == 200
    assert flow["sell_taker_notional"] == 100
    assert flow["delta_notional"] == 100
    assert report["derivatives_context"]["open_interest_change_pct"] == pytest.approx(10)
    assert report["candle_context"]["taker_buy_volume_ratio_if_available"] == 0.6
    assert report["order_placed"] is False


def test_order_book_band_imbalance_and_wall_levels():
    book, trades, candles, oi, funding = sample_inputs()
    report = analyze_order_flow(book, trades, candles)
    assert report["order_book"]["depth_by_band_bps"]["10"]["imbalance"] > 0
    assert report["order_book"]["largest_visible_levels"][0]["side"] == "bid"
    assert report["causal_proof"] is False


def test_order_flow_rejects_crossed_or_empty_book():
    import pytest
    book, trades, candles, oi, funding = sample_inputs()
    with pytest.raises(ValueError, match="crossed"):
        analyze_order_flow({"bids": [["101", "1"]], "asks": [["100", "1"]]}, trades, candles)
    with pytest.raises(ValueError, match="at least one valid bid"):
        analyze_order_flow({"bids": [], "asks": [["100", "1"]]}, trades, candles)
