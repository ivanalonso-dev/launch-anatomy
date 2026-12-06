# Worker: token inspector + live monitor

`inspect-worker.js` is a Cloudflare Worker with two jobs:

- `GET /api/inspect?mint=...` — a Solana token's launch window (pools, 1-second and 1-minute candles, launch metrics) for `site/inspect.html`.
- **Live monitor** — a cron trigger every 10 minutes reads CoinGecko's newest Solana pools, keeps pump.fun launches aged 3–30 minutes,
  profiles the most active ones with the model published in `site/data/report.json`, and stores the last 150 in KV.
  `GET /api/live` serves them to `site/live.html`.

## Deploy

```bash
npx wrangler kv namespace create LIVE      # once; put the id in wrangler.toml
npx wrangler deploy
npx wrangler secret put COINGECKO_API_KEY  # paste the key when asked
```

The key never appears in this repository or in the browser.
