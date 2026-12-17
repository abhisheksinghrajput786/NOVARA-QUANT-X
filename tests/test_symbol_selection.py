import pytest

from data_engine.binance_public import BinancePublicClient


def test_eligible_contract_filter():
    info = {"symbols": [
        {"symbol": "BTCUSDT", "status": "TRADING", "contractType": "PERPETUAL",
         "quoteAsset": "USDT", "baseAsset": "BTC"},
        {"symbol": "BTCUSDC", "status": "TRADING", "contractType": "PERPETUAL",
         "quoteAsset": "USDC", "baseAsset": "BTC"},
        {"symbol": "ETHUSDT_240628", "status": "TRADING", "contractType": "CURRENT_QUARTER",
         "quoteAsset": "USDT", "baseAsset": "ETH"},
        {"symbol": "USDCUSDT", "status": "TRADING", "contractType": "PERPETUAL",
         "quoteAsset": "USDT", "baseAsset": "USDC"},
    ]}
    assert BinancePublicClient._eligible_contracts(info) == {"BTCUSDT"}


def test_top_symbols_ranked_and_limited(monkeypatch):
    client = BinancePublicClient()
    monkeypatch.setattr(client, "get_exchange_info", lambda: {"symbols": [
        {"symbol": f"{s}USDT", "status": "TRADING", "contractType": "PERPETUAL",
         "quoteAsset": "USDT", "baseAsset": s}
        for s in ("BTC", "ETH", "SOL")
    ]})
    monkeypatch.setattr(client, "get_24h_tickers", lambda: [
        {"symbol": "BTCUSDT", "quoteVolume": "100", "priceChangePercent": "1", "lastPrice": "10"},
        {"symbol": "ETHUSDT", "quoteVolume": "300", "priceChangePercent": "2", "lastPrice": "20"},
        {"symbol": "SOLUSDT", "quoteVolume": "200", "priceChangePercent": "-1", "lastPrice": "30"},
    ])
    result = client.select_top_symbols(limit=2)
    assert [row["symbol"] for row in result] == ["ETHUSDT", "SOLUSDT"]


def test_invalid_limit():
    with pytest.raises(ValueError):
        BinancePublicClient().select_top_symbols(limit=0)
