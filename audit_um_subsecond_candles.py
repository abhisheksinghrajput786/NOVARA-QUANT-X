#!/usr/bin/env python3
"""Reconcile saved short-interval candles against their Binance UM aggTrades source.

Research-only integrity check. This verifies deterministic aggregation of the
provided compressed aggTrade records; it does not prove archive completeness,
raw-trade completeness, or executable fills.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
from typing import Any

from build_um_subsecond_candles import load_aggregate_trades
from data_engine.subsecond_candles import build_subsecond_candles, validate_subsecond_candles

NUMERIC_FIELDS = (
    "open", "high", "low", "close", "volume", "quote_volume",
    "taker_buy_volume", "taker_sell_volume",
)
INTEGER_FIELDS = ("open_time_us", "close_time_us", "trade_count",
                  "continuous_segment_id", "segment_index")


def _same_number(actual: Any, expected: Any) -> bool:
    try:
        return math.isclose(float(actual), float(expected), rel_tol=1e-10, abs_tol=1e-9)
    except (TypeError, ValueError, OverflowError):
        return False


def audit_candle_file(
    source_path: str,
    candle_path: str,
    interval: str,
    start_time_ms: int,
    end_time_ms: int,
) -> dict[str, Any]:
    """Compare every saved candle field with a fresh aggregation of source rows."""
    trades = load_aggregate_trades(source_path, start_time_ms, end_time_ms)
    expected = build_subsecond_candles(trades, interval)
    with open(candle_path, newline="", encoding="utf-8") as handle:
        saved = list(csv.DictReader(handle))

    mismatches: list[dict[str, Any]] = []
    if len(saved) != len(expected):
        mismatches.append({
            "field": "candle_count",
            "saved": len(saved),
            "recomputed": len(expected),
        })

    for index, (actual, wanted) in enumerate(zip(saved, expected)):
        for field in INTEGER_FIELDS:
            try:
                equal = int(actual[field]) == int(wanted[field])
            except (KeyError, TypeError, ValueError, OverflowError):
                equal = False
            if not equal:
                mismatches.append({
                    "row": index, "field": field,
                    "saved": actual.get(field), "recomputed": wanted.get(field),
                })
        for field in NUMERIC_FIELDS:
            if not _same_number(actual.get(field), wanted.get(field)):
                mismatches.append({
                    "row": index, "field": field,
                    "saved": actual.get(field), "recomputed": wanted.get(field),
                })

    candle_audit = validate_subsecond_candles(expected, interval)
    source_base_volume = sum(float(t["quantity"]) for t in trades)
    source_quote_volume = sum(float(t["price"]) * float(t["quantity"]) for t in trades)
    candle_base_volume = sum(float(row["volume"]) for row in expected)
    candle_quote_volume = sum(float(row["quote_volume"]) for row in expected)
    return {
        "status": "PASS" if not mismatches else "FAIL",
        "source": str(source_path),
        "candle_file": str(candle_path),
        "interval": interval,
        "window_start_ms_inclusive": start_time_ms,
        "window_end_ms_exclusive": end_time_ms,
        "source_aggregate_trade_records": len(trades),
        "saved_candles": len(saved),
        "recomputed_candles": len(expected),
        "source_base_volume": source_base_volume,
        "candle_base_volume": candle_base_volume,
        "base_volume_matches": _same_number(candle_base_volume, source_base_volume),
        "source_quote_volume": source_quote_volume,
        "candle_quote_volume": candle_quote_volume,
        "quote_volume_matches": _same_number(candle_quote_volume, source_quote_volume),
        "trade_record_count_matches": sum(int(r["trade_count"]) for r in expected) == len(trades),
        "ohlcv_and_metadata_field_mismatches": mismatches[:100],
        "mismatch_count": len(mismatches),
        "gap_audit": candle_audit,
        "synthetic_candles_created": 0,
        "scope_warning": (
            "PASS means saved bars reproduce the supplied compressed aggTrade rows. "
            "It does not prove Binance archive completeness, raw individual-trade "
            "coverage, order-book state, queue position, or executable fills."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, help="Binance Vision or normalized aggTrades CSV")
    parser.add_argument("--candles-dir", required=True, help="Directory containing interval candle CSVs")
    parser.add_argument("--intervals", default="2s,5s")
    parser.add_argument("--start-time-ms", type=int, required=True)
    parser.add_argument("--end-time-ms", type=int, required=True)
    args = parser.parse_args()
    if args.start_time_ms < 0 or args.end_time_ms <= args.start_time_ms:
        parser.error("invalid half-open UTC window")
    intervals = [part.strip() for part in args.intervals.split(",") if part.strip()]
    if not intervals or len(set(intervals)) != len(intervals):
        parser.error("provide unique comma-separated intervals")

    root = Path(args.candles_dir)
    reports = []
    for interval in intervals:
        candle_path = root / f"BTCUSDT_UM_aggTrades_{interval}.csv"
        reports.append(audit_candle_file(
            args.source, str(candle_path), interval,
            args.start_time_ms, args.end_time_ms,
        ))
    report = {
        "status": "PASS" if all(row["status"] == "PASS" for row in reports) else "FAIL",
        "market": "BINANCE_USD_M_FUTURES",
        "source_data_type": "compressed_aggregate_trades",
        "interval_reports": reports,
        "research_only": True,
    }
    output = root / "BTCUSDT_UM_aggTrades_integrity_report.json"
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"Report saved: {output}")
    if report["status"] != "PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
