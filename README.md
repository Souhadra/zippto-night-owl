# Zippto Night Owl — are late-night orders making or losing money?

**Submission for BuildZippto Night Owl · Data Analyst (Gen AI)**

- **Report PDF:** [`report/report.pdf`](report/report.pdf) (15 pages; Markdown source: [`report/report.md`](report/report.md))
- **CFO memo (1 page):** [`report/cfo_memo.pdf`](report/cfo_memo.pdf)
- **Repo:** <https://github.com/Souhadra/zippto-night-owl> (public)
- **Live dashboard:** <https://souhadra.github.io/zippto-night-owl/> — opens in ~2 seconds, **no login** (fast static mirror of the Streamlit app, built from the same cleaned parquet)
- **Answer table with queries:** [`outputs/answer_table.md`](outputs/answer_table.md) · [`outputs/answer_table.csv`](outputs/answer_table.csv)
- **SQL:** [`sql/01_clean.sql`](sql/01_clean.sql) (cleaning) · [`sql/02_answers.sql`](sql/02_answers.sql) (12 questions)
- **Dashboard source:** [`dashboard/app.py`](dashboard/app.py) (canonical Streamlit app; also runs fully in-browser at [`stlite.html`](stlite.html)) · static mirror: [`index.html`](index.html) + [`site/app.js`](site/app.js)
- **Reproduce everything:** `python analysis/run_analysis.py` → `python analysis/build_static_dashboard.py` → `python analysis/build_report.py`

---

## Headline answer

**Night orders lose money on a fully-loaded basis and the free-delivery subsidy does not create a habit.**

| | Night (00:00–04:00 IST) | Day | Source |
|---|---:|---:|---|
| Delivered orders since launch | 29,343 (16.89%) | 144,383 | `outputs/answers/q03.csv` |
| AOV (GMV) | ₹475.08 | ₹575.30 | `q04.csv` |
| On-time % | 80.31% | 66.58% | `q05.csv` |
| Contribution margin / order | **−₹21.52** | **+₹97.17** | `q06.csv` |
| Refund rate (% of GMV) | 2.72% | 1.81% | `q09.csv` |

- **Total night contribution since launch:** −₹6.31 lakh over 8 weeks (day: +₹1.40 crore).
- **Worst city for night margin:** Hyderabad at −₹52.14 per night order (Gurugram −₹50.65, Mumbai −₹9.41, Bengaluru −₹1.77).
- **Night repeat rate:** 85.72% of night customers placed 2+ night orders since launch.
- **Free-delivery experiment:** night orders per assigned user **0.7467 vs 0.6501 = +14.85%** (95% CI +10.1% to +19.8%, p=1.7e-10), but conversion is flat (p=0.38), AOV flat (p=0.71), the weekly lift decays from **+36.6% in week 9 to −0.03% in week 16** (trend p=5.5e-14), and variable contribution falls by **₹12.48 per assigned user** (−31%).
- **Recommendation:** stop the blanket free-delivery waiver; keep only a capped Bengaluru/Mumbai pilot while fixing rider cost, AOV/minimum basket and store-night density; exit/renegotiate Gurugram/Hyderabad night stores.
- **Bonus:** night users do **not** order more during the day (0.430 vs 0.430 day orders/user/week post-launch); 4-week night forecast ≈ **13,457 orders** (95% range 10,910–16,005); "Ask the data" tab is built into the dashboard.

## The 12 answers (cleaned delivered orders, IST)

| # | Answer |
|---|---|
| Q1 | **316,981** delivered orders after cleaning (16 weeks) |
| Q2 | Net GMV since launch ranked: **Bengaluru ₹32,123,771.74; Mumbai ₹29,164,027.49; Gurugram ₹17,017,372.66; Hyderabad ₹16,815,852.52** (total ₹95,121,024.41) |
| Q3 | Night share **16.89%** (29,343 / 173,726) |
| Q4 | AOV: **Night ₹475.08; Day ₹575.30** |
| Q5 | On-time: **Night 80.31%; Day 66.58%** |
| Q6 | CM/order: **Night −₹21.52; Day +₹97.17** |
| Q7 | **Hyderabad** (−₹52.14/night order) |
| Q8 | Night repeat rate **85.72%** (7,687 / 8,968) |
| Q9 | Refund rate: **Night 2.72%; Day 1.81%** |
| Q10 | **3,702** duplicate order rows removed (1,133 exact + 2,569 normalised duplicates) |
| Q11 | **102,224** raw rows UTC-stamped (30.0%; all `legacy_pos`) |
| Q12 | **0.7467 free vs 0.6501 control; +14.85% lift** |

