"""
Fetch what happened after launch for each token in a cohorts file, using the CoinGecko API (on-chain endpoints).

For every token:
  - pools listed by CoinGecko (and on which DEX: still on pump.fun's curve, or migrated)
  - 1-second OHLCV of its main pool for the first 2 minutes (the launch window)
  - 1-minute OHLCV for the first hour (second wave after the launch window?)
  - 5-minute OHLCV for the first 24 h after launch
  - current liquidity (reserve) and 24 h volume

The API key is read from the COINGECKO_API_KEY environment variable and is never written anywhere.

Usage: COINGECKO_API_KEY=... python pipeline/02_coingecko.py data/cohorts_<date>.json
Output: data/outcomes_<date>.json
"""
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import requests

BASE = "https://pro-api.coingecko.com/api/v3/onchain/networks/solana"
KEY = os.environ.get("COINGECKO_API_KEY", "")
if not KEY and Path(".env").exists():      # optional local .env (git-ignored); see .env.example
    for _l in Path(".env").read_text(encoding="utf-8").splitlines():
        if _l.strip().startswith("COINGECKO_API_KEY="):
            KEY = _l.split("=", 1)[1].strip().strip('"')
MAX_PER_MIN = 400   # Analyst plan allows 500 calls/min; stay below
WORKERS = 12
_lock = threading.Lock()
_calls = []


def _wait_turn():
    while True:
        with _lock:
            now = time.time()
            while _calls and _calls[0] < now - 60:
                _calls.pop(0)
            if len(_calls) < MAX_PER_MIN:
                _calls.append(now)
                return
        time.sleep(0.2)


def get(path, **params):
    """GET with rate limiting, backoff on HTTP 429 and patience on network drops (waits up to ~5 min)."""
    net_fail = 0
    intento = 0
    while intento < 6:
        _wait_turn()
        try:
            r = requests.get(f"{BASE}{path}", params=params, headers={"x-cg-pro-api-key": KEY}, timeout=30)
        except (requests.ConnectionError, requests.Timeout) as e:
            net_fail += 1
            if net_fail > 20:
                raise
            if net_fail == 1:
                print(f"  network problem, waiting and retrying: {type(e).__name__}", file=sys.stderr, flush=True)
            time.sleep(15)
            continue
        if r.status_code == 429 or r.status_code >= 500:
            intento += 1
            time.sleep(5 * intento)
            continue
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.json()
    return None


def ts(s):
    return int(datetime.fromisoformat(s.replace("Z", "+00:00")).replace(tzinfo=timezone.utc).timestamp())


def ohlcv(pool, timeframe, aggregate, before, limit):
    try:
        o = get(f"/pools/{pool}/ohlcv/{timeframe}", aggregate=aggregate, before_timestamp=before,
                limit=limit, currency="usd")
    except requests.HTTPError as e:
        print(f"  {timeframe} candles not available for {pool}: {e.response.status_code}", file=sys.stderr)
        return []
    return sorted(o["data"]["attributes"]["ohlcv_list"]) if o else []


