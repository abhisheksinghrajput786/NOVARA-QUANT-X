"""Point-in-time daily snapshots of the dynamically selected futures universe."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def write_daily_universe_snapshot(
    symbols: list[dict[str, Any]],
    directory: str = "data/universe_snapshots",
    generated_at: datetime | None = None,
) -> Path:
    """Write one UTC-dated snapshot; repeated runs replace that day's snapshot."""
    timestamp = generated_at or datetime.now(timezone.utc)
    if timestamp.tzinfo is None:
        raise ValueError("generated_at must be timezone-aware")
    timestamp = timestamp.astimezone(timezone.utc)

    target_dir = Path(directory)
    target_dir.mkdir(parents=True, exist_ok=True)
    date_key = timestamp.strftime("%Y-%m-%d")
    path = target_dir / f"{date_key}.json"

    payload = {
        "snapshot_date_utc": date_key,
        "generated_at_utc": timestamp.isoformat(),
        "source": "Binance USD-M Futures public REST API",
        "universe_definition": (
            "Top USDT-quoted TRADING PERPETUAL contracts by 24-hour quote volume; "
            "stablecoin base assets and leveraged-token suffixes excluded"
        ),
        "ranking_metric": "quote_volume",
        "symbols": symbols,
    }
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path
