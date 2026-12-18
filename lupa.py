"""Case-mix-adjusted LUPA rates for Medicare home health agencies.

A LUPA (low utilization payment adjustment) happens when a 30-day home
health period has fewer visits than the threshold for its case-mix group
(2 to 6 visits). The agency is then paid per visit instead of the full
30-day amount. This module builds one row per agency per year from the
CMS Post-Acute Care PUF, fits an expected LUPA rate from patient mix, and
measures how much of each agency's gap from expected carries into the
next year.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

SUPPRESSED_LUPA_FILL = 5.5  # CMS shows "*" for counts 1 to 10, midpoint used
MIN_PERIODS = 1000  # agencies below this are mostly suppressed, see README

SRC_TMNG = ["CMNTY_ERLY", "CMNTY_LTE", "INST_ERLY", "INST_LTE"]
CMRBDTY = ["NO", "LOW", "HIGH"]
# PDGM grouping code is 5 characters, e.g. 3EC21
#   1st = admission source and timing, 2nd = clinical group,
#   3rd = functional level, 4th = comorbidity, 5th = constant
CLIN_GROUPS = list("ABCDEFGHIJKL")
FUNC_LEVELS = list("ABC")


def _num(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s, errors="coerce")


def load_main(path: str) -> pd.DataFrame:
    """Provider rows of the main HH PUF with LUPA counts and payment."""
    m = pd.read_csv(path, dtype=str, encoding="latin-1")
    p = m[m["SMRY_CTGRY"] == "PROVIDER"].copy()
    out = pd.DataFrame({
        "ccn": p["PRVDR_ID"].str.strip(),
        "state": p["STATE"].str.strip(),
        "periods": _num(p["TOT_EPSD_STAY_CNT"]),
        "lupa_raw": p["TOT_HH_LUPA_EPSDS_CNT"].str.strip(),
        "pay": _num(p["TOT_MDCR_PYMT_AMT"]),
        "pay_std": _num(p["TOT_MDCR_STDZD_PYMT_AMT"]),
        "risk": _num(p["BENE_AVG_RISK_SCRE"]),
        "age": _num(p["BENE_AVG_AGE"]),
        "dual_pct": _num(p["BENE_DUAL_PCT"]),
    })
    out["lupa_suppressed"] = out["lupa_raw"] == "*"
    out["lupa"] = _num(out["lupa_raw"]).where(~out["lupa_suppressed"], SUPPRESSED_LUPA_FILL)
    return out.drop(columns="lupa_raw").reset_index(drop=True)


def national_row(path: str) -> dict:
    m = pd.read_csv(path, dtype=str, encoding="latin-1")
    n = m[m["SMRY_CTGRY"] == "NATION"].iloc[0]
    return {
        "periods": int(n["TOT_EPSD_STAY_CNT"]),
        "lupa": int(n["TOT_HH_LUPA_EPSDS_CNT"]),
        "pay": float(n["TOT_MDCR_PYMT_AMT"]),
    }


def load_casemix(path: str) -> pd.DataFrame:
    """One row per provider with case-mix shares from the supplemental PUF.

    Source/timing and comorbidity shares are provider-level percents that
    CMS repeats on every grouping row, so they are deduplicated. A category
    with no reported grouping has no row; if exactly one category is
    missing, it gets 100 minus the others, else 0.
    Clinical group and functional level shares come from reported period
    counts (groupings under 11 periods are dropped by CMS, so these are
    shares of reported periods).
    """
    s = pd.read_csv(path, dtype=str, encoding="latin-1",
                    usecols=["SMRY_CTGRY", "PRVDR_ID", "GRPNG", "TOT_EPSD_STAY_CNT",
                             "CASEMIX_SRC_TMNG", "CASEMIX_SRC_TMNG_EPSD_PCT",
                             "CASEMIX_CMRBDTY", "CASEMIX_CMRBDTY_EPSD_PCT"])
    s = s[s["SMRY_CTGRY"] == "PROVIDER"].copy()
    s["ccn"] = s["PRVDR_ID"].str.strip()
    s["n"] = _num(s["TOT_EPSD_STAY_CNT"])

    def shares(cat_col, pct_col, cats, prefix):
        d = (s[["ccn", cat_col, pct_col]].drop_duplicates()
             .assign(v=lambda x: _num(x[pct_col]))
             .pivot_table(index="ccn", columns=cat_col, values="v", aggfunc="first"))
        d = d.reindex(columns=cats)
        miss = d.isna().sum(axis=1)
        one = miss == 1
        fill = (100 - d.sum(axis=1)).clip(lower=0)
        for c in cats:
            d.loc[one & d[c].isna(), c] = fill[one & d[c].isna()]
        d = d.fillna(0) / 100.0
        d.columns = [f"{prefix}_{c}" for c in cats]
        return d

    st = shares("CASEMIX_SRC_TMNG", "CASEMIX_SRC_TMNG_EPSD_PCT", SRC_TMNG, "src")
    cm = shares("CASEMIX_CMRBDTY", "CASEMIX_CMRBDTY_EPSD_PCT", CMRBDTY, "cmb")

    s["clin"] = s["GRPNG"].str[1]
    s["func"] = s["GRPNG"].str[2]
    tot = s.groupby("ccn")["n"].sum()
    cg = s.pivot_table(index="ccn", columns="clin", values="n", aggfunc="sum").reindex(columns=CLIN_GROUPS).fillna(0)
    cg = cg.div(tot, axis=0)
    cg.columns = [f"clin_{c}" for c in CLIN_GROUPS]
    fl = s.pivot_table(index="ccn", columns="func", values="n", aggfunc="sum").reindex(columns=FUNC_LEVELS).fillna(0)
    fl = fl.div(tot, axis=0)
    fl.columns = [f"func_{c}" for c in FUNC_LEVELS]
    out = st.join(cm, how="outer").join(cg, how="outer").join(fl, how="outer")
    out["supp_reported_periods"] = tot
    return out.reset_index()


def build_year(main_path: str, supp_path: str, min_periods: int = MIN_PERIODS) -> pd.DataFrame:
    main = load_main(main_path)
    cmx = load_casemix(supp_path)
    df = main.merge(cmx, on="ccn", how="left")
    df = df[df["periods"] >= min_periods].copy()
    df = df.dropna(subset=["src_CMNTY_ERLY", "risk"])
    df["lupa_rate"] = df["lupa"] / df["periods"]
    df["pay_std_per_period"] = df["pay_std"] / df["periods"]
    df["dual_missing"] = df["dual_pct"].isna().astype(float)
    df["dual_pct"] = df["dual_pct"].fillna(df["dual_pct"].median())
    return df.reset_index(drop=True)


# Reference categories dropped to avoid collinearity: INST_ERLY, cmb_NO,
# clin_A, func_A.
FEATURES = (["src_CMNTY_ERLY", "src_CMNTY_LTE", "src_INST_LTE", "cmb_LOW", "cmb_HIGH"]
            + [f"clin_{c}" for c in CLIN_GROUPS[1:]]
            + ["func_B", "func_C", "risk", "age", "dual_pct", "dual_missing"])


def wls(X: np.ndarray, y: np.ndarray, w: np.ndarray) -> np.ndarray:
    """Weighted least squares with an intercept. Returns coefficients."""
    X1 = np.column_stack([np.ones(len(X)), X])
    sw = np.sqrt(w)
    beta, *_ = np.linalg.lstsq(X1 * sw[:, None], y * sw, rcond=None)
    return beta


def predict(beta: np.ndarray, X: np.ndarray) -> np.ndarray:
    return beta[0] + X @ beta[1:]


def weighted_r2(y, yhat, w) -> float:
    ybar = np.average(y, weights=w)
    return 1 - np.sum(w * (y - yhat) ** 2) / np.sum(w * (y - ybar) ** 2)


def fit_expected(df: pd.DataFrame, features=FEATURES) -> tuple[pd.DataFrame, np.ndarray, float]:
    """Add expected LUPA rate and observed-minus-expected gap. Weighted by periods."""
    X = df[list(features)].to_numpy(float)
    y = df["lupa_rate"].to_numpy(float)
    w = df["periods"].to_numpy(float)
    beta = wls(X, y, w)
    yhat = np.clip(predict(beta, X), 0, 1)
    out = df.copy()
    out["expected"] = yhat
    out["gap"] = y - yhat
    out["excess_lupa"] = out["gap"] * out["periods"]
    return out, beta, weighted_r2(y, yhat, w)


def weighted_corr(x, y, w) -> float:
    mx, my = np.average(x, weights=w), np.average(y, weights=w)
    cov = np.average((x - mx) * (y - my), weights=w)
    return float(cov / np.sqrt(np.average((x - mx) ** 2, weights=w) * np.average((y - my) ** 2, weights=w)))


def quintile(s: pd.Series) -> pd.Series:
    return pd.qcut(s.rank(method="first"), 5, labels=[1, 2, 3, 4, 5]).astype(int)


def persistence(a: pd.DataFrame, b: pd.DataFrame, col: str = "gap") -> dict:
    """How much of year-A's agency gap carries into year B."""
    j = a[["ccn", col, "periods"]].merge(b[["ccn", col, "periods"]], on="ccn", suffixes=("_a", "_b"))
    w = np.sqrt(j["periods_a"] * j["periods_b"])
    qa, qb = quintile(j[f"{col}_a"]), quintile(j[f"{col}_b"])
    top_stay = float(((qa == 5) & (qb == 5)).sum() / (qa == 5).sum())
    top_to_bottom_half = float(((qa == 5) & (qb <= 2)).sum() / (qa == 5).sum())
    slope = float(np.polyfit(j[f"{col}_a"], j[f"{col}_b"], 1, w=np.sqrt(w))[0])
    return {
        "n_agencies": int(len(j)),
        "corr": float(np.corrcoef(j[f"{col}_a"], j[f"{col}_b"])[0, 1]),
        "corr_weighted": weighted_corr(j[f"{col}_a"].to_numpy(), j[f"{col}_b"].to_numpy(), w.to_numpy()),
        "slope": slope,
        "top_quintile_stays_top": top_stay,
        "top_quintile_falls_to_bottom_two": top_to_bottom_half,
        "joined": j,
    }


def payment_gap_per_lupa(df: pd.DataFrame, features=FEATURES) -> float:
    """Cross-sectional slope of standardized payment per period on LUPA rate,
    holding case mix fixed. Read as dollars lost per extra LUPA period."""
    X = df[["lupa_rate"] + list(features)].to_numpy(float)
    y = df["pay_std_per_period"].to_numpy(float)
    beta = wls(X, y, df["periods"].to_numpy(float))
    return float(-beta[1])
