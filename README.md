# hh-lupa-check

How much of a home health agency's LUPA rate is patient mix, and how much stays with the agency year after year? A small, reproducible check on public CMS data.

## Why this exists

[Claim Health](https://www.claimhealth.com) (YC Spring 2025, New York) builds AI revenue infrastructure for home-based care. Its site describes coverage and eligibility monitoring inside the EMR, referral intake, prior authorizations, and billing operations such as payment posting and denial follow-up. Its [January 2026 seed announcement](https://www.businesswire.com/news/home/20260121240981/en/Claim-Health-Launches-AI-Powered-Revenue-Infrastructure-for-Post-Acute-Care-with-4.4M-Seed-Funding) names home health, hospice, and personal care agencies as customers.

For Medicare home health, one of the biggest swings in revenue per patient is the LUPA (low utilization payment adjustment). Under PDGM, Medicare pays a case-mix-adjusted amount for each 30-day period. If the period has fewer visits than its group's threshold (2 to 6 visits, set by CMS per group), the agency is paid per visit instead. Some LUPAs are clinically right. Others come from missed or late visits, scheduling gaps, or intake that didn't plan the first 30 days.

This repo asks a narrow question. If you strip out what patient mix predicts, is what's left about the agency (stable year to year) or random noise? If it's stable, an agency's own history is a usable signal for any tool that flags LUPA risk before a period closes.

## What I built

- `fetch.py` downloads four CMS Post-Acute Care PUF files (home health main and supplemental, CY2023 and CY2024) and records their size and sha256 in `data/sources.json`.
- `lupa.py` builds one row per agency per year. It takes LUPA counts and periods from the main file and case mix from the supplemental file (admission source and timing, comorbidity level, clinical group, and functional level shares), plus average risk score, age, and dual-eligible share.
- It fits an expected LUPA rate from case mix (weighted least squares, weighted by periods) and takes observed minus expected as the agency's gap.
- `analyze.py` measures how much of the 2023 gap carries into 2024 and compares that with a noise-only null (binomial draws at each agency's expected rate, 200 runs).
- Results in `results/` are aggregates only (national, state, and size band). Per-agency scores go to `private/`, which is gitignored.

## Results

National baseline from the CMS files. In CY2024, 560,786 of 8,115,791 home health periods were LUPAs (6.9%). In CY2023 it was 567,015 of 8,248,545 (6.9%). Medicare paid an average of $1,934 per period in 2024.

The analysis set is agencies with at least 1,000 periods. That is 2,250 agencies in 2024, covering 70.8% of all periods. Smaller agencies are left out because CMS hides LUPA counts from 1 to 10, and 31.5% of all agencies have a hidden count.

1. **Case mix explains about half the spread.** Raw agency LUPA rates run from 2.6% (10th percentile) to 11.3% (90th percentile) in 2024. The case-mix model explains 54.8% of the variation (R squared, weighted by periods). The 2023 model applied to 2024 patients still explains 53.7%, so it isn't overfit to one year.
2. **What case mix doesn't explain stays with the agency.** The observed-minus-expected gap has a 0.81 correlation from 2023 to 2024 across 2,075 agencies in both years. Pure sampling noise gives a correlation of 0.00 on average (99th percentile 0.06).
3. **The worst fifth mostly stays the worst fifth.** Of agencies in the top gap quintile in 2023, 66.5% were still in the top quintile in 2024. Noise alone would keep 22.1%. Only 3.6% fell to the bottom two quintiles.
4. **Size of the persistent group.** 276 agencies sat in the top gap quintile both years. In 2024 they ran a median 3.2 points above their expected rate, which works out to about 25,303 LUPA periods above what their case mix predicts.
5. **Bigger agencies run slightly above expected.** By size band in 2024, agencies with 5,000+ periods were 0.13 points above expected and agencies with 1,000 to 1,999 periods were 0.19 points below (`results/by_size_2024.csv`).
6. **New York.** The 54 New York agencies in the set ran a 10.0% LUPA rate against 9.4% expected, a gap of 0.62 points. State gaps for every state with 5+ agencies are in `results/by_state_2024.csv`.

## How it could plug in

A LUPA flag that only looks at the current patient misses half the story. Adding the agency's own trailing gap (and, inside one agency, a branch or clinician gap computed the same way) would separate "this patient is likely to be low visit" from "this team tends to under-visit patients like this." The same fit could run on an agency's own claims at the period level, where the visit count, the threshold, and the days left in the period are all known.

## How to run

```
python3.12 -m venv .venv && .venv/bin/pip install pandas numpy pytest
.venv/bin/python fetch.py        # about 85 MB from data.cms.gov
.venv/bin/python analyze.py      # writes results/
.venv/bin/python -m pytest -q    # unit tests plus README-vs-results check
```

## Limits

- Agency-level annual totals only. The PUF has no period-level visit counts, so this can't tell a clinically right LUPA from a missed visit.
- The gap is "not explained by this model," not "avoidable." Some persistent gap is surely patient need the model can't see (for example local referral patterns).
- Supplemental case-mix shares drop groupings with under 11 periods, so clinical group and functional shares are shares of reported periods.
- Medicare fee-for-service only. Medicare Advantage, Medicaid, and private pay periods aren't in these files.
- 55 agencies in 2023 and 50 in 2024 passed the 1,000-period cut with a hidden LUPA count. They were filled at 5.5, the midpoint of 1 to 10.
- I have no access to Claim Health's product or data. This is an outside view built only from public CMS files.

## Sources

- CMS, Medicare Post-Acute Care Utilization, Home Health Agency by Geography and Provider, and by Geography, Provider and Service, CY2023 and CY2024 (data.cms.gov). Public domain. URLs and hashes in `data/sources.json`.
- CMS, [CY2024 Home Health PPS final rule](https://www.govinfo.gov/content/pkg/FR-2023-11-13/html/2023-24455.htm) (88 FR 77676), for how LUPA thresholds and per-visit payment work.
