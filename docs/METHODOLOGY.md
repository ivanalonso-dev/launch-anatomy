# Methodology

## 1. Cohorts

- **Source.** Trenchwatch's daily data library: one row per token launched on the covered Solana launchpads, published for closed days only (T+2).
- **Scope.** pump.fun launches.
- **Coordinated** = `risk_label` HIGH or ELEVATED. **Organic** = `risk_label` LOW. `UNKNOWN` is excluded.
- **Sampling.** Every coordinated launch of the day, plus the same number of organic launches drawn at random (fixed seed).
- **Fields used.** Mint, symbol, launch time, label. Nothing else leaves the library.
- **Label timing.** Labels are computed when the library is exported, with the registry as it stands at that moment. They are an input to this
  project, not something it evaluates.

## 2. Market data (CoinGecko API, on-chain)

For each mint:

1. `tokens/{mint}/pools` → the pools CoinGecko knows. The main pool is the one with the most liquidity; for pump.fun it is the bonding-curve pool.
2. `pools/{pool}/ohlcv/second?aggregate=1` → 1-second candles from launch to +120 s.
3. `pools/{pool}/ohlcv/minute?aggregate=1` → 1-minute candles from launch to +60 min.
4. `pools/{pool}/ohlcv/minute?aggregate=5` → 5-minute candles from launch to +24 h.

Requests run in parallel under a global limit of 400 calls per minute, and a progress file lets an interrupted run resume.

## 3. Metrics (per token)

Time 0 is the launch time. The launch price is the first traded price.

| Metric | Definition |
|---|---|
| Time to peak | second of the highest 1-second high within 0–120 s |
| Rise to peak | peak ÷ launch price − 1 |
| Drop after peak | 1 − (lowest low after the peak, within 120 s) ÷ peak |
| Volume 120 s | sum of 1-second candle volume (USD), 0–120 s |
| Front-loading | share of the 120 s volume traded in 0–10 s |
| Trades after 2 min | any 1-minute candle volume between minute 2 and minute 60 |
| Second wave | a minute (2–60) whose volume is ≥ 20 % of the first two minutes' volume and ≥ $50 |
| New high | a 1-minute high (2–60) above the 120 s peak |
| Minutes active | last 5-minute candle with volume, within 24 h |

Group figures are medians, with 25th–75th percentile bands on the charts. The median price path is computed second by second across tokens, with
each token's close carried forward between trades.

## 4. Launch profile (market-only)

- **Traits (six per token):** log 2-minute volume, log rise to peak, drop after the peak, time to peak, share of volume in the first 10 s, log seconds with trades.
- **Model:** logistic regression on standardised traits (L2-regularised, plain NumPy), coordinated = 1. Coefficients are published in `site/data/report.json`
  and the token inspector applies the same model in the browser.
- **Evaluation: leave-one-day-out.** For each day, the model is fitted on the other days and scores the held-out day.
  - Pooled result: accuracy **84.1 %**, precision (coordinated) 80.6 %, recall 91.3 %,
    specificity 76.3 %, AUC 0.90, over 24,511 launches (23 Nov – 3 Dec 2026).
  - Accuracy by held-out day: 76–86 %.
- **What drives it:** 2-minute volume carries most of the signal; timing and shape add a little.
- **What it is not:** it does not replicate Trenchwatch's detection. It shows how much of the difference is visible in public market data after the fact.
- **Earlier version:** a percentile likelihood-ratio profile scored 82.5 % in-sample on one day but fell to 58 % out of sample, because heavy tails flattened
  its densities. It was replaced by the model above.

## 5. Limits

- **Launch pool:** tokens that later migrated (about 2 %) are measured on their own earliest pump.fun pool, not on their biggest pool today.
- **Labels over time:** from 3 Dec 2026 Trenchwatch lists high-frequency trading bots as a separate category. The 3 Dec figures stay in line with
  earlier days (median peak 5 s, model accuracy 83.4 % on that held-out day).
- Candles carry no wallets, so market data cannot say who trades after the launch window: bots or new buyers.
- Some organic launches have no CoinGecko pool or no 1-second candles (no trades). They count in coverage and are left out of the per-second metrics.
- Medians of many tiny tokens. Individual launches vary a lot, as the percentile bands show.
- Not financial advice.
