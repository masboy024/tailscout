"""GeckoTerminal API client (stdlib only).

GeckoTerminal is CoinGecko's DEX-data product — it is the data engine behind
CoinGecko's own onchain API. Its public API needs no key, which makes it the
reliable keyless path for per-mint token and pool data. When a CoinGecko API
key is configured, TailScout prefers the official CoinGecko onchain
endpoints instead (see coingecko.CoinGeckoClient.onchain_token).

Data: GeckoTerminal by CoinGecko (https://www.geckoterminal.com).
"""

from __future__ import annotations

import http.client
import json
import time
import urllib.error
import urllib.request

HOST = "https://api.geckoterminal.com/api/v2"
USER_AGENT = "TailScout/0.1 (+https://www.geckoterminal.com)"


class GeckoTerminalError(Exception):
    pass


class GeckoTerminalClient:
    def __init__(self, min_interval: float = 2.0, max_retries: int = 3):
        self.min_interval = min_interval  # public API: ~30 calls/min
        self.max_retries = max_retries
        self._last_call = 0.0
        self.calls: list[str] = []

    def _get(self, path: str) -> dict:
        url = f"{HOST}{path}"
        last_err: Exception | None = None
        for attempt in range(self.max_retries):
            wait = self.min_interval - (time.time() - self._last_call)
            if wait > 0:
                time.sleep(wait)
            req = urllib.request.Request(
                url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    self._last_call = time.time()
                    self.calls.append(path)
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                self._last_call = time.time()
                if e.code == 429 or e.code >= 500:
                    last_err = e
                    time.sleep(2 ** attempt * 5)
                    continue
                raise GeckoTerminalError(f"HTTP {e.code} for {path}") from e
            except (urllib.error.URLError, OSError, http.client.HTTPException) as e:
                last_err = e
                time.sleep(2 ** attempt * 3)
        raise GeckoTerminalError(f"giving up on {path}: {last_err}")

    def token(self, mint: str, network: str = "solana") -> dict:
        """Token info: name, symbol, price, FDV, market cap, 24h volume,
        total supply and the CoinGecko coin id when the token is indexed."""
        data = self._get(f"/networks/{network}/tokens/{mint}")
        return data.get("data", {})

    def token_pools(self, mint: str, network: str = "solana") -> list:
        """Pools for a token, best first (the API returns them sorted by
        reserve/liquidity relevance)."""
        data = self._get(f"/networks/{network}/tokens/{mint}/pools")
        return data.get("data", [])
