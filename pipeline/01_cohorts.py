"""
Build the launch cohorts used by the dashboard from a Trenchwatch daily library export.

Input : a Trenchwatch library folder (launches.parquet) or a launches CSV, already published with a 24-48 h delay.
Output: data/cohorts_<date>.json with only public, non-sensitive fields:
        token mint, launch time, launchpad and cohort ("coordinated" / "organic").
No wallet addresses, group IDs, evidence details or detection logic are exported.

Usage: python pipeline/01_cohorts.py <library_folder | launches.csv> [--balanced | --sample N]
"""
import argparse
import json
from pathlib import Path

import pandas as pd

COORDINATED = {"HIGH", "ELEVATED"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("library")
    ap.add_argument("--sample", type=int, default=0, help="random tokens per cohort (0 = all)")
    ap.add_argument("--balanced", action="store_true", help="all coordinated launches + the same number of organic ones")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()

    lib = Path(a.library)
    cols = ["launch_time_utc", "launchpad", "token_mint", "token_symbol", "risk_label"]
    if lib.is_file():
        df = pd.read_csv(lib, usecols=cols, dtype=str, keep_default_na=False)
    elif (lib / "launches.parquet").exists():
        df = pd.read_parquet(lib / "launches.parquet", columns=cols)
    else:
        df = pd.read_csv(lib / "launches.csv", usecols=cols, dtype=str, keep_default_na=False)
    df = df[df.launchpad == "pump.fun"].copy()
    df["cohort"] = df.risk_label.isin(COORDINATED).map({True: "coordinated", False: "organic"})
    df = df[df.risk_label != "UNKNOWN"]

    if a.balanced:
        a.sample = int((df.cohort == "coordinated").sum())
    if a.sample:
        df = pd.concat([g.sample(min(a.sample, len(g)), random_state=a.seed) for _, g in df.groupby("cohort")])

    day = str(pd.to_datetime(df.launch_time_utc).dt.date.min())
    out = Path("data") / f"cohorts_{day}.json"
    out.parent.mkdir(exist_ok=True)
    rows = [{"mint": r.token_mint, "symbol": r.token_symbol, "launch_utc": str(r.launch_time_utc),
             "cohort": r.cohort} for r in df.itertuples()]
    out.write_text(json.dumps({"date_utc": day, "launchpad": "pump.fun", "tokens": rows}, indent=1))
    print(out, df.cohort.value_counts().to_dict())


if __name__ == "__main__":
    main()
