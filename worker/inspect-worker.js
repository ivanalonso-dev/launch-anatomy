/**
 * Launch Anatomy · token inspector API (Cloudflare Worker)
 *
 * GET /api/inspect?mint=<solana token mint>
 *   -> the token's main pool, its first 120 seconds in 1-second candles and its first hour in 1-minute candles,
 *      plus the same launch metrics the report uses. All market data comes from the CoinGecko API (on-chain endpoints).
 *
 * The CoinGecko key lives ONLY in the Worker secret COINGECKO_API_KEY (Settings → Variables → Secret).
 * It is never sent to the browser and never stored in this repository.
 */
const CG = "https://pro-api.coingecko.com/api/v3/onchain/networks/solana";
const MINT_RE = /^[1-9A-HJ-NP-Za-km-z]{32,44}$/;
const WINDOW_S = 120;

export default {
  async fetch(req, env, ctx) {
    const url = new URL(req.url);
    if (req.method === "OPTIONS") return cors(new Response(null, { status: 204 }));
    if (url.pathname.endsWith("/api/live")) {
      const data = env.LIVE ? await env.LIVE.get("live", "json") : null;
      return cors(json(data || { updated_utc: null, launches: [] }, 200, 30));
    }
    if (!url.pathname.endsWith("/api/inspect")) return json({ error: "not found" }, 404);
    const mint = (url.searchParams.get("mint") || "").trim();
    if (!MINT_RE.test(mint)) return json({ error: "That does not look like a Solana token mint address." }, 400);
    if (!env.COINGECKO_API_KEY) return json({ error: "Inspector is not configured." }, 503);

    // Edge cache: launch windows of past launches never change, so cache them for a day.
    const cache = caches.default, key = new Request(`https://cache.local/inspect/v2/${mint}`);
    const hit = await cache.match(key);
    if (hit) return cors(hit);

    try {
      const res = await inspect(mint, env.COINGECKO_API_KEY);
      const ageH = res.launch_utc ? (Date.now() - Date.parse(res.launch_utc)) / 3.6e6 : 0;
      const out = json(res, 200, ageH > 2 && res.metrics ? 86400 : 60);
      ctx.waitUntil(cache.put(key, out.clone()));
      return cors(out);
    } catch (e) {
      return json({ error: e.status === 404 ? "CoinGecko has no pool for this token yet." : "CoinGecko API error, try again in a minute.", detail: String(e.message || e) }, e.status === 404 ? 404 : 502);
    }
  },

  // Live launch monitor: every 10 minutes (cron in wrangler.toml).
  async scheduled(event, env, ctx) {
    if (env.COINGECKO_API_KEY && env.LIVE) ctx.waitUntil(liveRun(env));
  },
};

async function cg(path, key, params = {}) {
  const u = new URL(CG + path);
  for (const k in params) u.searchParams.set(k, params[k]);
  const r = await fetch(u, { headers: { "x-cg-pro-api-key": key, accept: "application/json" } });
  if (!r.ok) { const e = new Error(`${r.status} ${path}`); e.status = r.status; throw e; }
  return r.json();
}

async function inspect(mint, key) {
  // The token's own pools (it is the base token). A migrated token has many pools, so look at up to 3 pages
  // until its pump.fun bonding-curve pool (the launch) appears.
  const baseId = "solana_" + mint;
  let pools = [];
  for (let page = 1; page <= 3; page++) {
    const pj = await cg(`/tokens/${mint}/pools`, key, { page }).catch(e => { if (page === 1) throw e; return { data: [] }; });
    const got = (pj.data || []).map(p => ({
      pool: p.attributes.address, name: p.attributes.name, dex: p.relationships.dex.data.id,
      base: ((p.relationships.base_token || {}).data || {}).id,
      created_utc: p.attributes.pool_created_at, reserve_usd: +p.attributes.reserve_in_usd || 0,
      volume_24h_usd: +(p.attributes.volume_usd || {}).h24 || 0,
    }));
    pools = pools.concat(got);
    if (!got.length || pools.some(p => p.base === baseId && p.dex === "pump-fun")) break;
  }
  const own = pools.filter(p => p.base === baseId);
  if (!own.length) { const e = new Error("no pools"); e.status = 404; throw e; }
  const byTime = (a, b) => Date.parse(a.created_utc) - Date.parse(b.created_utc);
  const curve = own.filter(p => p.dex === "pump-fun").sort(byTime);
  const launch = curve[0] || own.slice().sort(byTime)[0];
  pools = own;
  const t0 = Math.floor(Date.parse(launch.created_utc) / 1000);

  const [sec, min] = await Promise.all([
    cg(`/pools/${launch.pool}/ohlcv/second`, key, { aggregate: 1, before_timestamp: t0 + WINDOW_S + 1, limit: 200, currency: "usd" })
      .then(o => o.data.attributes.ohlcv_list).catch(() => []),
    cg(`/pools/${launch.pool}/ohlcv/minute`, key, { aggregate: 1, before_timestamp: t0 + 3600, limit: 70, currency: "usd" })
      .then(o => o.data.attributes.ohlcv_list).catch(() => []),
  ]);
  const s = sec.filter(r => r[0] >= t0 - 2 && r[0] <= t0 + WINDOW_S).sort((a, b) => a[0] - b[0]);
  const m = min.filter(r => r[0] >= t0 - 60 && r[0] <= t0 + 3600).sort((a, b) => a[0] - b[0]);

  const out = {
    mint, symbol: (launch.name || "").split(" / ")[0], launch_utc: launch.created_utc, launch_pool: launch.pool,
    launch_dex: launch.dex, migrated: pools.some(p => p.dex !== "pump-fun"),
    pools: pools.map(p => ({ dex: p.dex, pool: p.pool, reserve_usd: Math.round(p.reserve_usd), volume_24h_usd: Math.round(p.volume_24h_usd) })),
    series_1s: s.filter(r => r[5] > 0).map(r => [r[0] - t0, r[2], r[3], r[4], round(r[5], 2)]),
    series_1m: m.map(r => [r[0] - t0, r[2], r[3], r[4], round(r[5], 2)]),
    metrics: null, attribution: "Powered by CoinGecko API",
  };
  out.metrics = launchMetrics(s, m, t0);
  return out;
}

