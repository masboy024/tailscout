"""Minimal Solana JSON-RPC client (stdlib only).

Reads the onchain facts a due-diligence memo needs straight from the chain:
mint/freeze authority, live supply, and the largest holder accounts.
Default endpoint is the public mainnet RPC; override with SOLANA_RPC_URL.
"""

from __future__ import annotations

import http.client
import json
import os
import time
import urllib.error
import urllib.request

DEFAULT_RPC = "https://api.mainnet-beta.solana.com"
USER_AGENT = "TailScout/0.1"


class SolanaError(Exception):
    pass


class SolanaClient:
    def __init__(self, rpc_url: str | None = None, max_retries: int = 3):
        self.rpc_url = rpc_url or os.environ.get("SOLANA_RPC_URL") or DEFAULT_RPC
        self.max_retries = max_retries
        self._id = 0
        self.calls: list[str] = []

    def _rpc(self, method: str, params: list) -> object:
        self._id += 1
        body = json.dumps({"jsonrpc": "2.0", "id": self._id,
                           "method": method, "params": params}).encode()
        last_err: Exception | None = None
        for attempt in range(self.max_retries):
            req = urllib.request.Request(
                self.rpc_url, data=body,
                headers={"Content-Type": "application/json", "User-Agent": USER_AGENT})
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                if "error" in payload:
                    err = payload["error"]
                    # Public RPC rate-limits heavy calls (429 / -32005). Back off.
                    if err.get("code") in (429, -32005) or "Too many requests" in str(err.get("message", "")):
                        last_err = SolanaError(str(err))
                        time.sleep(2 ** attempt * 4)
                        continue
                    raise SolanaError(f"{method}: {err}")
                self.calls.append(method)
                return payload.get("result")
            except urllib.error.HTTPError as e:
                last_err = e
                if e.code == 429:
                    time.sleep(2 ** attempt * 4)
                    continue
                raise SolanaError(f"{method}: HTTP {e.code}") from e
            except (urllib.error.URLError, OSError, http.client.HTTPException) as e:
                # Includes RemoteDisconnected — the public RPC drops
                # connections under load; treat as transient and retry.
                last_err = e
                time.sleep(2 ** attempt * 2)
        raise SolanaError(f"{method} failed after retries: {last_err}")

    def mint_info(self, mint: str) -> dict:
        """Parsed SPL mint account: authorities, decimals, supply (raw)."""
        result = self._rpc("getAccountInfo", [mint, {"encoding": "jsonParsed"}])
        value = (result or {}).get("value")  # type: ignore[union-attr]
        if not value:
            raise SolanaError(f"mint account not found: {mint}")
        info = value["data"]["parsed"]["info"]
        return {
            "mint_authority": info.get("mintAuthority"),
            "freeze_authority": info.get("freezeAuthority"),
            "decimals": info.get("decimals"),
            "supply_raw": int(info.get("supply", 0)),
            "is_initialized": info.get("isInitialized", False),
            "program": value["data"].get("program"),
        }

    def token_supply(self, mint: str) -> dict:
        result = self._rpc("getTokenSupply", [mint])
        value = (result or {}).get("value", {})  # type: ignore[union-attr]
        return {"amount_raw": int(value.get("amount", 0)),
                "decimals": value.get("decimals"),
                "ui_amount": value.get("uiAmount")}

    def largest_holders(self, mint: str) -> list[dict] | None:
        """Top-20 token accounts by balance. None when the public RPC refuses
        (it rate-limits this call hard) — callers degrade gracefully."""
        try:
            result = self._rpc("getTokenLargestAccounts",
                               [mint, {"commitment": "finalized"}])
        except SolanaError:
            return None
        value = (result or {}).get("value")  # type: ignore[union-attr]
        if not value:
            return None
        return [{"address": v["address"], "amount_raw": int(v["amount"]),
                 "ui_amount": v.get("uiAmount")} for v in value]
