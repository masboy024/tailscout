"""TailScout due-diligence pipeline.

Gathers CoinGecko market/onchain data + Solana onchain mint facts for one
token, scores the risk with transparent rules, and renders a Markdown memo
in which every figure is traceable to the call that produced it.
"""

from __future__ import annotations

import datetime as _dt

from .coingecko import CoinGeckoClient, CoinGeckoError
from .geckoterminal import GeckoTerminalClient, GeckoTerminalError
from .solana import SolanaClient, SolanaError

_BASE58 = set("123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz")


def looks_like_mint(value: str) -> bool:
    """A Solana mint is a 32-44 char base58 string."""
    return 32 <= len(value) <= 44 and all(c in _BASE58 for c in value)


def _f(value, default=None):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _money(value) -> str:
    v = _f(value)
    if v is None:
        return "n/a"
    if v >= 1_000_000_000:
        return f"${v / 1e9:,.2f}B"
    if v >= 1_000_000:
        return f"${v / 1e6:,.2f}M"
    if v >= 1_000:
        return f"${v / 1e3:,.1f}K"
    return f"${v:,.2f}"


def _pct(value, digits=2) -> str:
    v = _f(value)
    return "n/a" if v is None else f"{v:+.{digits}f}%"


def _price(value) -> str:
    """USD price without scientific notation (long-tail prices are tiny)."""
    v = _f(value)
    if v is None:
        return "n/a"
    if v >= 1:
        return f"${v:,.2f}"
    if v >= 0.01:
        return f"${v:.4f}"
    text = f"{v:.10f}".rstrip("0")
    if text.endswith("."):
        text += "0"
    return f"${text}"


# --------------------------------------------------------------------------
# Risk rules. Each rule: (points, flag text built from the evidence).
# The full table also lives in the README so judges can audit the scoring.
# --------------------------------------------------------------------------
def score_risk(f: dict) -> tuple[int, str, list[str]]:
    score = 0
    flags: list[str] = []

    if f["mint_authority"]:
        score += 35
        flags.append(f"Mint authority is LIVE ({f['mint_authority']}) — "
                     "the supply can be inflated at any time. (+35)")
    if f["freeze_authority"]:
        score += 25
        flags.append(f"Freeze authority is LIVE ({f['freeze_authority']}) — "
                     "holder accounts can be frozen. (+25)")

    conc = f.get("concentration") or {}
    top10 = conc.get("top10_pct")
    if top10 is not None:
        if top10 > 50:
            score += 20
            flags.append(f"Top 10 accounts hold {top10:.1f}% of supply — "
                         "extreme holder concentration. (+20)")
        elif top10 > 30:
            score += 10
            flags.append(f"Top 10 accounts hold {top10:.1f}% of supply — "
                         "elevated holder concentration. (+10)")

    liq = f.get("top_pool_liquidity_usd")
    if liq is not None:
        if liq < 10_000:
            score += 20
            flags.append(f"Top pool liquidity is only {_money(liq)} — "
                         "exits will move the price hard. (+20)")
        elif liq < 50_000:
            score += 10
            flags.append(f"Top pool liquidity is {_money(liq)} — thin. (+10)")

    vol = f.get("volume_24h_usd")
    if vol is not None and vol < 1_000:
        score += 10
        flags.append(f"24h volume is {_money(vol)} — near-dead market. (+10)")

    if not f.get("coingecko_coin_id"):
        score += 5
        flags.append("Token is not indexed as a CoinGecko coin (long-tail / "
                     "unverified listing). (+5)")

    score = min(score, 100)
    band = ("LOW" if score < 25 else "MODERATE" if score < 50
            else "HIGH" if score < 75 else "EXTREME")
    return score, band, flags


def analyse_pool_only(mint: str, gt: GeckoTerminalClient) -> dict:
    """Top-pool fields for a mint (used when the mint was resolved from a
    CoinGecko coin id rather than given directly)."""
    out: dict = {"top_pool_address": None, "top_pool_liquidity_usd": None,
                 "top_pool_volume_24h_usd": None}
    try:
        pools = gt.token_pools(mint)
    except GeckoTerminalError:
        return out
    if pools:
        best = max(pools, key=lambda p: _f(
            (p.get("attributes") or {}).get("reserve_in_usd")) or 0)
        pattrs = best.get("attributes", {})
        out["top_pool_address"] = pattrs.get("address")
        out["top_pool_liquidity_usd"] = _f(pattrs.get("reserve_in_usd"))
        out["top_pool_volume_24h_usd"] = _f(
            (pattrs.get("volume_usd") or {}).get("h24"))
    return out