Full SQL for every answer is in `outputs/answer_table.md` and `sql/02_answers.sql`.

## Data quality (M1)

| Issue | Rows (raw) | Fix |
|---|---:|---|
| Duplicate order rows | 3,702 | Dedupe on `order_id` after normalising city + timezone; 1,133 exact + 1,022 city-only + 775 timestamp-only + 772 both |
| City spellings | 102,359 | Map 13 spellings → 4 canonical cities (validated against store/rider prefixes) |
| UTC timestamps mixed with IST | 102,224 | `legacy_pos` all have `Z` suffix → +05:30 to IST; `app` already IST; hour profiles align after conversion |
| Test orders | 917 | One QA customer `C_TEST_QA`; removed (900 after dedupe: 870 delivered, 30 cancelled) |
| Refund negative rows | 10,128 raw → 10,005 unique | Kept separate, linked via `base_order_id`; all 10,005 link to delivered non-test orders; bucket taken from base order (refund timestamp = base + 6h) |
| Cancelled orders | 8,793 → 8,661 unique | Excluded from delivered metrics |
| Missing `delivered_minutes` | 18,921 | All non-delivered rows; 0 missing among delivered orders |

Funnel: **340,249 raw → −3,702 duplicates → 336,547 unique → −900 test → −8,661 cancelled → −10,005 refund rows = 316,981 delivered orders**. Full log: `outputs/cleaning_log.csv`.

## Repo map

```
zippto/
├─ analysis/
│  ├─ run_analysis.py        # cleans via SQL, answers Q1–Q12, stats, forecast, bonus, charts
│  └─ build_report.py        # builds report/report.pdf and report/cfo_memo.pdf
├─ sql/
│  ├─ 01_clean.sql           # DuckDB cleaning: timezone, city, dedupe, refund linkage, views
│  └─ 02_answers.sql         # 12 numbered queries
├─ dashboard/
│  └─ app.py                 # canonical Streamlit dashboard (filters, drill-down, experiment, Ask the data)
├─ index.html, stlite.html   # GitHub Pages live dashboard (fast static mirror) + in-browser Stlite runner
├─ site/
│  ├─ app.js, style.css      # mirrors dashboard/app.py in the browser
│  └─ dashboard_data.json.gz # 316,981 cleaned orders + lookup/output tables (10 MB gz)
├─ report/
│  ├─ report.md / report.pdf
│  ├─ cfo_memo.md / cfo_memo.pdf
├─ outputs/
│  ├─ answer_table.md/.csv   # each answer with its query
│  ├─ answers/q01..q12.csv
│  ├─ cleaning_log.csv, cleaning_funnel.csv, city_mapping.csv, duplicate_breakdown.csv
│  ├─ unit_economics_by_hour.csv, unit_economics_by_band_total.csv,
│  │  unit_economics_by_band_city.csv, unit_economics_night_by_city.csv
│  ├─ experiment_balance.csv, experiment_main_results.csv,
│  │  experiment_weekly_novelty.csv, experiment_novelty_tests.csv
│  ├─ bonus_day_behavior.csv, bonus_day_behavior_did.csv
│  ├─ forecast_backtest.csv, forecast_4wk_daily.csv, forecast_4wk_weekly.csv
│  ├─ charts/fig1..fig6.png
│  └─ summary.json
├─ data/
│  ├─ cleaned_orders.parquet        # all deduped orders in IST (delivered + cancelled + refunds)
│  └─ delivered_dashboard.parquet   # cleaned delivered orders + experiment group + costs + refunds
├─ orders.csv, customers.csv, stores.csv, riders.csv,
│  experiment_assignment.csv, cost_sheet.json, cost_rider_by_hour.csv, questions.md
├─ requirements.txt
└─ README.md
```

