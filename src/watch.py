"""Watch mode: poll a watchlist of Solana mints and alert on moves.

Baseline = the first successful reading per token. An alert fires when,
versus baseline, the CoinGecko price has moved at least `price_move_pct`
(default 10%) or the top-pool liquidity has fallen at least
`liquidity_drop_pct` (default 25%). Alerts go to stdout and alerts.log.
"""

from __future__ import annotations

import datetime as _dt
import json
import time

from .agent import _price, analyse
from .coingecko import CoinGeckoClient
from .solana import SolanaClient


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat()


def run_watch(watchlist_path: str, interval: int = 300, rounds: int | None = None,
              log_path: str = "alerts.log") -> None:
    with open(watchlist_path, encoding="utf-8") as fh:
        cfg = json.load(fh)
    tokens = cfg["tokens"]
    price_move = float(cfg.get("price_move_pct", 10))
    liq_drop = float(cfg.get("liquidity_drop_pct", 25))

    cg = CoinGeckoClient()
    sol = SolanaClient()
    baselines: dict[str, dict] = {}
    done = 0

    print(f"TailScout watch: {len(tokens)} token(s), every {interval}s. "
          f"Alerts: price ±{price_move}%, liquidity -{liq_drop}%. Ctrl-C to stop.")
    while rounds is None or done < rounds:
        done += 1
        for entry in tokens:
            mint = entry["mint"]
            label = entry.get("label", mint[:8])
            try:
                r = analyse(mint, cg, sol)
            except Exception as e:  # keep watching the rest of the list
                print(f"[{_now()}] {label}: fetch failed ({e}); will retry next round.")
                continue
            base = baselines.get(mint)
            if base is None:
                baselines[mint] = r
                print(f"[{_now()}] {label} baseline: {_price(r['price_usd'])}, "
                      f"risk {r['risk_score']}/100 ({r['risk_band']})")
                continue
            alerts = []
            if base["price_usd"] and r["price_usd"]:
                move = (r["price_usd"] - base["price_usd"]) / base["price_usd"] * 100
                if abs(move) >= price_move:
                    alerts.append(f"price moved {move:+.2f}% vs baseline "
                                  f"({_price(base['price_usd'])} → {_price(r['price_usd'])})")
            bl, rl = base.get("top_pool_liquidity_usd"), r.get("top_pool_liquidity_usd")
            if bl and rl:
                drop = (bl - rl) / bl * 100
                if drop >= liq_drop:
                    alerts.append(f"top-pool liquidity fell {drop:.1f}% "
                                  f"(${bl:,.0f} → ${rl:,.0f})")
            for a in alerts:
                line = f"[{_now()}] 🚨 ALERT {label} ({mint}): {a}"
                print(line)
                with open(log_path, "a", encoding="utf-8") as lf:
                    lf.write(line + "\n")
        if rounds is None or done < rounds:
            time.sleep(interval)
