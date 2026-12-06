"""
Re-measure tokens that also trade outside pump.fun, so every launch is measured on its launch pool.

Early runs of 02_coingecko.py took a token's largest pool today. For a token that later migrated, that is
not where it launched. This script re-fetches only those tokens (about 2 % of the sample) with the current
02_coingecko.py rule (the token's own, earliest pump.fun pool) and rewrites the outcomes files in place.
Tokens already re-measured carry "launch_pool_v2" and are skipped, so it is safe to run more than once.

Usage: COINGECKO_API_KEY=... python pipeline/02b_launch_pool.py "data/outcomes_*.json"
"""
import glob
import importlib.util
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

spec = importlib.util.spec_from_file_location("cg", Path(__file__).with_name("02_coingecko.py"))
cg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cg)

KEEP = ("mint", "symbol", "launch_utc", "cohort")


def refetch(t):
    r = cg.outcome({k: t[k] for k in KEEP if k in t})
    r["launch_pool_v2"] = True
    return r


def main():
    if not cg.KEY:
        sys.exit("Set COINGECKO_API_KEY in the environment (never commit it).")
    for f in sorted(glob.glob(sys.argv[1] if len(sys.argv) > 1 else "data/outcomes_*.json")):
        if f.endswith(".partial.jsonl"):
            continue
        p = Path(f)
        d = json.loads(p.read_text())
        idx = [i for i, t in enumerate(d["tokens"]) if t.get("migrated") and not t.get("launch_pool_v2")]
        if not idx:
            print(p.name, "nothing to re-measure", flush=True)
            continue
        with ThreadPoolExecutor(cg.WORKERS) as ex:
            new = list(ex.map(lambda i: refetch(d["tokens"][i]), idx))
        for i, r in zip(idx, new):
            d["tokens"][i] = r
        p.write_text(json.dumps(d))
        print(p.name, "re-measured", len(idx), flush=True)


if __name__ == "__main__":
    main()