def analyse(target: str, cg: CoinGeckoClient, sol: SolanaClient,
            gt: GeckoTerminalClient | None = None) -> dict:
    """Run the full pipeline for one token. `target` may be a Solana mint
    address or a CoinGecko coin id / symbol / name. Never invents a number:
    anything a source refused to give is recorded as None and said so."""
    gt = gt or GeckoTerminalClient()
    report: dict = {"input": target,
                    "fetched_at": _dt.datetime.now(_dt.timezone.utc).isoformat(),
                    "warnings": []}

    mint = target if looks_like_mint(target) else None
    coin_id = None if mint else target.strip().lower()

    # --- resolve a symbol/name input to a coin id + Solana mint ---
    if mint is None:
        hits = cg.search(target)
        if not hits:
            raise CoinGeckoError(f"no CoinGecko coin matches '{target}'")
        coin_id = hits[0]["id"]

    # --- token identity + headline numbers ---
    attrs: dict = {}
    if mint:
        if cg.has_key:
            try:
                attrs = cg.onchain_token(mint).get("attributes", {})
            except CoinGeckoError:
                attrs = {}
        if not attrs:
            # Keyless path: GeckoTerminal (CoinGecko's DEX data engine).
            attrs = gt.token(mint).get("attributes", {})
    report["name"] = attrs.get("name")
    report["symbol"] = attrs.get("symbol")
    report["price_usd"] = _f(attrs.get("price_usd"))
    report["fdv_usd"] = _f(attrs.get("fdv_usd"))
    report["market_cap_usd"] = _f(attrs.get("market_cap_usd"))
    report["volume_24h_usd"] = _f((attrs.get("volume_usd") or {}).get("h24"))
    report["total_supply_normalized"] = _f(attrs.get("normalized_total_supply"))
    if attrs.get("coingecko_coin_id"):
        coin_id = attrs["coingecko_coin_id"]
    report["coingecko_coin_id"] = coin_id

    # --- top pool + liquidity ---
    report["top_pool_address"] = None
    report["top_pool_liquidity_usd"] = None
    report["top_pool_volume_24h_usd"] = None
    if mint:
        try:
            pools = gt.token_pools(mint)
        except GeckoTerminalError as e:
            pools = []
            report["warnings"].append(f"Pool data unavailable: {e}")
        if pools:
            best = max(pools, key=lambda p: _f(
                (p.get("attributes") or {}).get("reserve_in_usd")) or 0)
            pattrs = best.get("attributes", {})
            report["top_pool_address"] = pattrs.get("address")
            report["top_pool_liquidity_usd"] = _f(pattrs.get("reserve_in_usd"))
            report["top_pool_volume_24h_usd"] = _f(
                (pattrs.get("volume_usd") or {}).get("h24"))

    # --- CoinGecko coin market data (when the token is indexed) ---
    report["market_cap_rank"] = None
    report["ath_change_pct"] = None
    report["change_7d_pct"] = None
    report["change_30d_pct"] = None
    if coin_id:
        try:
            coin = cg.coin_market_data(coin_id)
            md = coin.get("market_data", {})
            report["market_cap_rank"] = coin.get("market_cap_rank")
            report["ath_change_pct"] = (md.get("ath_change_percentage") or {}).get("usd")
            report["change_7d_pct"] = md.get("price_change_percentage_7d")
            report["change_30d_pct"] = md.get("price_change_percentage_30d")
            # CoinGecko coin data is canonical for indexed coins: it wins
            # over the per-chain token figures (whose FDV reflects only the
            # bridged on-chain supply, not the coin's global supply).
            for field, key in (("price_usd", "current_price"),
                               ("market_cap_usd", "market_cap"),
                               ("fdv_usd", "fully_diluted_valuation"),
                               ("volume_24h_usd", "total_volume")):
                value = (md.get(key) or {}).get("usd")
                if value is not None:
                    report[field] = _f(value)
            if report["name"] is None:
                report["name"] = coin.get("name")
                report["symbol"] = (coin.get("symbol") or "").upper()
            if mint is None:
                mint = (coin.get("platforms") or {}).get("solana")
                if mint:
                    # Fill pool data now that the mint is known.
                    sub = analyse_pool_only(mint, gt)
                    report.update({k: v for k, v in sub.items()
                                   if report.get(k) is None})
        except CoinGeckoError as e:
            report["warnings"].append(f"Coin market data unavailable: {e}")

    if not mint:
        raise CoinGeckoError(
            f"'{target}' has no Solana mint on CoinGecko; cannot run onchain checks.")
    report["mint"] = mint

    # --- Solana onchain facts ---
    mint_info = sol.mint_info(mint)
    report["mint_authority"] = mint_info["mint_authority"]
    report["freeze_authority"] = mint_info["freeze_authority"]
    report["decimals"] = mint_info["decimals"]
    report["supply_raw"] = mint_info["supply_raw"]
    report["token_program"] = mint_info["program"]

    holders = sol.largest_holders(mint)
    if holders and report["supply_raw"]:
        supply = report["supply_raw"]
        shares = [h["amount_raw"] / supply * 100 for h in holders]
        report["concentration"] = {
            "top1_pct": sum(shares[:1]),
            "top5_pct": sum(shares[:5]),
            "top10_pct": sum(shares[:10]),
            "accounts_seen": len(holders),
        }
    else:
        report["concentration"] = None
        report["warnings"].append(
            "Holder concentration unavailable this run (public RPC "
            "rate-limits getTokenLargestAccounts); scoring skipped that rule.")

    score, band, flags = score_risk(report)
    report["risk_score"] = score
    report["risk_band"] = band
    report["flags"] = flags
    report["sources"] = {
        "coingecko_calls": list(cg.calls),
        "geckoterminal_calls": list(gt.calls),
        "solana_calls": list(sol.calls),
    }
    return report


