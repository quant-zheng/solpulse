"""SolPulse — Solana perpetual positioning radar.

Pulls every unexpired perpetual contract from the CoinGecko Analyst API,
aggregates them per asset, and turns raw funding / open-interest rows into a
positioning verdict. Zero third-party Python dependencies.
"""
import json
import os
import sqlite3
import threading
import time
import urllib.parse
import urllib.request

KEY = os.environ.get("COINGECKO_PRO_KEY", "").strip()
BASE = "https://pro-api.coingecko.com/api/v3"
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "solpulse.db")
CACHE_TTL = 120

H = {"x-cg-pro-api-key": KEY, "Accept": "application/json",
     "User-Agent": "SolPulse/0.1 (hackathon build)"}

_lock = threading.Lock()
_cache = {"ts": 0, "rows": []}

# Solana ecosystem coins that have perp markets on CoinGecko.
SOLANA_COINS = {
    "solana": "SOL",
    "dogwifcoin": "WIF",
    "jupiter-exchange-solana": "JUP",
    "render-token": "RENDER",
    "kamino": "KMNO",
    "pump-fun": "PUMP",
    "bonk": "BONK",
    "raydium": "RAY",
    "jito": "JTO",
    "pyth-network": "PYTH",
    "helius": "HNT",
}


def _get(path, params=None, timeout=25):
    url = BASE + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers=H)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "ignore"))


def all_contracts():
    """Every unexpired perp contract, paginated and cached."""
    with _lock:
        if time.time() - _cache["ts"] < CACHE_TTL and _cache["rows"]:
            return _cache["rows"]

    rows, page = [], 1
    while page <= 15:
        batch = _get("/derivatives", {"include_tickers": "unexpired", "page": page})
        if not batch:
            break
        rows.extend(batch)
        if len(batch) < 100:
            break
        page += 1

    with _lock:
        _cache["ts"] = time.time()
        _cache["rows"] = rows
    return rows


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def _signal(funding, dispersion, oi, change):
    """Turn aggregates into one plain-language verdict."""
    if oi <= 0:
        return {"code": "no_data", "label": "No data", "detail": "No live contract."}

    if funding >= 0.02:
        return {"code": "crowded_long", "label": "Crowded long",
                "detail": f"Longs pay {funding:.4f}% per 8h equivalent. Positioning is stretched; "
                          "funding flips are where late longs get paid to leave."}
    if funding <= -0.02:
        return {"code": "crowded_short", "label": "Crowded short",
                "detail": f"Shorts pay {abs(funding):.4f}% per 8h equivalent. Squeeze fuel — "
                          "the crowd is already short."}
    if abs(dispersion) >= 0.02:
        return {"code": "venue_gap", "label": "Cross-venue gap",
                "detail": f"Funding differs by {dispersion:.4f} pp between venues. "
                          "That gap is the arbitrage: long the cheap side, short the expensive side."}
    if change <= -5 and funding > 0:
        return {"code": "oi_divergence", "label": "OI vs price divergence",
                "detail": "Price is down while funding stays positive — longs are still paying "
                          "to hold falling positions."}
    return {"code": "balanced", "label": "Balanced",
            "detail": f"Funding {funding:+.4f}% and no venue is an outlier."}


# Funding intervals differ by venue (1h, 4h, 8h). Comparing raw rates across venues is
# misleading, so every rate is normalised to an 8-hour equivalent:
#     rate_8h = rate_per_interval * (8 / interval_hours)
VENUE_INTERVAL_H = (
    ("hyperliquid", 1.0), ("drift", 1.0), ("jupiter", 1.0), ("dydx", 1.0),
    ("vertex", 1.0), ("paradex", 1.0), ("apex", 4.0),
    ("binance", 8.0), ("bybit", 8.0), ("okx", 8.0), ("bitget", 8.0),
    ("gate", 8.0), ("kucoin", 8.0), ("mexc", 8.0), ("htx", 8.0), ("huobi", 8.0),
    ("bitmex", 8.0), ("deribit", 8.0), ("coinex", 8.0), ("phemex", 8.0),
)
NORMALISE_TO_H = 8.0


def _venue_interval_h(row):
    name = str(row.get("market") or row.get("exchange_id") or "").lower()
    for key, hours in VENUE_INTERVAL_H:
        if key in name:
            return hours
    return NORMALISE_TO_H


