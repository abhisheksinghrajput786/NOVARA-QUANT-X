"""Public Binance USD-M Futures market-data client; no credentials required."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config.settings import (
    BINANCE_USDM_BASE_URL,
    EXCLUDED_BASE_ASSETS,
    HTTP_MAX_RETRIES,
    HTTP_RETRY_BACKOFF_SECONDS,
    HTTP_TIMEOUT_SECONDS,
    LEVERAGED_TOKEN_SUFFIXES,
    TOP_UNIVERSE_SIZE,
)


class BinancePublicClient:
    def __init__(self, base_url: str = BINANCE_USDM_BASE_URL) -> None:
        self.base_url = base_url.rstrip("/")

    def _get(self, endpoint: str) -> Any:
        url = f"{self.base_url}{endpoint}"
        last_error: Exception | None = None
        for attempt in range(HTTP_MAX_RETRIES):
            try:
                request = urllib.request.Request(
                    url, headers={"User-Agent": "NOVARA-QUANT-X/0.1"}
                )
                with urllib.request.urlopen(
                    request, timeout=HTTP_TIMEOUT_SECONDS
                ) as response:
                    return json.loads(response.read().decode("utf-8"))
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                last_error = exc
                if attempt + 1 < HTTP_MAX_RETRIES:
                    time.sleep(HTTP_RETRY_BACKOFF_SECONDS * (attempt + 1))
        raise RuntimeError(f"Binance public API request failed: {last_error}")

    def get_exchange_info(self) -> dict[str, Any]:
        result = self._get("/fapi/v1/exchangeInfo")
        if not isinstance(result, dict):
            raise RuntimeError("Unexpected exchangeInfo response")
        return result

    def get_24h_tickers(self) -> list[dict[str, Any]]:
        result = self._get("/fapi/v1/ticker/24hr")
        if not isinstance(result, list):
            raise RuntimeError("Unexpected 24hr ticker response")
        return result

    @staticmethod
    def _eligible_contracts(exchange_info: dict[str, Any]) -> set[str]:
        eligible: set[str] = set()
        for item in exchange_info.get("symbols", []):
            if (
                item.get("status") == "TRADING"
                and item.get("contractType") == "PERPETUAL"
                and item.get("quoteAsset") == "USDT"
                and item.get("baseAsset") not in EXCLUDED_BASE_ASSETS
            ):
                eligible.add(str(item.get("symbol", "")))
        return eligible

    def select_top_symbols(self, limit: int = TOP_UNIVERSE_SIZE) -> list[dict[str, Any]]:
        if not isinstance(limit, int) or limit < 1:
            raise ValueError("limit must be a positive integer")

        eligible = self._eligible_contracts(self.get_exchange_info())
        ranked: list[dict[str, Any]] = []
        for ticker in self.get_24h_tickers():
            symbol = str(ticker.get("symbol", ""))
            if symbol not in eligible:
                continue
            base = symbol[:-4] if symbol.endswith("USDT") else symbol
            if base.endswith(LEVERAGED_TOKEN_SUFFIXES):
                continue
            try:
                quote_volume = float(ticker.get("quoteVolume", 0))
            except (TypeError, ValueError):
                continue
            if quote_volume <= 0:
                continue
            ranked.append({
                "symbol": symbol,
                "quote_volume": quote_volume,
                "price_change_percent": float(ticker.get("priceChangePercent", 0)),
                "last_price": float(ticker.get("lastPrice", 0)),
            })
        ranked.sort(key=lambda row: row["quote_volume"], reverse=True)
        return ranked[:limit]

    @staticmethod
    def save_snapshot(rows: list[dict[str, Any]], directory: str = "data/raw") -> Path:
        target_dir = Path(directory)
        target_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        path = target_dir / f"universe_{stamp}.json"
        payload = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "source": "Binance USD-M Futures public REST API",
            "selection_method": "Top USDT perpetual contracts by 24h quote volume",
            "symbols": rows,
        }
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return path
