import os
import sys

import numpy as np
import pandas as pd
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import lupa  # noqa: E402
import check_readme  # noqa: E402


def test_wls_recovers_known_coefficients():
    rng = np.random.default_rng(0)
    X = rng.normal(size=(500, 3))
    w = rng.uniform(1, 10, 500)
    y = 0.5 + X @ np.array([1.0, -2.0, 0.25])
    beta = lupa.wls(X, y, w)
    assert np.allclose(beta, [0.5, 1.0, -2.0, 0.25], atol=1e-9)


def test_weighted_r2_perfect_and_mean():
    y = np.array([1.0, 2.0, 3.0])
    w = np.ones(3)
    assert lupa.weighted_r2(y, y, w) == pytest.approx(1.0)
    assert lupa.weighted_r2(y, np.full(3, 2.0), w) == pytest.approx(0.0)


def test_persistence_of_noise_is_near_zero():
    rng = np.random.default_rng(1)
    n = 3000
    a = pd.DataFrame({"ccn": range(n), "gap": rng.normal(size=n), "periods": 1000})
    b = pd.DataFrame({"ccn": range(n), "gap": rng.normal(size=n), "periods": 1000})
    p = lupa.persistence(a, b)
    assert abs(p["corr"]) < 0.06
    assert 0.12 < p["top_quintile_stays_top"] < 0.28


def test_persistence_of_identical_is_one():
    a = pd.DataFrame({"ccn": range(100), "gap": np.linspace(-1, 1, 100), "periods": 500})
    p = lupa.persistence(a, a.copy())
    assert p["corr"] == pytest.approx(1.0)
    assert p["top_quintile_stays_top"] == 1.0


SUPP_HEADER = ("YEAR,YEAR_TYPE,SMRY_CTGRY,SRVC_CTGRY,PRVDR_ID,PRVDR_NAME,PRVDR_CITY,STATE,PRVDR_ZIP,GRPNG,"
               "TOT_EPSD_STAY_CNT,CASEMIX_SRC_TMNG,CASEMIX_SRC_TMNG_EPSD_PCT,CASEMIX_CMRBDTY,CASEMIX_CMRBDTY_EPSD_PCT\n")


def test_casemix_dedupes_and_fills_one_missing_category(tmp_path):
    rows = [
        # provider 1 reports three of four source/timing categories
        "2024,CY,PROVIDER,HH,000001,A,X,NY,10001,1AA21,20,CMNTY_ERLY,10,LOW,60",
        "2024,CY,PROVIDER,HH,000001,A,X,NY,10001,3EB21,30,CMNTY_LTE,50,LOW,60",
        "2024,CY,PROVIDER,HH,000001,A,X,NY,10001,3EC31,50,CMNTY_LTE,50,HIGH,40",
        "2024,CY,PROVIDER,HH,000001,A,X,NY,10001,2BA11,0,INST_ERLY,15,NO,0",
        "2024,CY,NATION,HH,NATIONAL TOTAL,N,N,N,N,1AA21,999,CMNTY_ERLY,11,LOW,55",
    ]
    p = tmp_path / "supp.csv"
    p.write_text(SUPP_HEADER + "\n".join(rows) + "\n")
    cm = lupa.load_casemix(str(p)).set_index("ccn").loc["000001"]
    assert cm["src_CMNTY_ERLY"] == pytest.approx(0.10)
    assert cm["src_CMNTY_LTE"] == pytest.approx(0.50)
    assert cm["src_INST_ERLY"] == pytest.approx(0.15)
    assert cm["src_INST_LTE"] == pytest.approx(0.25)  # filled as 100 - others
    assert cm["clin_E"] == pytest.approx(0.80)
    assert cm["clin_A"] == pytest.approx(0.20)
    assert cm["func_A"] + cm["func_B"] + cm["func_C"] == pytest.approx(1.0)


def test_suppressed_lupa_filled_at_midpoint(tmp_path):
    cols = ["YEAR", "SMRY_CTGRY", "PRVDR_ID", "STATE", "TOT_EPSD_STAY_CNT", "TOT_HH_LUPA_EPSDS_CNT",
            "TOT_MDCR_PYMT_AMT", "TOT_MDCR_STDZD_PYMT_AMT", "BENE_AVG_RISK_SCRE", "BENE_AVG_AGE", "BENE_DUAL_PCT"]
    df = pd.DataFrame([["2024", "PROVIDER", "1", "NY", "1200", "*", "1", "1", "2", "80", ""],
                       ["2024", "PROVIDER", "2", "NY", "1500", "0", "1", "1", "2", "80", "20"]], columns=cols)
    p = tmp_path / "main.csv"
    df.to_csv(p, index=False)
    m = lupa.load_main(str(p))
    assert m.loc[0, "lupa"] == lupa.SUPPRESSED_LUPA_FILL and bool(m.loc[0, "lupa_suppressed"])
    assert m.loc[1, "lupa"] == 0 and not bool(m.loc[1, "lupa_suppressed"])


@pytest.mark.skipif(not os.path.exists(os.path.join(ROOT, "results", "summary.json")), reason="run analyze.py first")
def test_readme_numbers_match_results():
    cwd = os.getcwd()
    os.chdir(ROOT)
    try:
        assert check_readme.main()
    finally:
        os.chdir(cwd)


@pytest.mark.skipif(not os.path.exists(os.path.join(ROOT, "data", "raw", "hh_main_2024.csv")), reason="run fetch.py first")
def test_national_totals_match_cms_file():
    n = lupa.national_row(os.path.join(ROOT, "data", "raw", "hh_main_2024.csv"))
    assert n["lupa"] == 560786 and n["periods"] == 8115791