def _funding_8h(row):
    """Funding rate in percent, normalised to an 8-hour period.

    CoinGecko already reports funding_rate in percent (0.01 = 0.01%), so there is no
    further scaling here - only the interval normalisation.
    """
    rate_pct = _f(row.get("funding_rate"))
    return rate_pct * (NORMALISE_TO_H / _venue_interval_h(row))


def aggregate():
    rows = all_contracts()
    grouped = {}
    for r in rows:
        cid = r.get("coin_id")
        if cid not in SOLANA_COINS:
            continue
        grouped.setdefault(cid, []).append(r)

    out = []
    for cid, subs in grouped.items():
        oi = sum(_f(r.get("open_interest")) for r in subs)
        vol = sum(_f(r.get("volume_24h")) for r in subs)
        if oi > 0:
            funding = sum(_funding_8h(r) * _f(r.get("open_interest")) for r in subs) / oi
        else:
            funding = 0.0

        # CoinGecko reports funding_rate as a decimal fraction (0.0001 = 0.01%).
        # Everything downstream — display, thresholds, history — works in percent.
        frs = [_funding_8h(r) for r in subs]
        dispersion = (max(frs) - min(frs)) if frs else 0.0
        changes = [_f(r.get("price_percentage_change_24h")) for r in subs]
        change = sum(changes) / len(changes) if changes else 0.0
        bases = [_f(r.get("basis")) for r in subs]
        basis = sum(bases) / len(bases) if bases else 0.0

        venues = sorted(
            (
                {
                    "exchange": r.get("market") or r.get("exchange_id"),
                    "symbol": r.get("symbol"),
                    "funding": _funding_8h(r),
                    "funding_raw": _f(r.get("funding_rate")),
                    "interval_h": _venue_interval_h(r),
                    "oi_usd": _f(r.get("open_interest")),
                    "volume_usd": _f(r.get("volume_24h")),
                    "price": _f(r.get("price")),
                    "basis": _f(r.get("basis")),
                    "spread": _f(r.get("spread")),
                    "change_24h": _f(r.get("price_percentage_change_24h")),
                }
                for r in subs
            ),
            key=lambda v: -v["oi_usd"],
        )

        price = next((v["price"] for v in venues if v["price"] > 0), 0.0)
        if not price:
            price = next((_f(r.get("index")) for r in subs if _f(r.get("index")) > 0), 0.0)

        out.append({
            "coin_id": cid,
            "symbol": SOLANA_COINS[cid],
            "contracts": len(subs),
            "price": price,
            "change_24h": change,
            "oi_usd": oi,
            "volume_24h_usd": vol,
            "funding": funding,
            "funding_min": min(frs) if frs else 0.0,
            "funding_max": max(frs) if frs else 0.0,
            "dispersion": dispersion,
            "basis": basis,
            "funding_normalised": "8h",
            "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                        time.gmtime(_cache["ts"] or time.time())),
            "signal": _signal(funding, dispersion, oi, change),
            "venues": venues,
        })

    out.sort(key=lambda a: -a["oi_usd"])
    return out


def init_db():
    with sqlite3.connect(DB) as c:
        c.execute(
            "CREATE TABLE IF NOT EXISTS snapshots ("
            "ts INTEGER, coin_id TEXT, funding REAL, oi_usd REAL, dispersion REAL,"
            "PRIMARY KEY (ts, coin_id))"
        )


def snapshot():
    init_db()
    now = int(time.time())
    data = aggregate()
    with sqlite3.connect(DB) as c:
        for a in data:
            c.execute(
                "INSERT OR REPLACE INTO snapshots (ts, coin_id, funding, oi_usd, dispersion)"
                " VALUES (?,?,?,?,?)",
                (now, a["coin_id"], a["funding"], a["oi_usd"], a["dispersion"]),
            )
    return len(data)


def history(coin_id, limit=288):
    init_db()
    with sqlite3.connect(DB) as c:
        c.row_factory = sqlite3.Row
        rows = c.execute(
            "SELECT ts, funding, oi_usd, dispersion FROM snapshots"
            " WHERE coin_id = ? ORDER BY ts DESC LIMIT ?",
            (coin_id, limit),
        )
        return [dict(r) for r in reversed(rows.fetchall())]
