> **作品集项目** · 作者：郑汪洋（闲鱼「代码杂货铺」）
> 承接 Python 脚本定制 / 数据采集 / Excel 报表 · [看作品集](https://github.com/quant-zheng)

---

![screenshot](assets/screenshot.png)

---

# SolPulse

**Solana perpetual positioning radar.** CoinGecko gives you 1,200 raw funding rows.
SolPulse gives you the conclusion: who is crowded, where the cross-venue gap is, and
what it means for your next trade.

Live: **http://47-85-60-231.sslip.io/pulse/**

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

## Coverage (live)

| Metric | Value |
|---|---|
| Contracts pulled | 1,200 unexpired perps |
| Distinct assets | 141 |
| Solana-ecosystem contracts | 51–54 |
| Solana open interest | ~$3.6B |
| Solana 24h volume | ~$16B |
| SOL venues tracked | 40+ |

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
