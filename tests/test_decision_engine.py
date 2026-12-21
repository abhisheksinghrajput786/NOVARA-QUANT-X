import pytest

from data_engine.decision_engine import align_candidate_signals


def candidate(timeframe, side, open_time):
    return {"timeframe": timeframe, "side": side, "signal_open_time": open_time}


def test_agreeing_timeframes_produce_long_decision():
    result = align_candidate_signals([
        candidate("5m", "LONG", 3_300_000),
        candidate("1h", "LONG", 0),
    ], as_of_ms=3_600_000)
    assert result["decision"] == "LONG"
    assert result["reason"] == "multi_timeframe_agreement"
    assert result["live_execution"] is False


def test_conflicting_timeframes_default_to_no_trade():
    result = align_candidate_signals([
        candidate("5m", "LONG", 3_300_000),
        candidate("1h", "SHORT", 0),
    ], as_of_ms=3_600_000, min_agreement=0.8)
    assert result["decision"] == "NO_TRADE"
    assert result["reason"] == "conflicting_timeframe_signals"


def test_incomplete_and_stale_candidates_are_excluded():
    result = align_candidate_signals([
        candidate("5m", "LONG", 3_300_000),
        candidate("1h", "LONG", 3_600_000),
    ], as_of_ms=3_600_000)
    assert result["decision"] == "NO_TRADE"
    assert result["excluded_candidates"][0]["reason"] == "candle_not_closed"


def test_insufficient_number_of_timeframes_means_no_trade():
    result = align_candidate_signals([
        candidate("1h", "LONG", 0),
    ], as_of_ms=3_600_000)
    assert result["decision"] == "NO_TRADE"


def test_rejects_duplicate_timeframes_and_invalid_agreement():
    with pytest.raises(ValueError, match="duplicate candidate timeframe"):
        align_candidate_signals([
            candidate("5m", "LONG", 0), candidate("5m", "LONG", 300_000)
        ], as_of_ms=600_000)
    with pytest.raises(ValueError, match="min_agreement"):
        align_candidate_signals([], as_of_ms=0, min_agreement=0.5)


def test_excludes_stale_candidates():
    result = align_candidate_signals([
        candidate("5m", "LONG", 0),
        candidate("1h", "LONG", 0),
    ], as_of_ms=900_000)
    assert result["excluded_candidates"][0]["reason"] == "stale_candidate"