function launchMetrics(s, m, t0) {
  if (!s.length) return null;
  const p0 = s[0][1] || s[0][4];
  let pk = 0; s.forEach((r, i) => { if (r[2] > s[pk][2]) pk = i; });
  const vol = s.reduce((a, r) => a + r[5], 0), v10 = s.filter(r => r[0] < t0 + 10).reduce((a, r) => a + r[5], 0);
  const low = Math.min(...s.slice(pk).map(r => r[3]));
  const later = m.filter(r => r[0] >= t0 + 120);
  const first = m.filter(r => r[0] < t0 + 120).reduce((a, r) => a + r[5], 0);
  return {
    price_launch: p0, seconds_to_peak: Math.max(0, s[pk][0] - t0),
    rise_to_peak_pct: round(100 * (s[pk][2] / p0 - 1), 1),
    drop_after_peak_pct: round(100 * (1 - low / s[pk][2]), 1),
    volume_120s_usd: round(vol, 0),
    volume_share_first_10s_pct: vol ? round(100 * v10 / vol, 1) : null,
    trades_after_2min: later.some(r => r[5] > 0),
    second_wave: later.length ? Math.max(...later.map(r => r[5])) >= Math.max(50, 0.2 * first) : false,
    seconds_with_trades: s.filter(r => r[5] > 0).length,
  };
}

const round = (x, n) => Math.round(x * 10 ** n) / 10 ** n;
function json(obj, status = 200, maxAge = 0) {
  return new Response(JSON.stringify(obj), { status, headers: { "content-type": "application/json; charset=utf-8", "cache-control": `public, max-age=${maxAge}` } });
}
function cors(r) {
  const h = new Headers(r.headers);
  h.set("access-control-allow-origin", "*"); h.set("access-control-allow-methods", "GET, OPTIONS");
  return new Response(r.body, { status: r.status, headers: h });
}

/* ------------------------------------------------------------------------------------------------------------
 * Live launch monitor
 * Every run: read the newest Solana pools from CoinGecko, keep pump.fun launches aged 3–30 minutes (their
 * 120-second window is complete), analyse the most active ones with 1-second candles and score them with the
 * market-only model published by the report (site/data/report.json). Results are kept in KV ("live").
 * Budget per run: up to 5 pages of new pools + 2 calls per analysed launch (~21 calls).
 * ---------------------------------------------------------------------------------------------------------- */
const SITE = "https://launch-anatomy.pages.dev";
const LIVE_PAGES = 5, LIVE_PER_RUN = 8, LIVE_KEEP = 150, MIN_AGE_S = 180, MAX_AGE_S = 1800;

