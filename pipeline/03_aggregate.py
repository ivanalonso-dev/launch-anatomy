"""
Turn per-token outcomes (CoinGecko data) into the public, aggregated dataset used by the report and the dashboard.

Input : data/outcomes_<date>.json (one or more days; private, never published)
Output: site/data/report.json      aggregated figures and chart series for all days together
        site/data/daily.json       one row of headline metrics per day (dashboard)
        site/data/examples.json    a handful of example launches near each cohort's median (public token data only)

Only aggregates leave this script. No wallet addresses, group IDs or detection details exist in the inputs.

Usage: python pipeline/03_aggregate.py data/outcomes_*.json
"""
import glob
import json
import math
import statistics as st
import sys

import numpy as np
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

COHORTS = ("coordinated", "organic")
WINDOW_S = 120          # launch window measured with 1-second candles
HOUR_MIN = 60           # first hour measured with 1-minute candles


def q(xs, p):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    k = (len(xs) - 1) * p
    f = int(k)
    c = min(f + 1, len(xs) - 1)
    return xs[f] + (xs[c] - xs[f]) * (k - f)


def pct(n, d):
    return round(100 * n / d, 1) if d else None


def r(x, n=3):
    return None if x is None else round(x, n)


def price_path(tok):
    """Close price relative to launch price for every second 0..120 (forward-filled between trades)."""
    s = tok.get("series_1s") or []
    p0 = tok.get("s_price_launch")
    if not s or not p0:
        return None
    by = {row[0]: row for row in s}
    out, last = [], p0
    for t in range(0, WINDOW_S + 1):
        if t in by:
            last = by[t][3]
        out.append(last / p0)
    return out


def volume_curve(tok):
    """Cumulative share of the 120 s volume reached at each second."""
    s = tok.get("series_1s") or []
    tot = sum(row[4] for row in s if 0 <= row[0] <= WINDOW_S)
    if not tot:
        return None
    acc, by, out = 0.0, defaultdict(float), []
    for row in s:
        if 0 <= row[0] <= WINDOW_S:
            by[row[0]] += row[4]
    for t in range(0, WINDOW_S + 1):
        acc += by.get(t, 0.0)
        out.append(acc / tot)
    return out