def render_memo(r: dict) -> str:
    conc = r.get("concentration") or {}
    lines = [
        f"# TailScout memo — {r.get('name') or 'Unknown token'} "
        f"({r.get('symbol') or '?'})",
        "",
        f"**Mint:** `{r['mint']}`  ",
        f"**Fetched:** {r['fetched_at']}  ",
        f"**Risk score: {r['risk_score']}/100 — {r['risk_band']}**",
        "",
        "## Market (CoinGecko / GeckoTerminal)",
        "",
        f"- Price: **{_price(r.get('price_usd'))}**",
        f"- Market cap: {_money(r.get('market_cap_usd'))} · "
        f"FDV: {_money(r.get('fdv_usd'))}",
        f"- 24h volume: {_money(r.get('volume_24h_usd'))}",
        f"- Market cap rank: {r.get('market_cap_rank') or 'unranked'} · "
        f"vs ATH: {_pct(r.get('ath_change_pct'))}",
        f"- Change 7d: {_pct(r.get('change_7d_pct'))} · "
        f"30d: {_pct(r.get('change_30d_pct'))}",
        f"- Top pool: `{r.get('top_pool_address') or 'n/a'}` · "
        f"liquidity {_money(r.get('top_pool_liquidity_usd'))} · "
        f"24h pool volume {_money(r.get('top_pool_volume_24h_usd'))}",
        "",
        "## Onchain (Solana RPC)",
        "",
        f"- Mint authority: **{r.get('mint_authority') or 'none (renounced)'}**",
        f"- Freeze authority: **{r.get('freeze_authority') or 'none (renounced)'}**",
        f"- Decimals: {r.get('decimals')} · program: {r.get('token_program')}",
    ]
    if conc:
        lines += [
            f"- Holder concentration (top {conc['accounts_seen']} accounts): "
            f"top 1 = {conc['top1_pct']:.1f}%, top 5 = {conc['top5_pct']:.1f}%, "
            f"top 10 = {conc['top10_pct']:.1f}% of supply",
        ]
    lines += ["", "## Risk flags", ""]
    if r["flags"]:
        lines += [f"- ⚠️ {flag}" for flag in r["flags"]]
    else:
        lines.append("- No rule fired. (Absence of flags is not a guarantee — "
                     "always do your own research.)")
    if r.get("warnings"):
        lines += ["", "## Data gaps in this run", ""]
        lines += [f"- {w}" for w in r["warnings"]]
    lines += [
        "",
        "---",
        f"Sources — CoinGecko API calls: {', '.join(r['sources']['coingecko_calls']) or 'none'} · "
        f"GeckoTerminal calls: {', '.join(r['sources'].get('geckoterminal_calls', [])) or 'none'} · "
        f"Solana RPC calls: {', '.join(r['sources']['solana_calls']) or 'none'}.",
        "Market data by CoinGecko API; DEX pool data by GeckoTerminal "
        "(CoinGecko). Onchain data via Solana JSON-RPC. "
        "Generated by TailScout. Not financial advice.",
        "",
    ]
    return "\n".join(lines)
