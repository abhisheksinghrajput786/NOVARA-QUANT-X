import csv

import pytest

from data_engine.paper_trading import run_paper_simulation, write_paper_outputs


def candles(count=100):
    rows = []
    for i in range(count):
        price = 100 + i * 0.2
        rows.append({"open_time": i * 3600000, "open": price, "high": price + 1,
                     "low": price - 1, "close": price + 0.1, "volume": 10})
    return rows


def test_paper_simulation_is_offline_and_reports_assumptions():
    result = run_paper_simulation(candles(), strategy="ema")
    assert result["candles"] == 100
    assert result["funding_included"] is False
    assert result["stop_orders_simulated"] is False
    assert result["final_equity"] > 0
    assert result["risk_checks"] >= 0
    assert result["trade_count"] >= 0


def test_paper_outputs_create_summary_trade_and_equity_files(tmp_path):
    result = run_paper_simulation(candles(), strategy="sma")
    paths = write_paper_outputs(result, tmp_path, "BTCUSDT")
    assert all(path.is_file() for path in paths)
    with paths[0].open(encoding="utf-8") as handle:
        row = next(csv.DictReader(handle))
    assert row["symbol"] == "BTCUSDT"
    with paths[2].open(encoding="utf-8") as handle:
        assert len(list(csv.DictReader(handle))) == 99


def test_paper_rejects_invalid_inputs():
    with pytest.raises(ValueError):
        run_paper_simulation(candles(1))
    with pytest.raises(ValueError):
        run_paper_simulation(candles(), stop_distance_pct=0)
