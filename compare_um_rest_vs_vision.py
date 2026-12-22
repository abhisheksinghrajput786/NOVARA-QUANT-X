#!/usr/bin/env python3
"""Compare Binance USD-M Futures REST aggTrades with Binance Vision daily CSV.

Compares a half-open UTC window by aggregate trade ID. Decimal fields are
parsed with Decimal (never float). This verifies agreement between two
representations/sources; it does not establish exchange-side completeness.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
from collections import Counter
from decimal import Decimal, InvalidOperation

DECIMAL_FIELDS = ("price", "quantity")
INTEGER_FIELDS = ("first_trade_id", "last_trade_id", "timestamp_ms")
BOOL_FIELDS = ("is_buyer_maker",)


def _first(row, *names):
    for name in names:
        value = row.get(name)
        if value not in (None, ""):
            return value
    raise ValueError(f"missing required field; expected one of {', '.join(names)}")


def _bool(value):
    value = str(value).strip().lower()
    if value in {"true", "1"}:
        return True
    if value in {"false", "0"}:
        return False
    raise ValueError(f"invalid boolean value: {value!r}")


def load_rows(path, source, start_ms, end_ms):
    records = []
    with open(path, newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        for line, row in enumerate(reader, 2):
            try:
                trade_id = int(_first(row, "aggregate_trade_id", "agg_trade_id", "a"))
                timestamp = int(_first(row, "timestamp_ms", "transact_time", "T"))
                if timestamp < start_ms or timestamp >= end_ms:
                    continue
                record = {
                    "aggregate_trade_id": trade_id,
                    "price": Decimal(_first(row, "price", "p")),
                    "quantity": Decimal(_first(row, "quantity", "qty", "q")),
                    "first_trade_id": int(_first(row, "first_trade_id", "f")),
                    "last_trade_id": int(_first(row, "last_trade_id", "l")),
                    "timestamp_ms": timestamp,
                    "is_buyer_maker": _bool(_first(row, "is_buyer_maker", "m")),
                }
                if trade_id < 0 or record["first_trade_id"] < 0 or record["last_trade_id"] < record["first_trade_id"]:
                    raise ValueError("invalid trade identifiers")
                for field in DECIMAL_FIELDS:
                    if not record[field].is_finite() or record[field] <= 0:
                        raise ValueError(f"{field} must be finite and positive")
                records.append(record)
            except (KeyError, TypeError, ValueError, InvalidOperation, OverflowError) as exc:
                raise ValueError(f"{source}: invalid CSV row {line}: {exc}") from exc
    return records


def _index(records, source):
    ids = [r["aggregate_trade_id"] for r in records]
    counts = Counter(ids)
    duplicates = sorted(k for k, v in counts.items() if v > 1)
    ordered = ids == sorted(ids)
    return {r["aggregate_trade_id"]: r for r in records}, {
        "record_count": len(records),
        "unique_id_count": len(counts),
        "duplicate_id_count": sum(v - 1 for v in counts.values()),
        "duplicate_ids_sample": duplicates[:20],
        "ids_in_strictly_increasing_order": all(a < b for a, b in zip(ids, ids[1:])),
        "first_id": min(ids) if ids else None,
        "last_id": max(ids) if ids else None,
    }


def compare(rest_path, vision_path, start_ms, end_ms):
    if start_ms < 0 or end_ms <= start_ms:
        raise ValueError("invalid half-open window; require 0 <= start < end")
    rest_rows = load_rows(rest_path, "REST", start_ms, end_ms)
    vision_rows = load_rows(vision_path, "Binance Vision", start_ms, end_ms)
    rest, rest_meta = _index(rest_rows, "REST")
    vision, vision_meta = _index(vision_rows, "Binance Vision")
    rest_ids, vision_ids = set(rest), set(vision)
    common = sorted(rest_ids & vision_ids)
    rest_only = sorted(rest_ids - vision_ids)
    vision_only = sorted(vision_ids - rest_ids)
    mismatch_counts = {field: 0 for field in (*DECIMAL_FIELDS, *INTEGER_FIELDS, *BOOL_FIELDS)}
    mismatch_samples = []
    for trade_id in common:
        differing = [field for field in mismatch_counts if rest[trade_id][field] != vision[trade_id][field]]
        for field in differing:
            mismatch_counts[field] += 1
        if differing and len(mismatch_samples) < 20:
            mismatch_samples.append({
                "aggregate_trade_id": trade_id,
                "fields": differing,
                "rest": {f: str(rest[trade_id][f]) for f in differing},
                "vision": {f: str(vision[trade_id][f]) for f in differing},
            })
    status = (
        "PASS" if not rest_only and not vision_only
        and not any(mismatch_counts.values())
        and rest_meta["duplicate_id_count"] == 0
        and vision_meta["duplicate_id_count"] == 0
        and rest_meta["ids_in_strictly_increasing_order"]
        and vision_meta["ids_in_strictly_increasing_order"]
        else "FAIL"
    )
    return {
        "status": status,
        "symbol": "BTCUSDT",
        "market": "BINANCE_USD_M_FUTURES",
        "window_start_ms_inclusive": start_ms,
        "window_end_ms_exclusive": end_ms,
        "rest_file": rest_path,
        "vision_file": vision_path,
        "rest": rest_meta,
        "binance_vision": vision_meta,
        "common_id_count": len(common),
        "rest_only_id_count": len(rest_only),
        "rest_only_ids_sample": rest_only[:20],
        "vision_only_id_count": len(vision_only),
        "vision_only_ids_sample": vision_only[:20],
        "field_mismatch_counts": mismatch_counts,
        "field_mismatch_samples": mismatch_samples,
        "first_common_id": common[0] if common else None,
        "last_common_id": common[-1] if common else None,
        "interpretation": (
            "PASS means the two supplied CSV files agree for all compared IDs and fields "
            "inside this window. It does not independently prove either source is complete "
            "against the exchange's full underlying trade history."
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rest", required=True, help="normalized Binance Futures REST aggTrades CSV")
    parser.add_argument("--vision", required=True, help="Binance Vision daily aggTrades CSV")
    parser.add_argument("--start-time-ms", required=True, type=int, help="inclusive Unix milliseconds")
    parser.add_argument("--end-time-ms", required=True, type=int, help="exclusive Unix milliseconds")
    parser.add_argument("--report", help="optional JSON report output path")
    args = parser.parse_args()
    report = compare(args.rest, args.vision, args.start_time_ms, args.end_time_ms)
    rendered = json.dumps(report, indent=2)
    if args.report:
        parent = os.path.dirname(args.report)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(args.report, "w", encoding="utf-8") as handle:
            handle.write(rendered + "\n")
    print(rendered)
    raise SystemExit(0 if report["status"] == "PASS" else 1)


if __name__ == "__main__":
    main()