def minute_profile(tok):
    """Volume per minute 0..60 (minute 0 includes the launch-minute candle)."""
    s = tok.get("series_1m") or []
    v = [0.0] * (HOUR_MIN + 1)
    for row in s:
        m = max(0, int(row[0] // 60))
        if m <= HOUR_MIN:
            v[m] += row[4]
    return v if sum(v) else None


def metrics(toks):
    n = len(toks)
    listed = [t for t in toks if t.get("listed")]
    sec = [t for t in toks if t.get("s_price_launch") and t.get("s_peak_120s")]
    tpk = [max(0, t["s_seconds_to_peak"]) for t in sec]
    rise = [t["s_peak_120s"] / t["s_price_launch"] - 1 for t in sec]
    drop = [1 - t["s_low_after_peak_120s"] / t["s_peak_120s"] for t in sec]
    v10 = [t["s_volume_10s_usd"] / t["s_volume_120s_usd"] for t in sec if t.get("s_volume_120s_usd")]
    act = [t["minutes_active"] for t in toks if "minutes_active" in t]
    after2 = [t for t in toks if t.get("series_1m")]
    trickle = sum(1 for t in after2 if sum(r_[4] for r_ in t["series_1m"] if r_[0] >= 120) > 0)
    wave = newhigh = 0
    for t in after2:
        first = sum(r_[4] for r_ in t["series_1m"] if r_[0] < 120)
        later = [r_ for r_ in t["series_1m"] if r_[0] >= 120]
        if later and max(r_[4] for r_ in later) >= max(50, 0.2 * first):
            wave += 1          # a later minute with >= 20% of the launch-window volume (and >= $50)
        if later and t.get("s_peak_120s") and max(r_[1] for r_ in later) > t["s_peak_120s"]:
            newhigh += 1       # a new high above the 2-minute launch peak within the first hour
    return {
        "tokens": n,
        "covered_by_coingecko_pct": pct(len(listed), n),
        "with_1s_candles": len(sec),
        "seconds_to_peak": {"p25": r(q(tpk, .25), 1), "median": r(q(tpk, .5), 1), "p75": r(q(tpk, .75), 1)},
        "peak_within_5s_pct": pct(sum(x <= 5 for x in tpk), len(tpk)),
        "peak_within_10s_pct": pct(sum(x <= 10 for x in tpk), len(tpk)),
        "rise_to_peak_median_pct": r(100 * q(rise, .5), 1),
        "drop_after_peak_median_pct": r(100 * q(drop, .5), 1),
        "drop_over_50pct_pct": pct(sum(x > .5 for x in drop), len(drop)),
        "volume_share_first_10s_median_pct": r(100 * q(v10, .5), 1),
        "volume_120s_median_usd": r(q([t["s_volume_120s_usd"] for t in sec], .5), 0),
        "volume_24h_median_usd": r(q([t["volume_first_24h_usd"] for t in toks if "volume_first_24h_usd" in t], .5), 0),
        "trades_after_2min_pct": pct(trickle, len(after2)),
        "second_wave_pct": pct(wave, len(after2)),
        "new_high_after_2min_pct": pct(newhigh, len(after2)),
        "active_over_1h_pct": pct(sum(x > 60 for x in act), len(act)),
        "minutes_active_median": r(q(act, .5), 0),
        "migrated_pct": pct(sum(1 for t in toks if t.get("migrated")), n),
    }


def quantiles(toks):
    sec = [t for t in toks if t.get("s_price_launch") and t.get("s_peak_120s")]
    vals = {
        "seconds_to_peak": [max(0, t["s_seconds_to_peak"]) for t in sec],
        "rise_to_peak_pct": [100 * (t["s_peak_120s"] / t["s_price_launch"] - 1) for t in sec],
        "drop_after_peak_pct": [100 * (1 - t["s_low_after_peak_120s"] / t["s_peak_120s"]) for t in sec],
        "volume_120s_usd": [t["s_volume_120s_usd"] for t in sec],
        "volume_share_first_10s_pct": [100 * t["s_volume_10s_usd"] / t["s_volume_120s_usd"] for t in sec if t.get("s_volume_120s_usd")],
    }
    return {k: [r(q(v, i / 20), 3) for i in range(21)] for k, v in vals.items()}


FEATURES = ["log10_volume_120s", "log_rise", "drop_after_peak", "time_to_peak", "front_loading_10s", "log_seconds_with_trades"]


def features(t):
    """Six market-only traits of a launch's first 120 s (same maths in site/inspect.html)."""
    if not (t.get("s_price_launch") and t.get("s_peak_120s") and t.get("s_volume_120s_usd")):
        return None
    rise = t["s_peak_120s"] / t["s_price_launch"] - 1
    drop = 1 - t["s_low_after_peak_120s"] / t["s_peak_120s"]
    return [math.log10(t["s_volume_120s_usd"] + 1),
            math.log1p(min(max(rise, 0), 50)),
            drop,
            min(max(t["s_seconds_to_peak"], 0), 120) / 120,
            t["s_volume_10s_usd"] / t["s_volume_120s_usd"],
            math.log1p(t.get("s_seconds_with_trades", 0))]


def _xy(toks):
    X, y = [], []
    for t in toks:
        f = features(t)
        if f:
            X.append(f)
            y.append(1.0 if t["cohort"] == "coordinated" else 0.0)
    return np.array(X), np.array(y)


def fit_logistic(X, y, l2=1e-3, iters=3000, lr=0.5):
    mu, sd = X.mean(0), X.std(0) + 1e-9
    Z = np.c_[np.ones(len(X)), (X - mu) / sd]
    w = np.zeros(Z.shape[1])
    for _ in range(iters):
        p = 1 / (1 + np.exp(-Z @ w))
        w -= lr * (Z.T @ (p - y) / len(y) + l2 * np.r_[0, w[1:]])
    return mu, sd, w


def predict(model, X):
    mu, sd, w = model
    return 1 / (1 + np.exp(-(np.c_[np.ones(len(X)), (X - mu) / sd] @ w)))


def _auc(p, y):
    order = np.argsort(p)
    rank = np.empty(len(p))
    rank[order] = np.arange(1, len(p) + 1)
    n1, n0 = (y == 1).sum(), (y == 0).sum()
    return float((rank[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)) if n1 and n0 else None


def profile_eval(by_day):
    """Market-only launch profile: logistic regression on six traits from the 1-second candles.
    Evaluated leave-one-day-out (fit on the other days, score the held-out day); one day only -> in-sample."""
    days = list(by_day)
    P, Y, per_day = [], [], {}
    for d in days:
        train = [t for dd in days if (dd != d or len(days) == 1) for t in by_day[dd]]
        Xtr, ytr = _xy(train)
        Xte, yte = _xy(by_day[d])
        if not len(Xte):
            continue
        p = predict(fit_logistic(Xtr, ytr), Xte)
        per_day[d] = pct(int(((p > 0.5) == (yte == 1)).sum()), len(yte))
        P.append(p)
        Y.append(yte)
    p, y = np.concatenate(P), np.concatenate(Y)
    pr = p > 0.5
    tp, fp = int((pr & (y == 1)).sum()), int((pr & (y == 0)).sum())
    tn, fn = int((~pr & (y == 0)).sum()), int((~pr & (y == 1)).sum())
    X, Yall = _xy([t for d in days for t in by_day[d]])
    mu, sd, w = fit_logistic(X, Yall)
    return {"method": "leave-one-day-out" if len(days) > 1 else "in-sample (single day)", "tokens": len(y),
            "accuracy_pct": pct(tp + tn, len(y)), "precision_coordinated_pct": pct(tp, tp + fp),
            "recall_coordinated_pct": pct(tp, tp + fn), "specificity_organic_pct": pct(tn, tn + fp),
            "auc": r(_auc(p, y), 3), "confusion": {"tp": tp, "fp": fp, "tn": tn, "fn": fn},
            "accuracy_by_day_pct": per_day,
            "model": {"features": FEATURES, "mu": [r(x, 6) for x in mu], "sd": [r(x, 6) for x in sd],
                      "w": [r(x, 6) for x in w]}}


def median_series(rows):
    rows = [x for x in rows if x]
    if not rows:
        return []
    return [r(q([x[i] for x in rows], .5), 4) for i in range(len(rows[0]))]


def band(rows, p):
    rows = [x for x in rows if x]
    return [r(q([x[i] for x in rows], p), 4) for i in range(len(rows[0]))] if rows else []


def main():
    args = sys.argv[1:]
    out = Path("site/data")
    if "--out" in args:                      # e.g. --out data/sample/site_data, to try it without touching the site
        i = args.index("--out"); out = Path(args[i + 1]); del args[i:i + 2]
    files = sorted({f for a in args for f in glob.glob(a)})
    if not files:
        sys.exit("usage: python pipeline/03_aggregate.py data/outcomes_*.json [--out site/data]")
    days, all_toks, by_day = [], [], {}
    for f in files:
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        toks = d["tokens"]
        all_toks += toks
        by_day[d["date_utc"]] = toks
        row = {"date_utc": d["date_utc"]}
        for c in COHORTS:
            row[c] = metrics([t for t in toks if t["cohort"] == c])
        days.append(row)

    report = {"generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
              "days": [d["date_utc"] for d in days], "source": "Powered by CoinGecko API · labels by Trenchwatch",
              "cohorts": {}}
    for c in COHORTS:
        toks = [t for t in all_toks if t["cohort"] == c]
        paths = [price_path(t) for t in toks]
        vols = [volume_curve(t) for t in toks]
        mins = [minute_profile(t) for t in toks]
        mins = [m for m in mins if m]
        tot = [sum(col) for col in zip(*mins)] if mins else []
        hist = defaultdict(int)
        for t in toks:
            if t.get("s_seconds_to_peak") is not None and t.get("s_price_launch") and t.get("s_peak_120s"):
                hist[max(0, min(int(t["s_seconds_to_peak"]), WINDOW_S))] += 1
        report["cohorts"][c] = {
            "metrics": metrics(toks),
            "price_path_median": median_series(paths),
            "price_path_p25": band(paths, .25),
            "price_path_p75": band(paths, .75),
            "volume_cumshare_median": median_series(vols),
            "minute_volume_share": [r(x / sum(tot), 4) for x in tot] if tot else [],
            "seconds_to_peak_hist": [hist.get(i, 0) for i in range(WINDOW_S + 1)],
            # quantiles every 5% for the token inspector ("faster than X% of organic launches")
            "quantiles": quantiles(toks),
        }

    report["profile"] = profile_eval(by_day)
    report["profile_accuracy_pct"] = report["profile"]["accuracy_pct"]

    # examples: launches spread across each group's distribution of rise-to-peak (20th..80th percentile),
    # so the table shows typical variety rather than one point. Public token data only.
    ex = {}
    for c in COHORTS:
        cand = [t for t in all_toks if t["cohort"] == c and t.get("s_price_launch") and t.get("series_1s")
                and t.get("s_peak_120s") and t.get("s_volume_120s_usd")]
        cand.sort(key=lambda t: t["s_peak_120s"] / t["s_price_launch"])
        pick = [cand[int(f * (len(cand) - 1))] for f in (0.2, 0.4, 0.6, 0.8)] if cand else []
        ex[c] = [{"mint": t["mint"], "symbol": t.get("symbol", ""), "launch_utc": t["launch_utc"],
                  "seconds_to_peak": max(0, t["s_seconds_to_peak"]),
                  "rise_to_peak_pct": r(100 * (t["s_peak_120s"] / t["s_price_launch"] - 1), 1),
                  "drop_after_peak_pct": r(100 * (1 - t["s_low_after_peak_120s"] / t["s_peak_120s"]), 1),
                  "volume_120s_usd": r(t["s_volume_120s_usd"], 0),
                  "price_path": [r(x, 4) for x in price_path(t)]} for t in pick]

    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(report), encoding="utf-8")
    (out / "daily.json").write_text(json.dumps({"generated_utc": report["generated_utc"], "days": days}), encoding="utf-8")
    (out / "examples.json").write_text(json.dumps(ex), encoding="utf-8")
    for c in COHORTS:
        print(c, json.dumps(report["cohorts"][c]["metrics"]))
    print("profile", json.dumps(report["profile"]))


if __name__ == "__main__":
    main()
