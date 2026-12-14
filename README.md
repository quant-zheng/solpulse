![screenshot](assets/screenshot.png)

---

# SolPulse

**Solana perpetual positioning radar.** CoinGecko gives you 1,200 raw funding rows.
SolPulse gives you the conclusion: who is crowded, where the cross-venue gap is, and
what it means for your next trade.

Live: **https://getsolscope.top/pulse/**

Built for the [Long Tail hackathon](https://superteam.fun/earn/hackathon/long-tail)
(Trading & Financial Markets track) by CoinGecko API × Superteam.

---

## The problem

SOL trades on 40+ perpetual venues. Each one quotes its own funding rate, its own open
interest, its own basis. The raw data is public — CoinGecko's `/derivatives` endpoint
returns all of it — but a trader cannot read 1,200 rows and answer the only question
that matters:

> Is the crowd already long or short, and where is the mispricing?

## What SolPulse does

It aggregates every unexpired perpetual contract, filters to the Solana ecosystem, and
reduces each asset to one line plus one verdict.

| Column | What it is |
|---|---|
| Open interest | Summed across every venue, in USD |
| Funding | **OI-weighted** average, so a tiny venue cannot skew the read |
| Venue gap | The spread between the cheapest and most expensive funding rate on the same asset — that spread is the arbitrage |
| Signal | One of `Crowded long`, `Crowded short`, `Cross-venue gap`, `OI vs price divergence`, `Balanced` |

Expand a row and you get every venue, its funding, its OI, its basis and its spread —
plus the funding history SolPulse has been recording every five minutes.

## Why the gap matters more than the level

A funding rate of `+0.0014%` on SOL tells you almost nothing on its own. What matters is
that on the same asset, at the same moment, one venue pays `-0.0161%` and another pays
`+0.0050%`. That 2 basis point spread is a real, executable difference — and it is
invisible in any single-venue view.

So the headline metric is dispersion, not the average.

## Coverage (live, 2026-12-14)

| Metric | Value |
|---|---|
| Contracts pulled | 1,500 unexpired perps (the API caps at 15 pages × 100) |
| Distinct assets | 189 |
| Solana-ecosystem contracts | 54–56, across 7 assets |
| SOL alone | 44 contracts · $2.99B open interest |
| SOL venues tracked | 40+ |

The seven assets are SOL, WIF, JUP, RENDER, KMNO, PUMP and TENSOR. That is not a
shortlist we picked — it is the entire Solana-ecosystem subset of CoinGecko's perp
universe. The other 182 assets are CEX majors (BTC, ETH, XRP…) and tokenised RWAs.
Adding a coin that has no perp market would add a row with no venues, so the map in
`engine.py` is limited to assets that actually have contracts.

Including SOL itself, 54 of 1,500 unexpired contracts (3.6%) belong to the Solana
ecosystem — but SOL alone carries 44 of them, which is why "SOL trades on 40+ venues"
is the central fact of this product.

## Signals

| Code | Trigger | Reading |
|---|---|---|
| `Crowded long` | OI-weighted funding ≥ +0.03% | Longs pay to stay. Late longs get paid to leave. |
| `Crowded short` | ≤ −0.03% | Squeeze fuel — the crowd is already short. |
| `Cross-venue gap` | Dispersion ≥ 0.02 pp | Long the cheap side, short the expensive side. |
| `OI vs price divergence` | Price ≤ −5% and funding > 0 | Longs still paying to hold a falling position. |
| `Balanced` | none of the above | No edge in the funding market right now. |

## Architecture

Zero third-party Python dependencies — the standard library only.

```
CoinGecko /derivatives (paginated, 12 pages)
        │
        ▼
   engine.py  ── aggregate per coin · OI-weighted funding · dispersion · signal
        │
        ├──► /api/markets        live view
        ├──► /api/history        funding series from SQLite snapshots
        └──► snapshot thread     one row per asset every 5 minutes
```

The snapshot job is what makes the product compound: the longer it runs, the more
funding history the detail view has.

## Run it

Zero third-party dependencies — nothing to `pip install`. Python 3.9+.

```bash
COINGECKO_PRO_KEY=your_key python3 app.py
# http://127.0.0.1:8090
```

## API

```
GET /api/markets          -> { assets: [...], meta: {...} }
GET /api/history?coin=solana -> funding/OI snapshots
GET /api/health
```

## Limitations

- **Funding intervals differ by venue** (8h on most, 1h/4h on some). Every rate is
  normalised to an 8-hour equivalent before aggregation (`rate x 8 / interval`), using the
  per-venue interval table in `engine.py`; venues not in the table are treated as 8h.
- Open interest is exchange-reported and can lag or be missing on smaller venues.
- The snapshot history starts when the service starts; it is not backfilled.
- Signals are descriptive, not a strategy. They tell you what the positioning is — not
  what price will do next.

## License

MIT
