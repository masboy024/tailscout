# TailScout — a due-diligence & watch agent for Solana's long tail

**Know before you ape.** Paste any Solana token mint address and TailScout
produces a grounded risk memo in under a minute — price, market cap, liquidity,
mint/freeze authority, holder concentration — where **every number is
traceable to the CoinGecko API call or Solana RPC call that produced it**.
In watch mode it keeps an eye on your tokens and alerts you when price or
liquidity moves breach the thresholds you set.

Built for the **Long Tail: AI Agents with CoinGecko Data** hackathon
(Superteam Earn × CoinGecko), AI Agents track. Everything here was built from
scratch during the hackathon (from 1 Dec 2026) — there is no earlier version
of this project.

## Screenshots (real live runs, 3 Dec 2026)

Scouting BONK — authorities renounced, deep top pool → **0/100 LOW**:

![TailScout scouting BONK: risk 0/100 LOW](docs/screenshot-scout-bonk.png)

Scouting USDC — both authorities live by design → **60/100 HIGH**, with the
authority addresses printed as evidence:

![TailScout scouting USDC: risk 60/100 HIGH with live mint and freeze authority flags](docs/screenshot-scout-usdc.png)

Watch mode — baseline first, then alerts when a threshold is breached
(captured with 0% smoke-test thresholds, `examples/watch-demo.json`):

![TailScout watch mode firing price and liquidity alerts on BONK](docs/screenshot-watch.png)

Full text memos from live runs are in `examples/`
(`memo-bonk.md`, `memo-jup.md`, `memo-usdc.md`).

## Quick start (setup)

Requirements: **Python 3.10+**. Nothing to install — standard library only.

```bash
git clone <this repo> && cd tailscout

# 1) Due-diligence memo for any Solana mint (or a CoinGecko coin id/symbol)
python3 main.py scout DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263 --out memo.md
python3 main.py scout bonk            # symbol / coin-id input works too

# 2) Demo: scout the bundled examples (BONK + JUP) into examples/
python3 main.py demo

# 3) Watch mode: poll watchlist.json, alert on price/liquidity breaches
python3 main.py watch --interval 300
```