async function liveRun(env) {
  const key = env.COINGECKO_API_KEY;
  const prev = (await env.LIVE.get("live", "json")) || { launches: [], runs: 0, analysed_total: 0 };
  const seen = new Set(prev.launches.map(l => l.mint));
  const model = await fetch(SITE + "/data/report.json", { cf: { cacheTtl: 3600 } }).then(r => r.json()).then(r => r.profile.model).catch(() => null);
  if (!model) return;

  const now = Date.now() / 1000, cand = [];
  for (let page = 1; page <= LIVE_PAGES; page++) {
    const j = await cg("/new_pools", key, { page }).catch(() => null);
    if (!j || !j.data || !j.data.length) break;
    for (const p of j.data) {
      if (p.relationships.dex.data.id !== "pump-fun") continue;
      const base = ((p.relationships.base_token || {}).data || {}).id || "";
      const mint = base.replace(/^solana_/, ""), t0 = Math.floor(Date.parse(p.attributes.pool_created_at) / 1000);
      const age = now - t0;
      if (!mint || seen.has(mint) || age < MIN_AGE_S || age > MAX_AGE_S) continue;
      seen.add(mint);                          // a token can show up twice (two pages, two pools): keep it once
      const v = p.attributes.volume_usd || {}, tx = (p.attributes.transactions || {}).h1 || {};
      cand.push({ mint, pool: p.attributes.address, name: p.attributes.name, t0,
                  vol: +v.h1 || +v.m30 || +v.m15 || 0, traders: (tx.buyers || 0) + (tx.sellers || 0) });
    }
    const oldest = Math.min(...j.data.map(p => Date.parse(p.attributes.pool_created_at) / 1000));
    if (now - oldest > MAX_AGE_S) break;     // pages are newest first: stop once we are past 30 minutes
  }
  cand.sort((a, b) => b.vol - a.vol);
  const fresh = [];
  for (const c of cand.slice(0, LIVE_PER_RUN)) {
    const [sec, min] = await Promise.all([
      cg(`/pools/${c.pool}/ohlcv/second`, key, { aggregate: 1, before_timestamp: c.t0 + WINDOW_S + 1, limit: 200, currency: "usd" })
        .then(o => o.data.attributes.ohlcv_list).catch(() => []),
      cg(`/pools/${c.pool}/ohlcv/minute`, key, { aggregate: 1, before_timestamp: c.t0 + 1800, limit: 35, currency: "usd" })
        .then(o => o.data.attributes.ohlcv_list).catch(() => []),
    ]);
    const s = sec.filter(r => r[0] >= c.t0 - 2 && r[0] <= c.t0 + WINDOW_S).sort((a, b) => a[0] - b[0]);
    const m = min.filter(r => r[0] >= c.t0 - 60).sort((a, b) => a[0] - b[0]);
    const met = launchMetrics(s, m, c.t0);
    if (!met) continue;
    const prob = score(model, met);
    fresh.push({
      mint: c.mint, symbol: (c.name || "").split(" / ")[0], launch_utc: new Date(c.t0 * 1000).toISOString().replace(".000", ""),
      analysed_utc: new Date().toISOString().replace(/\.\d+Z$/, "Z"), volume_1h_usd: Math.round(c.vol), traders_1h: c.traders,
      seconds_to_peak: met.seconds_to_peak, rise_to_peak_pct: met.rise_to_peak_pct, drop_after_peak_pct: met.drop_after_peak_pct,
      volume_120s_usd: met.volume_120s_usd, volume_share_first_10s_pct: met.volume_share_first_10s_pct,
      probability: round(prob, 3), profile: prob >= 0.7 ? "coordinated-like" : prob <= 0.3 ? "organic-like" : "inconclusive",
      path: pathOf(s, met.price_launch, c.t0),
    });
  }
  const keep = new Set();
  const launches = fresh.concat(prev.launches).filter(l => !keep.has(l.mint) && keep.add(l.mint)).slice(0, LIVE_KEEP);
  const day = launches.filter(l => Date.parse(l.launch_utc) / 1000 > now - 86400);
  await env.LIVE.put("live", JSON.stringify({
    updated_utc: new Date().toISOString().replace(/\.\d+Z$/, "Z"), runs: (prev.runs || 0) + 1,
    analysed_total: (prev.analysed_total || 0) + fresh.length, candidates_last_run: cand.length,
    last_24h: { analysed: day.length, coordinated_like: day.filter(l => l.profile === "coordinated-like").length,
                organic_like: day.filter(l => l.profile === "organic-like").length },
    model_accuracy_pct: null, attribution: "Powered by CoinGecko API", launches,
  }));
}

// Same six traits and logistic model as pipeline/03_aggregate.py and site/inspect.html.
function score(M, met) {
  const fv = [Math.log10((met.volume_120s_usd || 0) + 1), Math.log1p(Math.min(Math.max(met.rise_to_peak_pct / 100, 0), 50)),
              met.drop_after_peak_pct / 100, Math.min(Math.max(met.seconds_to_peak, 0), 120) / 120,
              met.volume_share_first_10s_pct == null ? null : met.volume_share_first_10s_pct / 100,
              met.seconds_with_trades == null ? null : Math.log1p(met.seconds_with_trades)];
  let z = M.w[0];
  fv.forEach((v, i) => { if (v != null) z += M.w[i + 1] * (v - M.mu[i]) / M.sd[i]; });
  return 1 / (1 + Math.exp(-z));
}

// Price relative to launch, sampled every 4 s over 0–120 s (31 points) for the sparkline.
function pathOf(s, p0, t0) {
  const by = new Map(s.map(r => [r[0] - t0, r[4]]));
  const out = []; let last = p0;
  for (let t = 0; t <= WINDOW_S; t++) { if (by.has(t)) last = by.get(t); if (t % 4 === 0) out.push(round(last / p0, 4)); }
  return out;
}
