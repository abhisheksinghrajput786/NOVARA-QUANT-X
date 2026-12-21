"""Audit local 1h OHLCV datasets before multi-symbol research; no downloads or trading."""
import argparse
import csv
import json
import math
from datetime import datetime, timezone
from pathlib import Path

REQUIRED = ("open_time", "open", "high", "low", "close", "volume")
EXPECTED_MS = 3_600_000


def utc_time(value):
    # Binance-style timestamps are milliseconds; accept seconds for diagnostics too.
    seconds = value / 1000 if value > 10_000_000_000 else value
    return datetime.fromtimestamp(seconds, tz=timezone.utc).isoformat()


def audit_file(path):
    report = {
        "symbol": path.name.replace("_1h.csv", ""),
        "path": str(path),
        "exists": path.is_file(),
        "size_bytes": path.stat().st_size if path.is_file() else 0,
        "status": "MISSING",
    }
    if not path.is_file():
        return report
    try:
        with path.open("r", newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            fields = reader.fieldnames or []
            report["columns"] = fields
            missing = [x for x in REQUIRED if x not in fields]
            if missing:
                report.update(status="INVALID_SCHEMA", missing_columns=missing)
                return report
            count = malformed = invalid_ohlc = negative_volume = duplicate_or_out_of_order = 0
            gaps = 0
            first_time = last_time = previous_time = None
            min_gap = None
            max_gap = None
            expected_step = None
            for row in reader:
                count += 1
                try:
                    timestamp = int(float(row["open_time"]))
                    o, h, low, c, v = (float(row[k]) for k in ("open", "high", "low", "close", "volume"))
                    if not all(math.isfinite(x) for x in (o, h, low, c, v)):
                        raise ValueError("non-finite")
                except (TypeError, ValueError, OverflowError):
                    malformed += 1
                    continue
                if min(o, h, low, c) <= 0 or h < max(o, c, low) or low > min(o, c, h):
                    invalid_ohlc += 1
                if v < 0:
                    negative_volume += 1
                if expected_step is None:
                    expected_step = EXPECTED_MS if timestamp > 10_000_000_000 else 3600
                if previous_time is not None:
                    delta = timestamp - previous_time
                    if delta <= 0:
                        duplicate_or_out_of_order += 1
                    else:
                        min_gap = delta if min_gap is None else min(min_gap, delta)
                        max_gap = delta if max_gap is None else max(max_gap, delta)
                        if delta > expected_step:
                            gaps += max(1, round(delta / expected_step) - 1)
                else:
                    first_time = timestamp
                previous_time = timestamp
                last_time = timestamp
            report.update(
                rows=count, malformed_rows=malformed, invalid_ohlc_rows=invalid_ohlc,
                negative_volume_rows=negative_volume,
                duplicate_or_out_of_order_rows=duplicate_or_out_of_order,
                estimated_missing_1h_candles=gaps,
                first_open_time_utc=utc_time(first_time) if first_time is not None else None,
                last_open_time_utc=utc_time(last_time) if last_time is not None else None,
                min_positive_timestamp_delta= min_gap,
                max_positive_timestamp_delta=max_gap,
            )
            if count == 0:
                report["status"] = "EMPTY"
            elif malformed or invalid_ohlc or negative_volume or duplicate_or_out_of_order:
                report["status"] = "INVALID_DATA"
            elif gaps:
                report["status"] = "GAPS_FOUND"
            else:
                report["status"] = "READY"
            report["ready_for_research"] = report["status"] == "READY" and count >= 1000
            if count < 1000 and report["status"] == "READY":
                report["status"] = "TOO_FEW_ROWS"
                report["ready_for_research"] = False
    except Exception as exc:
        report.update(status="READ_ERROR", error=str(exc)[:500])
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbols", default="BTCUSDT,ETHUSDT,BNBUSDT,SOLUSDT")
    parser.add_argument("--data-dir", default="data/historical")
    args = parser.parse_args()
    symbols = [x.strip().upper() for x in args.symbols.split(",") if x.strip()]
    if not 1 <= len(symbols) <= 10 or any(not x.isalnum() or len(x) > 20 for x in symbols):
        raise ValueError("symbols must contain 1..10 simple alphanumeric symbols")
    reports = [audit_file(Path(args.data_dir) / (symbol + "_1h.csv")) for symbol in symbols]
    print(json.dumps({
        "evaluation": "local_multisymbol_1h_dataset_quality_audit",
        "data_source": "existing local CSV files only; no network download",
        "symbols_requested": symbols,
        "symbols_ready": [r["symbol"] for r in reports if r.get("ready_for_research")],
        "symbols_missing": [r["symbol"] for r in reports if r["status"] == "MISSING"],
        "reports": reports,
        "limitations": [
            "A READY status checks file structure, OHLCV validity, ordering and hourly continuity only.",
            "It does not prove exchange authenticity, absence of survivorship bias, or suitability for a strategy.",
            "No data is downloaded and no exchange orders are placed."
        ]
    }, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
