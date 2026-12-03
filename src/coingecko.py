"""CoinGecko REST API client (stdlib only).

Works with NO key on the free public API. If COINGECKO_API_KEY is set in the
environment it is sent as a Demo key (x-cg-demo-api-key) against the public
host, or as a Pro/Analyst key (x-cg-pro-api-key) when COINGECKO_API_HOST is
set to https://pro-api.coingecko.com/api/v3. Dropping in the hackathon's
complimentary Analyst key therefore needs zero code changes.

Data: CoinGecko API (https://www.coingecko.com/en/api).
"""

from __future__ import annotations

import http.client
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

PUBLIC_HOST = "https://api.coingecko.com/api/v3"
PRO_HOST = "https://pro-api.coingecko.com/api/v3"
USER_AGENT = "TailScout/0.1 (+https://www.coingecko.com/en/api)"


class CoinGeckoError(Exception):
    """Raised when CoinGecko returns an error we cannot recover from."""


class CoinGeckoClient:
    def __init__(self, api_key: str | None = None, host: str | None = None,
                 min_interval: float = 6.0, max_retries: int = 3):
        self.api_key = api_key if api_key is not None else os.environ.get("COINGECKO_API_KEY")
        self.host = (host or os.environ.get("COINGECKO_API_HOST")
                     or (PRO_HOST if self.api_key and os.environ.get("COINGECKO_API_PRO") else PUBLIC_HOST))
        # Free public API is rate-limited (~5-15 calls/min). Space calls out.
        self.min_interval = min_interval if not self.api_key else 0.3
        self.max_retries = max_retries
        self._last_call = 0.0
        self.calls: list[str] = []  # endpoint log, for memo source attribution

    # -- low level ---------------------------------------------------------
    def _get(self, path: str, params: dict | None = None) -> dict | list:
        url = f"{self.host}{path}"
        if params:
            qs = "&".join(f"{k}={urllib.parse.quote(str(v))}" for k, v in params.items())
            url = f"{url}?{qs}"
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        if self.api_key:
            if "pro-api" in self.host:
                headers["x-cg-pro-api-key"] = self.api_key
            else:
                headers["x-cg-demo-api-key"] = self.api_key
        last_err: Exception | None = None
        for attempt in range(self.max_retries):
            wait = self.min_interval - (time.time() - self._last_call)
            if wait > 0:
                time.sleep(wait)
            req = urllib.request.Request(url, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    self._last_call = time.time()
                    self.calls.append(path)
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                self._last_call = time.time()
                if e.code == 401:
                    raise CoinGeckoError(f"401 key required for {path}") from e
                if e.code == 429 or e.code >= 500:
                    last_err = e
                    time.sleep(2 ** attempt * 5)
                    continue
                raise CoinGeckoError(f"HTTP {e.code} for {path}") from e
            except (urllib.error.URLError, OSError, http.client.HTTPException) as e:
                last_err = e
                time.sleep(2 ** attempt * 3)
        raise CoinGeckoError(f"giving up on {path}: {last_err}")

    # -- endpoints used by the agent --------------------------------------
    def ping(self) -> dict:
        return self._get("/ping")  # type: ignore[return-value]

    def search(self, query: str) -> list:
        """Resolve a name/symbol to CoinGecko coin ids (keyless)."""
        data = self._get("/search", {"query": query})
        return data.get("coins", [])  # type: ignore[union-attr]

    def markets(self, coin_ids: list[str]) -> list:
        """Market rows (price, mcap, FDV, 24h volume, rank, ATH) by coin id."""
        return self._get("/coins/markets", {  # type: ignore[return-value]
            "vs_currency": "usd", "ids": ",".join(coin_ids)})

    @property
    def has_key(self) -> bool:
        return bool(self.api_key)

    def onchain_token(self, mint: str, network: str = "solana") -> dict:
        """Onchain token info: price, FDV, market cap, 24h volume, supply,
        coingecko_coin_id and top-pool relationships for a token address.

        NOTE: in practice this endpoint family answers 401 without an API
        key, so the agent only calls it when a key is configured and falls
        back to GeckoTerminal (CoinGecko's DEX data engine) otherwise."""
        data = self._get(f"/onchain/networks/{network}/tokens/{mint}")
        return data.get("data", {})  # type: ignore[union-attr]

    def onchain_pool(self, pool_address: str, network: str = "solana") -> dict | None:
        """Single pool detail (reserve/liquidity, volume). Returns None when
        the free tier refuses the call — callers degrade gracefully."""
        try:
            data = self._get(f"/onchain/networks/{network}/pools/{pool_address}")
            return data.get("data", {})  # type: ignore[union-attr]
        except CoinGeckoError:
            return None

    def coin_market_data(self, coin_id: str) -> dict:
        """Full coin record incl. market_data (rank, ATH, price changes)."""
        return self._get(f"/coins/{coin_id}", {  # type: ignore[return-value]
            "localization": "false", "tickers": "false", "market_data": "true",
            "community_data": "false", "developer_data": "false",
        })

    def trending_pools(self, network: str = "solana") -> list:
        data = self._get(f"/onchain/networks/{network}/trending_pools")
        return data.get("data", [])  # type: ignore[union-attr]
