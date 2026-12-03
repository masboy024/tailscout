#!/usr/bin/env python3
"""TailScout — a due-diligence & watch agent for Solana's long tail.

Usage:
  python main.py scout <MINT_ADDRESS> [--out memo.md]
  python main.py watch [--watchlist watchlist.json] [--interval 300] [--rounds N]
  python main.py demo            # scout the bundled example tokens

No API key is required (CoinGecko free public API). Set COINGECKO_API_KEY
in the environment to raise rate limits / unlock pool detail endpoints.
Market data by CoinGecko API.
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.agent import analyse, render_memo          # noqa: E402
from src.coingecko import CoinGeckoClient           # noqa: E402
from src.solana import SolanaClient                 # noqa: E402
from src.watch import run_watch                     # noqa: E402

DEMO_MINTS = [
    ("BONK", "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"),
    ("JUP", "JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN"),
]


def _scout(mint: str, out: str | None) -> int:
    cg = CoinGeckoClient()
    sol = SolanaClient()
    report = analyse(mint, cg, sol)
    memo = render_memo(report)
    print(memo)
    if out:
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(memo)
        print(f"(memo saved to {out})")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="tailscout", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_scout = sub.add_parser("scout", help="due-diligence memo for one mint")
    p_scout.add_argument("mint")
    p_scout.add_argument("--out", default=None, help="also save the memo to this file")

    p_watch = sub.add_parser("watch", help="poll a watchlist and alert on moves")
    p_watch.add_argument("--watchlist", default="watchlist.json")
    p_watch.add_argument("--interval", type=int, default=300)
    p_watch.add_argument("--rounds", type=int, default=None)

    sub.add_parser("demo", help="scout the bundled example tokens")

    args = parser.parse_args()
    if args.cmd == "scout":
        return _scout(args.mint, args.out)
    if args.cmd == "watch":
        run_watch(args.watchlist, interval=args.interval, rounds=args.rounds)
        return 0
    if args.cmd == "demo":
        for label, mint in DEMO_MINTS:
            print(f"\n{'=' * 70}\n{label}\n{'=' * 70}")
            _scout(mint, f"examples/memo-{label.lower()}.md")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