def outcome(tok):
    j = get(f"/tokens/{tok['mint']}/pools")
    pools = [] if not j else [{
        "pool": p["attributes"]["address"],
        "dex": p["relationships"]["dex"]["data"]["id"],
        "created_utc": p["attributes"]["pool_created_at"],
        "reserve_usd": float(p["attributes"]["reserve_in_usd"] or 0),
        "volume_24h_usd": float(p["attributes"]["volume_usd"]["h24"] or 0),
        "base": (((p.get("relationships") or {}).get("base_token") or {}).get("data") or {}).get("id", ""),
    } for p in j.get("data", [])]
    res = {**tok, "listed": bool(pools), "migrated": any(p["dex"] != "pump-fun" for p in pools),
           "reserve_now_usd": max([p["reserve_usd"] for p in pools], default=0.0)}
    if pools:
        # The launch pool: one where this token is the base token (the list also holds pools of other
        # tokens quoted against it), preferring the earliest pump.fun pool; a migrated token's biggest
        # pool today is usually not where it launched.
        own = [p for p in pools if p["base"] == "solana_" + tok["mint"]] or pools
        pump = [p for p in own if p["dex"] == "pump-fun"]
        main = min(pump or own, key=lambda p: p["created_utc"] or "9999")
        t0 = ts(tok["launch_utc"])
        pool = main["pool"]

        # 1) First 2 minutes, 1-second candles (paid plans only): the launch window itself
        sec = ohlcv(pool, "second", 1, t0 + 120, 200)
        sec = [r for r in sec if t0 - 2 <= r[0] <= t0 + 120]
        # 2) First hour, 1-minute candles: is there a second wave after the launch window?
        m1 = ohlcv(pool, "minute", 1, t0 + 3600, 70)
        m1 = [r for r in m1 if t0 - 60 <= r[0] <= t0 + 3600]
        # 3) First 24 hours, 5-minute candles
        m5 = ohlcv(pool, "minute", 5, t0 + 24 * 3600, 300)
        m5 = [r for r in m5 if t0 - 300 <= r[0] <= t0 + 24 * 3600]

        if sec:
            pk = max(range(len(sec)), key=lambda i: sec[i][2])
            res.update({
                "s_price_launch": sec[0][1] or sec[0][4],
                "s_peak_120s": sec[pk][2],
                "s_seconds_to_peak": sec[pk][0] - t0,
                "s_low_after_peak_120s": min(r[3] for r in sec[pk:]),
                "s_price_120s": sec[-1][4],
                "s_volume_10s_usd": round(sum(r[5] for r in sec if r[0] < t0 + 10), 2),
                "s_volume_120s_usd": round(sum(r[5] for r in sec), 2),
                "s_seconds_with_trades": sum(1 for r in sec if r[5] > 0),
            })
        # compact series kept for the analysis: [offset_s, high, low, close, volume_usd]
        if sec:
            res["series_1s"] = [[r[0] - t0, r[2], r[3], r[4], round(r[5], 2)] for r in sec if r[5] > 0]
        if m1:
            res["series_1m"] = [[r[0] - t0, r[2], r[3], r[4], round(r[5], 2)] for r in m1]
        if m5:
            last_trade = max((r[0] for r in m5 if r[5] > 0), default=m5[0][0])
            res.update({
                "price_1h": next((r[4] for r in reversed(m5) if r[0] <= t0 + 3600), m5[0][4]),
                "price_24h": m5[-1][4],
                "peak_24h": max(r[2] for r in m5),
                "volume_first_1h_usd": round(sum(r[5] for r in m5 if r[0] < t0 + 3600), 2),
                "volume_first_24h_usd": round(sum(r[5] for r in m5), 2),
                "minutes_active": round((last_trade - t0) / 60),
                "candles_5m_with_trades": sum(1 for r in m5 if r[5] > 0),
            })
    return res


def main():
    if not KEY:
        sys.exit("Set COINGECKO_API_KEY in the environment (never commit it).")
    src = Path(sys.argv[1])
    data = json.loads(src.read_text())
    dst = src.with_name(src.name.replace("cohorts_", "outcomes_"))
    part = dst.with_suffix(".partial.jsonl")          # progress file: a stopped run resumes where it left off
    done = {}
    if part.exists():
        for line in part.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
                done[r["mint"]] = r
            except Exception:
                pass
    todo = [t for t in data["tokens"] if t["mint"] not in done]
    print(f"{len(done)} already done, {len(todo)} to fetch", flush=True)
    t_ini = time.time()
    with part.open("a", encoding="utf-8") as fh, ThreadPoolExecutor(WORKERS) as ex:
        futs = {ex.submit(outcome, t): t for t in todo}
        for i, f in enumerate(as_completed(futs), 1):
            try:
                r = f.result()
            except Exception as e:
                print("  error", futs[f]["mint"], e, file=sys.stderr)
                continue
            done[r["mint"]] = r
            fh.write(json.dumps(r) + "\n")
            fh.flush()
            if i % 100 == 0:
                print(f"  {i}/{len(todo)}  {round((time.time() - t_ini) / 60, 1)} min", flush=True)
    out = [done[t["mint"]] for t in data["tokens"] if t["mint"] in done]
    dst.write_text(json.dumps({"date_utc": data["date_utc"], "source": "Data by CoinGecko API", "tokens": out}))
    print(dst, len(out))


if __name__ == "__main__":
    main()
