# Launch Anatomy

**Second-by-second anatomy of coordinated vs organic pump.fun launches, built on the CoinGecko API.**

Entry for **Long Tail: a CoinGecko API Hackathon on Solana** (Superteam Earn, December 2026) · Track: **Analytics, Data & Media**

Live: **https://launch-anatomy.pages.dev** · [Report](https://launch-anatomy.pages.dev) · [Live monitor](https://launch-anatomy.pages.dev/live.html) · [Daily dashboard](https://launch-anatomy.pages.dev/dashboard.html) · [Token inspector](https://launch-anatomy.pages.dev/inspect.html)

Launch Anatomy is an independent companion to [Trenchwatch](https://trenchwatch.dev), built by its creator. Trenchwatch supplies the launch labels; Launch Anatomy checks them against public market data from the CoinGecko API.

---

## The finding

We followed thousands of pump.fun launches through their first 120 seconds using the CoinGecko API's **1-second OHLCV candles**, split into
launches that [Trenchwatch](https://trenchwatch.dev) labelled as **coordinated** and **organic** ones.

| First 120 seconds (median) | Coordinated | Organic |
|---|---|---|
| Time to peak | **5 s** | 7 s |
| Peak within 10 s | **67 %** | 58 % |
| Rise from launch price to peak | **+49 %** | +24 % |
| Drop after the peak | **−46 %** | −38 % |
| Volume in the first 120 s | **$3,745** | $295 |
| Still trading after minute 2 | **79 %** | 43 % |

*Sample: every coordinated pump.fun launch Trenchwatch labelled from 23 Nov to 2 Dec 2026 (11,418) and the same number of organic ones (11,418). The rise and volume gaps hold on every one of the 10 days (see the dashboard).*

- **The launch is over in seconds.** Coordinated launches peak in a median of 5 seconds, climb about twice as high and trade ~13× the volume.
- **A trickle, not a second wave.** They keep trading for longer, but a later volume spike or a new high is about as rare as in organic launches.
- **Public market data is enough to tell them apart.** A logistic model on six traits from the 1-second candles agrees with Trenchwatch's labels for
  **84.2 %** of launches on days it never saw (leave-one-day-out, 21,640 launches, AUC 0.90), with no wallet data at all.
  2-minute volume carries most of the signal. The same model runs live in the token inspector.

## Three tools on one site

| Page | What it does | CoinGecko API |
|---|---|---|
| **Report** | The findings above, with interactive charts, examples and method | 1 s, 1 min and 5 min OHLCV for 22,836 launches |
| **Live monitor** | Every 10 minutes, the most active new pump.fun launches are profiled with the validated model | `new_pools` + 1 s / 1 min OHLCV, from a Cloudflare cron |
| **Token inspector** | Any Solana token: its first 120 seconds, compared with both groups, plus its market profile | pools + 1 s / 1 min OHLCV, live through a Worker |
| **Daily dashboard** | One row per day: does the pattern hold every day? | – |

## What is in this repository

```
pipeline/
  01_cohorts.py      pump.fun launches from a Trenchwatch daily library -> coordinated / organic cohorts (mint, time, label only)
  02_coingecko.py    CoinGecko API: pools + 1 s, 1 min and 5 min OHLCV around each launch (parallel, rate-limited, resumable)
  03_aggregate.py    medians, percentiles, chart series, launch-profile model + leave-one-day-out test -> site/data/*.json
site/
  index.html         the report
  live.html          live launch monitor (refreshes every minute)
  dashboard.html     daily dashboard (one row per closed day)
  inspect.html       token inspector (any pump.fun mint, live)
  assets/            styles and a small dependency-free SVG chart library
  data/              published aggregates
worker/
  inspect-worker.js  Cloudflare Worker: /api/inspect (token inspector) and /api/live (live monitor, cron every 10 min, KV);
                     holds the CoinGecko key as a secret
  wrangler.toml      Worker config (cron + KV binding, no secrets)
docs/
  METHODOLOGY.md     definitions, metrics, limits
  COINGECKO_API.md   every endpoint used and why
```

## How the CoinGecko API is used

| Endpoint | Used for |
|---|---|
| `GET /onchain/networks/solana/tokens/{mint}/pools` | the token's pools, DEX (pump.fun curve or migrated), liquidity |
| `GET /onchain/networks/solana/pools/{pool}/ohlcv/second` | **1-second candles** for the launch window (paid plans) |
| `GET /onchain/networks/solana/pools/{pool}/ohlcv/minute?aggregate=1` | first hour, minute by minute (second-wave test) |
| `GET /onchain/networks/solana/pools/{pool}/ohlcv/minute?aggregate=5` | first 24 hours (survival, activity) |

Coverage: CoinGecko returned on-chain data for **99.8 %** of the coordinated and **92.4 %** of the organic launches in the sample, most of them tokens
worth a few thousand dollars that lived for minutes. That is the long tail. See [docs/COINGECKO_API.md](docs/COINGECKO_API.md).

## Run it

```bash
pip install pandas pyarrow requests numpy
python pipeline/01_cohorts.py <trenchwatch_library_folder>          # -> data/cohorts_<day>.json
export COINGECKO_API_KEY=...                                          # never commit it
python pipeline/02_coingecko.py data/cohorts_<day>.json               # -> data/outcomes_<day>.json
python pipeline/03_aggregate.py "data/outcomes_*.json"                # -> site/data/*.json
```

The site is static (`site/`, Cloudflare Pages). The token inspector and the live monitor call the Worker in `worker/`
(`npx wrangler deploy`, then `npx wrangler secret put COINGECKO_API_KEY`); its URL goes in the `la-api` / `la-live` meta tags.

## What is new (built from 1 December 2026)

Everything in this repository was built for this hackathon: the pipeline, the CoinGecko integration, the analysis and model, the report, the live monitor,
the dashboard, the token inspector and the Worker. **Trenchwatch** (an existing, separate product) only provides the input labels: its public daily library, published with a 24–48 h delay.
No Trenchwatch code is included and none was changed.

## Data and privacy

- Only aggregates and a handful of example tokens are published. No wallet addresses, group IDs or detection logic are used or included.
- Labels describe on-chain launch patterns, not people or projects. Nothing here is financial advice.
- Market data: **Data by CoinGecko API**.

## Author

Ivan Alonso, creator of [Trenchwatch](https://trenchwatch.dev) (EMERGE) · [@ivanalonsodev](https://x.com/ivanalonsodev) · [GitHub](https://github.com/ivanalonso-dev)

License: MIT
