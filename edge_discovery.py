"""Run nested chronological TP/SL/horizon edge discovery."""
import argparse
import json

from data_engine.backtesting import load_candles_csv
from data_engine.edge_discovery import run_walk_forward_edge_discovery


def _floats(value: str) -> tuple[float, ...]:
    try:
        result = tuple(float(item.strip()) for item in value.split(",") if item.strip())
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected comma-separated numbers") from exc
    if not result:
        raise argparse.ArgumentTypeError("at least one value is required")
    return result


def _ints(value: str) -> tuple[int, ...]:
    try:
        result = tuple(int(item.strip()) for item in value.split(",") if item.strip())
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected comma-separated integers") from exc
    if not result:
        raise argparse.ArgumentTypeError("at least one value is required")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Historical OHLCV CSV")
    parser.add_argument("--train-lookback", type=int, default=20000)
    parser.add_argument("--test-size", type=int, default=5000)
    parser.add_argument("--targets", type=_floats, default=(0.005, 0.0075, 0.01, 0.015, 0.02))
    parser.add_argument("--stops", type=_floats, default=(0.003, 0.005, 0.0075, 0.01))
    parser.add_argument("--horizons", type=_ints, default=(6, 12, 24, 48))
    parser.add_argument("--min-train-trades", type=int, default=40)
    parser.add_argument("--fee-bps", type=float, default=5.0)
    parser.add_argument("--slippage-bps", type=float, default=2.0)
    args = parser.parse_args()
    candles = load_candles_csv(args.input)
    report = run_walk_forward_edge_discovery(
        candles,
        train_lookback=args.train_lookback,
        test_size=args.test_size,
        targets=args.targets,
        stops=args.stops,
        horizons=args.horizons,
        min_train_trades=args.min_train_trades,
        fee_bps=args.fee_bps,
        slippage_bps=args.slippage_bps,
    )
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
