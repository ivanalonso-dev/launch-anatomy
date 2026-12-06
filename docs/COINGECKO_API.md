# How Launch Anatomy uses the CoinGecko API

Base URL: `https://pro-api.coingecko.com/api/v3/onchain` (plan: Analyst) · Header: `x-cg-pro-api-key`

## Endpoints

### `GET /networks/solana/tokens/{mint}/pools`
- **Why:** find where a pump.fun token trades, whether it is still on the bonding curve (`dex = pump-fun`) or has migrated, and its liquidity.
- **Result:** CoinGecko had pools for 99.8 % of coordinated and 92.7 % of organic launches in the sample (25,574 launches, 11 days). Most are tokens worth a few thousand
  dollars that were dead within minutes.

### `GET /networks/solana/pools/{pool}/ohlcv/second?aggregate=1`
- **Why:** the core of the project. A coordinated launch peaks in a median of 5 seconds, and even 1-minute candles would hide it inside a single bar.
- **Window:** before `launch + 121 s`, `limit = 200`.
- **Availability:** 1-second candles are available on paid plans, and were still available for launches 12+ days old.

### `GET /networks/solana/pools/{pool}/ohlcv/minute?aggregate=1`
- **Why:** first hour, minute by minute. Used to test whether a second wave of buyers arrives once trading terminals index the token. It does not.

### `GET /networks/solana/pools/{pool}/ohlcv/minute?aggregate=5`
- **Why:** first 24 hours: how long a token keeps trading and its 24 h volume.

### `GET /networks/solana/new_pools?page=1..5`
- **Why:** the live monitor. Every 10 minutes a Cloudflare cron reads the newest Solana pools, keeps pump.fun launches aged 3–30 minutes,
  ranks them by 1-hour volume and profiles the top 8 with the 1-second and 1-minute endpoints above.

## Volume and engineering

- **Load:** 4 calls per token, about 102,000 calls for 25,574 launches over 11 days, plus about 1,000 to re-measure migrated tokens on their launch pool. That is about a fifth of the plan’s monthly allowance.
- **Rate limit:** a global limit of 400 calls per minute shared by 12 workers, with backoff on HTTP 429.
- **Resumable:** every finished token is appended to a progress file, so a stopped run continues where it left off.
- **Launch pool:** for a token that later migrated, the launch is measured on its own earliest pump.fun pool, not on its biggest pool today
  (`02b_launch_pool.py` re-measures earlier runs).
- **Live monitor:** at most 5 + 16 calls every 10 minutes (about 3,000 a day); results kept in Workers KV.
- **Token inspector:** a Cloudflare Worker keeps the key as a secret, makes 3 calls per inspected token and caches finished launch windows at the edge
  for 24 h, because past candles do not change.

## Attribution

Following CoinGecko's [attribution guide](https://brand.coingecko.com/resources/attribution-guide), every screen that shows market data carries
**"Powered by CoinGecko API"**, linked to `https://www.coingecko.com/en/api`, next to the data (navigation bar, under each chart and table, and in the footer).
