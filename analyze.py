"""Run the LUPA analysis on the CMS files in data/raw and write results/.

Usage: python analyze.py
Committed outputs are aggregates only (national, state, size band).
Per-agency scores go to private/ which is gitignored.
"""
from __future__ import annotations

import json
import os

import numpy as np
import pandas as pd

import lupa

RAW = "data/raw"
RES = "results"
PRIV = "private"
SEED = 7
N_SIMS = 200


def noise_only_persistence(a: pd.DataFrame, b: pd.DataFrame, rng) -> dict:
    """Null model. Each agency's true LUPA rate is its case-mix expected rate
    in both years, and observed counts are binomial draws. How correlated
    would the two years' gaps be from sampling noise alone?"""
    j = a[["ccn", "expected", "periods"]].merge(b[["ccn", "expected", "periods"]], on="ccn", suffixes=("_a", "_b"))
    corrs, stays = [], []
    for _ in range(N_SIMS):
        ga = rng.binomial(j["periods_a"], j["expected_a"]) / j["periods_a"] - j["expected_a"]
        gb = rng.binomial(j["periods_b"], j["expected_b"]) / j["periods_b"] - j["expected_b"]
        corrs.append(np.corrcoef(ga, gb)[0, 1])
        qa, qb = lupa.quintile(pd.Series(ga)), lupa.quintile(pd.Series(gb))
        stays.append(((qa == 5) & (qb == 5)).sum() / (qa == 5).sum())
    return {"corr_mean": float(np.mean(corrs)), "corr_p99": float(np.percentile(corrs, 99)),
            "top_stays_mean": float(np.mean(stays))}


def main() -> dict:
    os.makedirs(RES, exist_ok=True)
    os.makedirs(PRIV, exist_ok=True)
    rng = np.random.default_rng(SEED)
    out: dict = {"min_periods": lupa.MIN_PERIODS}
    fits, betas = {}, {}
    for y in (2023, 2024):
        nat = lupa.national_row(f"{RAW}/hh_main_{y}.csv")
        allp = lupa.load_main(f"{RAW}/hh_main_{y}.csv")
        df = lupa.build_year(f"{RAW}/hh_main_{y}.csv", f"{RAW}/hh_supp_{y}.csv")
        f, beta, r2 = lupa.fit_expected(df)
        fits[y], betas[y] = f, beta
        out[str(y)] = {
            "national_periods": nat["periods"],
            "national_lupa": nat["lupa"],
            "national_lupa_rate": nat["lupa"] / nat["periods"],
            "national_pay_per_period": nat["pay"] / nat["periods"],
            "agencies_all": int(len(allp)),
            "agencies_lupa_suppressed": int(allp["lupa_suppressed"].sum()),
            "agencies_lupa_suppressed_pct": float(allp["lupa_suppressed"].mean()),
            "agencies_analyzed": int(len(f)),
            "analyzed_periods": int(f["periods"].sum()),
            "analyzed_share_of_periods": float(f["periods"].sum() / nat["periods"]),
            "analyzed_suppressed_filled": int(f["lupa_suppressed"].sum()),
            "analyzed_lupa_rate": float(f["lupa"].sum() / f["periods"].sum()),
            "raw_rate_p10": float(np.percentile(f["lupa_rate"], 10)),
            "raw_rate_p50": float(np.percentile(f["lupa_rate"], 50)),
            "raw_rate_p90": float(np.percentile(f["lupa_rate"], 90)),
            "casemix_r2": float(r2),
            "gap_p10": float(np.percentile(f["gap"], 10)),
            "gap_p90": float(np.percentile(f["gap"], 90)),
        }

    # Out-of-year check: 2023 model applied to 2024 patients
    f24 = fits[2024]
    yhat = np.clip(lupa.predict(betas[2023], f24[lupa.FEATURES].to_numpy(float)), 0, 1)
    out["r2_2023_model_on_2024"] = lupa.weighted_r2(f24["lupa_rate"].to_numpy(), yhat, f24["periods"].to_numpy())

    raw = lupa.persistence(fits[2023], fits[2024], "lupa_rate")
    gap = lupa.persistence(fits[2023], fits[2024], "gap")
    j = gap.pop("joined")
    raw.pop("joined")
    out["persistence_raw"] = raw
    out["persistence_gap"] = gap
    out["noise_only"] = noise_only_persistence(fits[2023], fits[2024], rng)

    # Agencies in the top gap quintile both years
    qa, qb = lupa.quintile(j["gap_a"]), lupa.quintile(j["gap_b"])
    both = j[(qa == 5) & (qb == 5)].merge(f24[["ccn", "excess_lupa", "periods", "state"]], on="ccn")
    out["persistent_top"] = {
        "agencies": int(len(both)),
        "periods_2024": int(both["periods"].sum()),
        "excess_lupa_periods_2024": float(both["excess_lupa"].sum()),
        "median_gap_2024_pts": float(np.median(j.loc[(qa == 5) & (qb == 5), "gap_b"]) * 100),
    }

    # Aggregates for the repo
    f24 = f24.assign(size_band=pd.cut(f24["periods"], [999, 2000, 5000, 1e9],
                                      labels=["1,000-1,999", "2,000-4,999", "5,000+"]))
    agg = lambda g: pd.Series({
        "agencies": len(g),
        "periods": int(g["periods"].sum()),
        "lupa_rate": g["lupa"].sum() / g["periods"].sum(),
        "expected_rate": np.average(g["expected"], weights=g["periods"]),
        "gap_pts": 100 * (g["lupa"].sum() / g["periods"].sum() - np.average(g["expected"], weights=g["periods"])),
    })
    by_state = f24.groupby("state").apply(agg, include_groups=False).sort_values("gap_pts")
    by_state = by_state[by_state["agencies"] >= 5]
    by_state.round(4).to_csv(f"{RES}/by_state_2024.csv")
    by_size = f24.groupby("size_band", observed=True).apply(agg, include_groups=False)
    by_size.round(4).to_csv(f"{RES}/by_size_2024.csv")
    if "NY" in by_state.index:
        ny = by_state.loc["NY"]
        out["ny_2024"] = {k: float(v) for k, v in ny.items()}

    coefs = pd.DataFrame({"feature": ["intercept"] + lupa.FEATURES,
                          "coef_2023": betas[2023], "coef_2024": betas[2024]})
    coefs.round(5).to_csv(f"{RES}/model_coefficients.csv", index=False)

    # Per-agency file stays local (gitignored)
    j.to_csv(f"{PRIV}/agency_gaps_2023_2024.csv", index=False)

    with open(f"{RES}/summary.json", "w") as fh:
        json.dump(out, fh, indent=2, default=float)
    return out


if __name__ == "__main__":
    o = main()
    print(json.dumps(o, indent=2, default=float))