## How to run

```bash
pip install -r requirements.txt

# 1. Rebuild all outputs, charts, cleaned parquet
python analysis/run_analysis.py

# 2. Rebuild the static dashboard data for GitHub Pages (index.html)
python analysis/build_static_dashboard.py

# 3. Rebuild PDFs (needs Microsoft Edge or Google Chrome for headless print-to-pdf)
python analysis/build_report.py

# 4. Run the canonical Streamlit dashboard locally
streamlit run dashboard/app.py
```

### Live dashboard (no login)

**Live URL:** <https://souhadra.github.io/zippto-night-owl/>

It is hosted on GitHub Pages from `/index.html` and opens in incognito in ~2 seconds; it needs no account, server, API key or external service beyond the Plotly chart CDN. To keep the link instant and reliable, `index.html` + `site/app.js` are a faithful static mirror generated from the same cleaned parquet by `analysis/build_static_dashboard.py`. The canonical Streamlit implementation is `dashboard/app.py` (same filters, tabs, formulas and Ask-the-data answers); `stlite.html` runs that Streamlit app entirely in the browser via Stlite as an alternative.

- Filters: **city, week range (1–16), hour band (6 bands incl. 00–04 Night), experiment group**, plus **allocate night store cost** toggle and reset.
- KPI cards: orders, gross GMV, net GMV (incl. linked refunds), AOV, CM/order with dynamically allocated city/week store cost, repeat rate (≥2 orders in view), on-time %, night share.
- Tabs: **Overview** (6 charts), **Unit economics** (band × city build-up, night city chart, hourly table), **Experiment** (official readout, live weekly novelty, balance/robustness tests, live slice), **Drill-down** (city → store, store × band matrix, 500-row order table, filtered CSV download), **Ask the data** (deterministic Q&A).
- Default filters (weeks 9–16, all cities/bands/groups) reproduce Q1–Q9 and Q12; night-only gives AOV ₹475.08, CM/order −₹21.52, on-time 80.31%, repeat 85.72%, refund 2.72%.

Redeploy: push to GitHub `main`; GitHub Pages serves the root of the public repo automatically (`.nojekyll`). To deploy the Streamlit source on Streamlit Community Cloud instead, point it at `dashboard/app.py` (no secrets needed; reads `data/delivered_dashboard.parquet` and `outputs/`).

## Deliverables checklist

| Requirement | Where |
|---|---|
| M1 Data quality (issues, rows, fix, before/after) | `report/report.pdf` §1; `outputs/cleaning_log.csv`, `outputs/cleaning_funnel.csv`; `sql/01_clean.sql` |
| M2 Unit economics by hour band and city | §3; `outputs/unit_economics_*.csv`; dashboard Unit economics tab |
| M3 12 answers + queries | §2 + Appendix A; `outputs/answer_table.md`; `sql/02_answers.sql` |
| M4 Experiment readout (balance, effects, CIs, novelty) | §4; `outputs/experiment_*.csv`; dashboard Experiment tab |
| M5 Dashboard | Live: <https://souhadra.github.io/zippto-night-owl/> (no login) · Streamlit source: `dashboard/app.py` · static mirror: `index.html` + `site/app.js` |
| M6 CFO memo (1 page) | `report/cfo_memo.pdf` / §6 |
| M7 AI judgment | §7 |
| Bonus: day behaviour, forecast, ask-the-data | §8; `outputs/bonus_*`, `outputs/forecast_*`; dashboard tabs |

## AI judgment (short version)

AI (DeepSeek in OpenCode) helped write the SQL, analysis script, dashboard and report drafts. Every figure was re-derived independently in DuckDB SQL and pandas and reconciled (316,981 delivered orders; Q6/Q7 tie to the same 29,343 night orders; Q2 ties to gross minus refunds; 10,005/10,005 refunds linked). Two real AI mistakes were caught and fixed: (1) a novelty regression with a treatment column collinear with customer fixed effects produced `NaN` SEs — replaced with a customer-level weekly-slope Welch test; (2) an earlier forecast backtest had mis-aligned city columns (32% MAPE) — fixed alignment gave 7.97% MAPE on the holdout. Full details in `report/report.pdf` §7.
