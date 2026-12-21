import json

from data_engine.live_paper import LivePaperAccount


def candles_from_prices(prices, start=0):
    return [
        {"open_time": (start + i) * 60000, "close_time": (start + i + 1) * 60000 - 1,
         "open": p, "high": p + 1, "low": p - 1, "close": p, "volume": 10}
        for i, p in enumerate(prices)
    ]


def test_live_paper_account_processes_signal_and_persists(tmp_path):
    history = candles_from_prices([100 + i for i in range(40)])
    execution = {"open_time": 40 * 60000, "open": 140, "close": 141}
    account = LivePaperAccount(tmp_path / "state.json")
    assert account.process_signal(history, len(history) - 1, execution, "ema") is True
    assert account.state["direction"] == 1
    assert account.state["quantity"] > 0
    # Fill uses the latest observed candle price (close field), not its earlier open.
    assert account.state["entry_price"] > 141
    assert account.state["last_signal_open_time"] == history[-1]["open_time"]
    reloaded = LivePaperAccount(tmp_path / "state.json")
    assert reloaded.state["direction"] == 1
    assert reloaded.state["quantity"] == account.state["quantity"]


def test_live_paper_ignores_duplicate_signal_and_exports(tmp_path):
    history = candles_from_prices([100 + i for i in range(40)])
    execution = {"open_time": 40 * 60000, "open": 140, "close": 141}
    account = LivePaperAccount(tmp_path / "state.json")
    assert account.process_signal(history, 39, execution, "ema") is True
    assert account.process_signal(history, 39, execution, "ema") is False
    paths = account.export_reports(tmp_path / "reports", "BTCUSDT")
    assert all(path.is_file() for path in paths)
    status = json.loads(paths[0].read_text())
    assert status["live_orders_enabled"] is False
    assert status["funding_included"] is False


def test_live_paper_blocks_after_consecutive_loss_limit(tmp_path):
    history = candles_from_prices([100 + i for i in range(40)])
    account = LivePaperAccount(tmp_path / "state.json", max_consecutive_losses=1)
    account.state["consecutive_losses"] = 1
    execution = {"open_time": 40 * 60000, "open": 140, "close": 141}
    account.process_signal(history, 39, execution, "ema")
    assert account.state["direction"] == 0
    assert account.state["blocked_entries"] == 1


def test_live_paper_rejects_changed_saved_configuration(tmp_path):
    path = tmp_path / "state.json"
    LivePaperAccount(path)
    try:
        LivePaperAccount(path, initial_equity=2000)
    except RuntimeError as exc:
        assert "config differs" in str(exc)
    else:
        raise AssertionError("expected config mismatch")

def test_fetch_latest_klines_parses_public_response(monkeypatch):
    import json
    from data_engine.live_paper import fetch_latest_klines

    raw = [[60000, "10", "11", "9", "10.5", "100", 119999,
            "1050", 20, "50", "525", "0"]]
    class Response:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def read(self):
            return json.dumps(raw).encode()
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: Response())
    rows = fetch_latest_klines("BTCUSDT", "1m", 100)
    assert rows[0]["open_time"] == 60000
    assert rows[0]["close"] == "10.5"


def test_fetch_latest_klines_surfaces_http_451_without_bypass(monkeypatch):
    import urllib.error
    import pytest
    from data_engine.live_paper import fetch_latest_klines

    def denied(*args, **kwargs):
        raise urllib.error.HTTPError("https://fapi.binance.com", 451, "Unavailable",
                                     hdrs=None, fp=None)
    monkeypatch.setattr("urllib.request.urlopen", denied)
    with pytest.raises(RuntimeError, match="HTTP 451"):
        fetch_latest_klines("BTCUSDT", "1m", 100)


def test_fetch_with_retries_recovers_after_temporary_failure(monkeypatch):
    from data_engine.live_paper import TransientMarketDataError, fetch_with_retries

    calls = {"count": 0}
    delays = []

    def flaky(*args):
        calls["count"] += 1
        if calls["count"] < 3:
            raise TransientMarketDataError("temporary DNS failure")
        return [{"open_time": 1}]

    monkeypatch.setattr("data_engine.live_paper.fetch_latest_klines", flaky)
    rows = fetch_with_retries(
        "BTCUSDT", "1m", 100, attempts=4, base_delay=2, max_delay=10,
        sleep=delays.append,
    )
    assert rows == [{"open_time": 1}]
    assert calls["count"] == 3
    assert delays == [2, 4]


def test_fetch_with_retries_stops_after_configured_attempts(monkeypatch):
    import pytest
    from data_engine.live_paper import TransientMarketDataError, fetch_with_retries

    calls = {"count": 0}

    def unavailable(*args):
        calls["count"] += 1
        raise TransientMarketDataError("temporary DNS failure")

    monkeypatch.setattr("data_engine.live_paper.fetch_latest_klines", unavailable)
    with pytest.raises(TransientMarketDataError):
        fetch_with_retries(
            "BTCUSDT", "1m", 100, attempts=3, base_delay=1, max_delay=2,
            sleep=lambda delay: None,
        )
    assert calls["count"] == 3


def test_fetch_with_retries_does_not_retry_http_451(monkeypatch):
    import pytest
    from data_engine.live_paper import fetch_with_retries

    calls = {"count": 0}

    def restricted(*args):
        calls["count"] += 1
        raise RuntimeError("Binance returned HTTP 451")

    monkeypatch.setattr("data_engine.live_paper.fetch_latest_klines", restricted)
    with pytest.raises(RuntimeError, match="451"):
        fetch_with_retries(
            "BTCUSDT", "1m", 100, attempts=5, sleep=lambda delay: None,
        )
    assert calls["count"] == 1
