"""Central configuration for NOVARA QUANT X.

Public market-data research only. Do not put API keys or secrets in this file.
"""
BINANCE_USDM_BASE_URL = "https://fapi.binance.com"
TOP_UNIVERSE_SIZE = 10
HTTP_TIMEOUT_SECONDS = 15
HTTP_MAX_RETRIES = 3
HTTP_RETRY_BACKOFF_SECONDS = 1.0

EXCLUDED_BASE_ASSETS = {
    "USDC", "BUSD", "FDUSD", "TUSD", "USDP", "DAI", "USDE",
}
LEVERAGED_TOKEN_SUFFIXES = ("UP", "DOWN", "BULL", "BEAR")
