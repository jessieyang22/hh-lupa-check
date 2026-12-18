"""Fail if any headline number in README.md differs from results/summary.json.

Usage: python check_readme.py
"""
import csv
import json
import sys


def pct(x, d=1):
    return f"{100 * x:.{d}f}%"


def comma(x):
    return f"{round(x):,}"


def claims(s, size):
    y3, y4 = s["2023"], s["2024"]
    pg, ns, pt, ny = s["persistence_gap"], s["noise_only"], s["persistent_top"], s["ny_2024"]
    return [
        (f"{comma(y4['national_lupa'])} of {comma(y4['national_periods'])} home health periods were LUPAs ({pct(y4['national_lupa_rate'])})", "2024 national"),
        (f"{comma(y3['national_lupa'])} of {comma(y3['national_periods'])} ({pct(y3['national_lupa_rate'])})", "2023 national"),
        (f"${comma(y4['national_pay_per_period'])} per period", "pay per period"),
        (f"at least {comma(s['min_periods'])} periods", "min periods"),
        (f"That is {comma(y4['agencies_analyzed'])} agencies in 2024, covering {pct(y4['analyzed_share_of_periods'])} of all periods", "analysis set"),
        (f"{pct(y4['agencies_lupa_suppressed_pct'])} of all agencies have a hidden count", "suppressed share"),
        (f"from {pct(y4['raw_rate_p10'])} (10th percentile) to {pct(y4['raw_rate_p90'])} (90th percentile)", "raw spread"),
        (f"explains {pct(y4['casemix_r2'])} of the variation", "r2 2024"),
        (f"still explains {pct(s['r2_2023_model_on_2024'])}", "r2 out of year"),
        (f"has a {pg['corr']:.2f} correlation from 2023 to 2024 across {comma(pg['n_agencies'])} agencies", "gap corr"),
        (f"correlation of {abs(ns['corr_mean']):.2f} on average (99th percentile {ns['corr_p99']:.2f})", "noise corr"),
        (f"{pct(pg['top_quintile_stays_top'])} were still in the top quintile", "top stays"),
        (f"Noise alone would keep {pct(ns['top_stays_mean'])}", "noise top stays"),
        (f"Only {pct(pg['top_quintile_falls_to_bottom_two'])} fell", "top falls"),
        (f"{comma(pt['agencies'])} agencies sat in the top gap quintile both years", "persistent agencies"),
        (f"median {pt['median_gap_2024_pts']:.1f} points above", "persistent median gap"),
        (f"about {comma(pt['excess_lupa_periods_2024'])} LUPA periods above", "excess periods"),
        (f"5,000+ periods were {float(size['5,000+']['gap_pts']):.2f} points above expected", "size 5000+"),
        (f"1,000 to 1,999 periods were {abs(float(size['1,000-1,999']['gap_pts'])):.2f} points below", "size small"),
        (f"The {comma(ny['agencies'])} New York agencies in the set ran a {pct(ny['lupa_rate'])} LUPA rate against {pct(ny['expected_rate'])} expected, a gap of {ny['gap_pts']:.2f} points", "NY"),
        (f"{y3['analyzed_suppressed_filled']} agencies in 2023 and {y4['analyzed_suppressed_filled']} in 2024", "filled"),
    ]


def main(readme="README.md", summary="results/summary.json", size_csv="results/by_size_2024.csv"):
    s = json.load(open(summary))
    size = {r["size_band"]: r for r in csv.DictReader(open(size_csv))}
    text = " ".join(open(readme).read().split())
    bad = [(name, t) for t, name in claims(s, size) if t not in text]
    for name, t in bad:
        print(f"MISMATCH {name}: README lacks '{t}'")
    n = len(claims(s, size))
    print(f"{n - len(bad)}/{n} README claims match results")
    # sign checks that wording depends on
    assert float(size["5,000+"]["gap_pts"]) > 0 and float(size["1,000-1,999"]["gap_pts"]) < 0
    return len(bad) == 0


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