No API key is required. TailScout runs on the CoinGecko **free public API**
plus GeckoTerminal (CoinGecko's DEX data engine) and the public Solana RPC.
An optional `.env` file (see `.env.example`, no real keys in the repo) only
raises limits and unlocks more endpoints:

```bash
COINGECKO_API_KEY=        # optional Demo key, or the hackathon Analyst key
COINGECKO_API_PRO=        # set to 1 when the key is a Pro/Analyst key
SOLANA_RPC_URL=           # optional; defaults to the public mainnet RPC.
                          # A full RPC unlocks holder-concentration data,
                          # which public endpoints rate-limit heavily.
```

## How it works (architecture)

TailScout is a small pipeline of single-responsibility modules — no
framework, no dependencies:

```
            ┌──────────────────── CoinGecko REST ────────────────────┐
 mint ───►  │ /coins/{id} · /coins/markets · /search                 │
 address    │ /onchain/... (with key)  ── or ──  GeckoTerminal       │
    │       │ token info + pools (keyless, same onchain dataset)     │
    │       └──────────────────────────┬─────────────────────────────┘
    │                                  ▼
    │       ┌──────────── Solana JSON-RPC ───────────┐      market +
    └─────► │ getAccountInfo (mint/freeze authority) │ ──►  onchain facts
            │ getTokenSupply · getTokenLargestAccounts│
            └──────────────────────────┬─────────────────┘
                                       ▼
                        src/agent.py — rule-based scoring
                        (each flag keeps its evidence figure)
                                       ▼
                        Markdown memo (terminal + file)
                        with a Sources footer + attribution

 watch mode (src/watch.py): same pipeline on a timer per watchlist
 token; first reading = baseline; breaches → console + alerts.log
```

- `src/coingecko.py` — CoinGecko REST client. Key optional; retries with
  backoff; paces calls for the free tier.
- `src/geckoterminal.py` — GeckoTerminal client: the keyless path to
  CoinGecko's onchain dataset (token info + pools).
- `src/solana.py` — Solana JSON-RPC client (mint account, supply, largest
  holders), with the same retry/backoff discipline.
- `src/agent.py` — the pipeline: gather → score → render the memo.
- `src/watch.py` — watchlist polling and the alert engine.
- `main.py` — CLI: `scout | watch | demo`.

## What the memo contains

| Section | Data | Source |
|---|---|---|
| Price, market cap, FDV, 24h volume | live | CoinGecko `/coins/{id}`, `/coins/markets` |
| Rank, distance from ATH, 7d/30d change | live | CoinGecko `/coins/{id}` |
| Token identity for a raw mint (name, symbol, coin id) | live | GeckoTerminal token endpoint (CoinGecko onchain data engine); CoinGecko onchain `/onchain/networks/solana/tokens/{mint}` when a key is configured |
| Top pool, liquidity (reserve USD), pool 24h volume | live | GeckoTerminal pools endpoint |
| Mint authority, freeze authority, decimals, supply | onchain | Solana RPC `getAccountInfo` (jsonParsed) |
| Holder concentration (top 1/5/10 share of supply) | onchain | Solana RPC `getTokenLargestAccounts` (needs a full RPC; skipped with an explicit note otherwise) |
| Risk score + flags | computed | transparent rules below — every flag prints its evidence |

## Risk scoring (auditable, no black box)

| Rule | Points |
|---|---|
| Mint authority still live (supply can be inflated) | +35 |
| Freeze authority still live (accounts can be frozen) | +25 |
| Top 10 accounts hold > 50% of supply | +20 |
| Top 10 accounts hold > 30% of supply | +10 |
| Top-pool liquidity < $10,000 | +20 |
| Top-pool liquidity < $50,000 | +10 |
| 24h volume < $1,000 (near-dead market) | +10 |
| Token not indexed as a CoinGecko coin | +5 |

Bands: 0–24 **LOW** · 25–49 **MODERATE** · 50–74 **HIGH** · 75–100 **EXTREME**.
If a data source refuses a call, the memo says so under "Data gaps" and the
affected rule is skipped — TailScout never fills a gap with a guess.

## Example output (real run, 3 Dec 2026)

`python3 main.py scout DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263` produced:

```markdown
# TailScout memo — Bonk (Bonk)

**Mint:** `DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263`
**Fetched:** 2026-12-03T05:58:13.668523+00:00
**Risk score: 0/100 — LOW**

## Market (CoinGecko / GeckoTerminal)

- Price: **$0.00000207**
- Market cap: $182.51M · FDV: $182.51M
- 24h volume: $20.03M
- Market cap rank: 159 · vs ATH: -96.45%
- Change 7d: -5.53% · 30d: -25.16%
- Top pool: `5zpyutJu9ee6jFymDGoK7F6S5Kczqtc9FomP3ueKuyA9` · liquidity $208.9K · 24h pool volume $471.8K

## Onchain (Solana RPC)

- Mint authority: **none (renounced)**
- Freeze authority: **none (renounced)**
- Decimals: 5 · program: spl-token

## Risk flags

- No rule fired. (Absence of flags is not a guarantee — always do your own research.)

## Data gaps in this run

- Holder concentration unavailable this run (public RPC rate-limits getTokenLargestAccounts); scoring skipped that rule.

---
Sources — CoinGecko API calls: /coins/bonk · GeckoTerminal calls: /networks/solana/tokens/DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263, /networks/solana/tokens/DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263/pools · Solana RPC calls: getAccountInfo.
Market data by CoinGecko API; DEX pool data by GeckoTerminal (CoinGecko). Onchain data via Solana JSON-RPC. Generated by TailScout. Not financial advice.
```

## How CoinGecko API is used

CoinGecko data is the core of the product, not decoration:

- **`/coins/{id}`** — canonical market data for indexed coins: current price,
  market cap, FDV, total volume, market-cap rank, ATH distance, 7d/30d price
  change. These figures override per-chain token figures when both exist.
- **`/coins/markets`** and **`/search`** — market rows and resolving a
  symbol/name a user types into a CoinGecko coin id.
- **Onchain API** (`/onchain/networks/solana/tokens/{mint}`,
  `/onchain/networks/solana/trending_pools`) — used when an API key is
  configured. In practice the per-token onchain endpoints answer 401 without
  a key, so keyless runs source the same CoinGecko onchain dataset through
  **GeckoTerminal** (CoinGecko's DEX aggregator and the engine behind the
  onchain API): token info (price, FDV, supply, `coingecko_coin_id`) and pool
  data (reserve/liquidity USD, pool volume). The memo's "Sources" footer
  lists every call actually made, so the provenance of each number is
  checkable.
- With the hackathon's complimentary **Analyst key** in `.env`, the client
  automatically switches to the official onchain endpoints and higher limits
  — no code change.

Attribution: every memo carries "Market data by CoinGecko API; DEX pool data
by GeckoTerminal (CoinGecko)", per the CoinGecko attribution guide, and the
screenshots above show that footer on real output.

## How Solana is used

- **Onchain mint forensics via Solana JSON-RPC**: `getAccountInfo` with
  `jsonParsed` encoding reads the SPL mint account itself — mint authority,
  freeze authority, decimals, supply — the facts that decide whether a
  token's supply or holders can be manipulated. `getTokenSupply` and
  `getTokenLargestAccounts` add live supply and holder concentration.
- **Real tokens, real pools**: TailScout analyses actual Solana mints and
  their live DEX pools (Raydium/Orca/etc. via CoinGecko's onchain data), and
  watch mode monitors those same pools' liquidity over time.
- No wallet or signing is needed for the read-only agent; the Solana usage is
  onchain data, which the hackathon rules explicitly accept.

## Watch mode

`watchlist.json` lists mints with two thresholds: `price_move_pct`
(default 10%) and `liquidity_drop_pct` (default 25%). The first reading per
token becomes its baseline; later breaches print an alert and append to
`alerts.log`. `examples/watch-demo.json` is a smoke-test config with 0%
thresholds so an alert fires on the second reading — handy for a 1-minute
demo.

## Layout

```
main.py            CLI: scout | watch | demo
src/coingecko.py   CoinGecko REST client (key optional, retry/backoff)
src/geckoterminal.py  GeckoTerminal client (keyless CoinGecko onchain data)
src/solana.py      Solana JSON-RPC client
src/agent.py       pipeline, risk scoring, memo renderer
src/watch.py       watchlist polling + alert engine
examples/          real memo outputs from live runs + demo watchlist
docs/              screenshots from real live runs
```

## Known limitations (the honest list)

1. **CoinGecko's per-token onchain endpoints are key-gated in practice.**
   Without an API key they return 401, so keyless runs read the same
   CoinGecko onchain dataset via GeckoTerminal instead. With any Demo/
   Analyst/Pro key in `.env` the client uses the official onchain endpoints
   directly. Either way, the memo's Sources footer names the calls that
   were actually made.
2. **Holder concentration is inactive on free public RPCs.** The public
   Solana endpoints rate-limit `getTokenLargestAccounts` too hard to rely
   on, so the top-10-holder rules are skipped and the memo discloses this
   under "Data gaps". Point `SOLANA_RPC_URL` at a full RPC provider and
   the rule activates with no code change.
3. Free public APIs are rate-limited; the clients pace calls and retry with
   backoff, and the memo discloses any data gap instead of hiding it.
4. Not financial advice. A low score means no rule fired — it is not a
   guarantee of safety.
