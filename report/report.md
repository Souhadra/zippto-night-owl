# Zippto Night Owl — Are late-night orders making or losing money?

**Data Analyst (Gen AI) · BuildZippto Night Owl · Round 2 submission**

- **Repo:** {{REPO_URL}}
- **Live dashboard:** {{DASHBOARD_URL}}
- **PDF report:** `report/report.pdf` · **CFO memo (1 page):** `report/cfo_memo.pdf`
- **Queries / answer table:** `outputs/answer_table.md` and `outputs/answer_table.csv` (full SQL also in `sql/02_answers.sql`)

---

## 0. Executive answer

**The CFO is right on the current economics, and Growth's habit story does not survive the data.**

- **Night orders lose money.** Since launch (28 Sep–22 Nov 2026), night orders contribute **−₹21.52 per order** after net revenue, rider cost, ₹7 packaging and night store cost, versus **+₹97.17 per order** in the day. Across 29,343 night orders that is **−₹6.31 lakh** of contribution in 8 weeks; day orders contribute **+₹1.40 crore**.
- **Every city's night business is margin-negative.** Hyderabad is worst at **−₹52.14 per night order**, then Gurugram (−₹50.65), Mumbai (−₹9.41) and Bengaluru (−₹1.77).
- **The free-delivery experiment bought frequency, not habit.** Night orders per assigned user rose **+14.85%** (0.7467 vs 0.6501, 95% CI +10.1% to +19.8%, p=1.7e-10), but conversion was flat (+1.67%, p=0.38), AOV was flat (p=0.71), and the weekly lift **decayed from +36.6% in week 9 to −0.03% in week 16** (trend p=5.5e-14). Waiving the ₹25 fee cut variable contribution by **₹12.48 per assigned user (−31%)** and cost **₹3.94 lakh** in waived fees over 8 weeks.
- **Decision:** stop blanket free delivery now. Keep night operations only as a capped pilot in Bengaluru/Mumbai while fixing unit economics (rider cost, minimum basket, store-night density); exit or renegotiate Gurugram/Hyderabad night stores. Re-test only a paid/threshold offer with a pre-registered 8-week retention endpoint.

---

## 1. Data quality & cleaning (M1)

Raw file: `orders.csv`, **340,249 rows** × 15 columns, covering 3 Aug–22 Nov 2026 (16 weeks; delivered orders start 3 Aug 06:00 IST because day ops start at 06:00 and end at midnight after the night window). Every fix is implemented in [`sql/01_clean.sql`](sql/01_clean.sql) and logged in `outputs/cleaning_log.csv`.

| Stage | Rows |
|---|---:|
| Raw order rows | 340,249 |
| Less duplicate order rows (1 row per `order_id` kept) | −3,702 |
| Unique orders | 336,547 |
| Less test orders (after dedupe) | −900 |
| Non-test unique orders | 335,647 |
| Less cancelled orders (excluded from delivered metrics) | −8,661 |
| Less refund rows (negative rows kept separate, linked by base order) | −10,005 |
| **Delivered orders after cleaning (Q1)** | **316,981** |

### Issues found, rows affected and fixes

| Issue | Rows affected (raw) | Evidence / fix | After |
|---|---:|---|---|
| **Duplicate order rows** | **3,702** | 3,702 `order_id`s appear twice. Once city spellings and timezone formatting are normalised, every duplicate group is identical on all fields. Breakdown: 1,133 exact raw duplicates, 1,022 city-spelling-only, 775 UTC/IST-format-only, 772 both. Kept first row per `order_id`. | 336,547 unique orders |
| **City spellings** | **102,359** (13 spellings → 4 cities) | `Bengaluru/Bangalore/BLR/bengaluru`, `Mumbai/Bombay/mumbai`, `Gurugram/Gurgaon/gurugram`, `Hyderabad/Hyd/hyderabad`; trimmed/lower-cased and mapped. `store_id` and `rider_id` prefixes confirm 0 mismatches. | 4 canonical cities |
| **UTC timestamps mixed with IST** | **102,224** (30.0% of raw) | All `legacy_pos` rows carry a `Z` suffix; all `app` rows (238,025) are local IST. Converted `legacy_pos` by **+05:30**. Validation: before conversion legacy peaked 12–15 and app 17–21; after +05:30 both peak 17–21 IST. | 0 UTC rows; all `ts_ist` IST |
| ↳ UTC rows crossing launch boundary | 201 raw (173 delivered) | Raw 27 Sep 18:30–23:59Z = 28 Sep 00:00–05:29 IST, i.e. **since launch**. Re-flagged on IST. | Included in since-launch |
| ↳ UTC rows in the night window | 10,206 real night rows missed + 7,504 false night rows if read as local | E.g. 20:00Z = 01:30 IST next day. Night flag uses IST hour 00–03. | Correct night window |
| **Refund rows as negative rows** | **10,128 raw → 10,005 unique refund rows** | `status='REFUNDED'`, `gmv` negative, `order_id = '<base_id>-R'`. Every refund links to a delivered, non-test base order. Refund `created_at` is exactly base `created_at` + 6h, so night/day, week and launch bucket come from the **base order**. Refunds are never counted as delivered orders; used in Net GMV (Q2) and refund rate (Q9). | 10,005 linked refunds |
| **Test orders** | **917 raw** (900 after dedupe: 870 delivered, 30 cancelled) | All belong to one QA customer `C_TEST_QA` with `is_test=True`; removed from all delivered metrics. | 0 test rows in metrics |
| Cancelled orders | 8,793 raw → 8,661 unique | Excluded from delivered metrics; kept in audit file. | 0 in delivered metrics |
| Missing `delivered_minutes` | 18,921 raw | All belong to non-delivered rows (refunds + cancelled); 0 missing among delivered orders. | 0 missing delivered |
| Store/rider city mismatch | 0 | Checked `store_id`/`rider_id` prefixes against cleaned city. | Clean |
| Discount > GMV | 163 delivered rows | Flat-₹ promos on small baskets; left unchanged (not a planted error), flagged only. | Retained |

**Cleaning decisions that matter (walkthrough):**

1. **Timezone:** dropping `legacy_pos` would throw away 30% of orders and bias the sample; reading `Z` timestamps as IST would shift 17,710 legacy rows in/out of the midnight window and misdate 201 rows across launch. We convert +05:30 and verify with hour-of-day profiles.
2. **Duplicates:** dedupe on `order_id` **after** normalisation, removing 3,702 rows; the 2,569 non-exact raw duplicates only become visible once city spellings and timezone formats are fixed.
3. **Refunds:** keep them separate and link via `base_order_id`; never treat them as delivered orders and never attribute by the refund timestamp (base + 6h can cross midnight/month).

---

## 2. The 12 questions — answers (M3)

All answers are computed on cleaned, delivered, non-test orders with IST timestamps. Full query for every answer is given in **Appendix A** and alongside each answer in `outputs/answer_table.md`.

| # | Question | Answer |
|---|---|---|
| 1 | Delivered orders after cleaning (16 weeks) | **316,981 delivered orders** |
| 2 | Net GMV (GMV − refunds) by city since launch, ranked | **1. Bengaluru ₹3,21,23,771.74**; 2. Mumbai ₹2,91,64,027.49; 3. Gurugram ₹1,70,17,372.66; 4. Hyderabad ₹1,68,15,852.52 |
| 3 | Share of since-launch orders that are night orders | **16.89%** (29,343 of 173,726) |
| 4 | AOV (GMV) since launch | **Night ₹475.08; Day ₹575.30** |
| 5 | On-time % (delivered ≤ promised minutes) since launch | **Night 80.31%; Day 66.58%** (night promise is 15 min vs 10 min day) |
| 6 | Contribution margin per order since launch | **Night −₹21.52/order; Day +₹97.17/order** (night includes ₹70.23/order night store cost) |
| 7 | City with most negative contribution margin per night order | **Hyderabad −₹52.14/night order** (Gurugram −₹50.65, Mumbai −₹9.41, Bengaluru −₹1.77) |
| 8 | Night repeat rate (customers with ≥1 night order who placed 2+) | **85.72%** (7,687 of 8,968) |
| 9 | Refund rate (refunded GMV as % of GMV) since launch | **Night 2.72%; Day 1.81%** |
| 10 | Duplicate order rows removed | **3,702** (1,133 exact + 2,569 normalised duplicates) |
| 11 | Raw rows with UTC-stamped timestamps | **102,224** (30.0% of 340,249; all `legacy_pos`) |
| 12 | Experiment: night orders per assigned user, free vs control, since launch | **Free 0.7467 vs Control 0.6501; lift +14.85%** (95% CI +10.09% to +19.83%) |

**Sanity checks:** Q2 net GMV sums to ₹9.51 crore = gross ₹9.70 crore − refunds ₹18.83 lakh. Q6 night order count (29,343) equals Q3 night count and the sum of hours 00–03 in `unit_economics_by_hour.csv`. Q7 city night orders (29,343) and order-level CM tie exactly to Q6. Refund linkage is 100% (10,005/10,005).

---

## 3. Unit economics (M2) — night orders are margin-negative

**Formula (from `cost_sheet.json` and `cost_rider_by_hour.csv`):**

```
Net revenue per order = 0.22 × (GMV − discount) + delivery fee
Order-level CM        = net revenue − rider cost (by IST hour) − ₹7 packaging
Fully-loaded CM       = order-level CM − night store cost (night orders only)
Night store cost      = ₹2,300 × 16 night-enabled stores × 56 nights
                      = ₹20,60,800, spread across 29,343 night orders = ₹70.23/night order
```

Nights = 28 Sep–22 Nov 2026 = 8 weeks × 7 = **56 nights**; 16 stores have `night_enabled=True` (4 per city). All 896 store-nights are included in the cost pool (in cleaned data each store-night happens to have ≥10 orders, so no empty store-night changes the total, but the fixed pool is charged in full).

### Contribution margin by hour band (since launch, all cities)

| Hour band (IST) | Orders | Net revenue / order | Rider / order | Packaging | Order-level CM | Night store cost / order | **CM / order** |
|---|---:|---:|---:|---:|---:|---:|---:|
| **00–04 Night** | 29,343 | ₹113.71 | ₹58.00 | ₹7.00 | ₹48.71 | ₹70.23 | **−₹21.52** |
| 06–10 Morning | 14,529 | ₹138.65 | ₹34.00 | ₹7.00 | ₹97.65 | ₹0.00 | ₹97.65 |
| 10–14 Midday | 31,949 | ₹139.37 | ₹34.00 | ₹7.00 | ₹98.37 | ₹0.00 | ₹98.37 |
| 14–18 Afternoon | 33,701 | ₹139.07 | ₹34.00 | ₹7.00 | ₹98.07 | ₹0.00 | ₹98.07 |
| 18–22 Evening | 49,548 | ₹138.77 | ₹34.00 | ₹7.00 | ₹97.77 | ₹0.00 | ₹97.77 |
| 22–24 Late | 14,656 | ₹139.02 | ₹42.00 | ₹7.00 | ₹90.02 | ₹0.00 | ₹90.02 |

![Orders and CM by hour](../outputs/charts/fig1_hourly_orders_margin.png)

Night fails on **both** revenue and cost: AOV is **₹475 vs ₹575** (17% lower), rider cost is **₹58 vs ₹34** (71% higher), and each night order carries **₹70.23** of store fixed cost. Order-level CM before store cost is positive (₹48.71), but the store-night fixed cost flips it to **−₹21.52**. Break-even needs ~**42,300 night orders** (44% more) at the same per-order CM, or ~**47 night orders per store-night** vs 32.7 today.

### Night contribution margin by city

| City | Night orders | Order-level CM / night order | Night store cost / night order | **CM / night order** |
|---|---:|---:|---:|---:|
| Hyderabad | 5,061 | ₹49.65 | ₹101.80 | **−₹52.14** |
| Gurugram | 5,239 | ₹47.68 | ₹98.34 | **−₹50.65** |
| Mumbai | 8,973 | ₹48.01 | ₹57.42 | **−₹9.41** |
| Bengaluru | 10,070 | ₹49.39 | ₹51.16 | **−₹1.77** |

![Night margin by city](../outputs/charts/fig2_city_night_margin.png)

Bengaluru is close to break-even; Hyderabad/Gurugram are structurally loss-making because they have only ~5,000 night orders each against 4 store-nights × 56 nights of fixed cost. Full band × city table: `outputs/unit_economics_by_band_city.csv`.

---

## 4. Experiment readout (M4) — free delivery vs control

**Design:** 42,000 customers randomised on 28 Sep 2026: 21,098 free delivery, 20,902 control. Perfect compliance: every free-group night order has `delivery_fee=0`; every control night order pays ₹25 (all 29,343 night orders). Day delivery fee is ₹15 for both groups (placebo clean).

### Randomisation checks

| Metric | Control | Free delivery | Difference | p-value |
|---|---:|---:|---:|---:|
| Assigned users | 20,902 | 21,098 | +196 | — |
| Pre-period orders / user | 3.4141 | 3.4076 | −0.0065 | 0.826 |
| Pre-period GMV / user | ₹1,972.91 | ₹1,961.78 | −₹11.13 | 0.534 |
| Pre-period AOV | ₹578.49 | ₹575.66 | −₹2.83 | 0.134 |
| Pre-period active user share | 85.77% | 86.82% | **+1.05 pp** | **0.0017** |
| City mix (chi-square) | — | — | — | 0.492 |
| Signed up in 2026 share | 53.11% | 54.27% | **+1.16 pp** | **0.0175** |

**Balance verdict:** pre-period order frequency, GMV, AOV and city mix are balanced, but two baseline indicators are slightly imbalanced (pre-period active share +1.05pp, 2026 signup share +1.16pp). We flag this honestly; adjusting the primary outcome for pre-period orders, city and signup changes the treatment effect from **0.09658 to 0.09675** orders/user (p=1.6e-10), so the conclusion is unchanged. Pre-period day-order weekly trends are parallel (weeks 1–8 both ~0.42–0.44 orders/user/week).

### Main results (since launch, 8 weeks)

| Outcome | Control | Free delivery | Difference | Lift % (95% CI) | p-value |
|---|---:|---:|---:|---:|---:|
| **Night orders per assigned user (primary)** | **0.6501** | **0.7467** | **+0.0966** | **+14.85% (+10.09%, +19.83%)** | **1.7e-10** |
| Conversion: user with ≥1 night order | 21.175% | 21.528% | +0.353 pp | +1.67% (−2.00%, +5.47%) | 0.377 |
| Frequency: night orders per night buyer | 3.0703 | 3.4685 | +0.3982 | +12.97% (+10.60%, +15.39%) | 2.2e-29 |
| Share of users with 2+ night orders | 17.63% | 18.97% | +1.34 pp | +7.59% (+3.33%, +12.04%) | 0.00039 |
| Night AOV (₹) | 474.54 | 475.54 | +0.99 | +0.21% (−0.88%, +1.31%) | 0.707 |
| Night GMV per assigned user (₹) | 308.51 | 355.09 | +46.57 | +15.10% (+10.16%, +20.25%) | 3.5e-10 |
| Placebo: day orders per assigned user | 3.4213 | 3.4539 | +0.0326 | +0.95% (−0.75%, +2.69%) | 0.275 |
| Net revenue per night order (₹) | 126.99 | 102.26 | **−24.73** | −19.47% | <1e-300 |
| **Variable contribution per night order (₹)** | **61.99** | **37.26** | **−24.73** | **−39.89%** | **<1e-300** |
| **Variable contribution per assigned user (₹)** | **40.30** | **27.82** | **−12.48** | **−30.96% (−34.28%, −27.48%)** | **5.5e-48** |
| Fully-loaded contribution per assigned user (₹, after ₹70.23/order store cost) | −5.36 | −24.62 | **−19.26** | — | 1.8e-259 |
| Average discount per night order (₹) | 10.97 | 10.73 | −0.25 | −2.26% | 0.378 |

**Reading it:** free delivery does **not** convert new night users (conversion +0.35pp, p=0.38) and does not raise AOV. It only makes existing night buyers order more often (frequency +12.97%). The extra order volume raises GMV per user by ₹46.57, but waiving ₹25 on every night order cuts net revenue and variable contribution by ₹24.73 per order: **−₹12.48 per assigned user**. Raw totals over 8 weeks: free group variable contribution **₹5.87 lakh** vs control **₹8.42 lakh** despite 2,165 more night orders; waived fees = 25 × 15,754 = **₹3.94 lakh**. If the fixed store cost is allocated per order, both groups are negative and free delivery is **₹19.26/user worse**; note this allocation charges the free arm for its extra orders even though store cost is fixed, so the incremental cash effect of the experiment is the variable-contribution gap (**−₹12.48/user, ≈ −₹2.6 lakh over the 8 weeks**).

### Novelty effect — the lift decays to zero

| Week | Control night orders / user | Free night orders / user | Lift % | Control buyer share | Free buyer share |
|---:|---:|---:|---:|---:|---:|
| 9 (launch) | 0.0794 | 0.1084 | **+36.6%** | 6.61% | 8.57% |
| 10 | 0.0789 | 0.1003 | +27.2% | 6.75% | 8.14% |
| 11 | 0.0851 | 0.0954 | +12.0% | 7.09% | 7.67% |
| 12 | 0.0790 | 0.0904 | +14.4% | 6.75% | 7.48% |
| 13 | 0.0801 | 0.0883 | +10.2% | 6.78% | 7.31% |
| 14 | 0.0815 | 0.0917 | +12.5% | 6.89% | 7.54% |
| 15 | 0.0819 | 0.0880 | +7.5% | 6.77% | 7.19% |
| 16 | 0.0843 | 0.0842 | **−0.03%** | 7.17% | 6.92% |

![Novelty effect](../outputs/charts/fig3_experiment_novelty.png)

First 4 weeks lift **+22.37%** vs last 4 weeks **+7.46%**; weeks 15–16 **+3.67%**; week 16 **−0.03%**. Customer-level weekly slope difference (free − control) = **−0.00337 orders/user/week²** (Welch t=−7.52, p=5.5e-14). This is a classic novelty / promotional-response pattern, not habit formation.

![Experiment margin](../outputs/charts/fig4_experiment_margin.png)

### Could the experiment result be wrong? (honest uncertainty)

- **Statistical precision:** primary p=1.7e-10 with 95% CI +10.1% to +19.8% lift; Welch test on per-user counts allows for over-dispersion. The average 8-week effect is very unlikely to be zero.
- **Randomisation imbalance:** baseline active share differs by 1.05pp (p=0.0017) and 2026 signup share by 1.16pp (p=0.0175). Pre-orders/GMV/AOV/city are balanced, and regression adjustment for pre-orders + city + signup leaves the effect at 0.09675 (SE 0.0151). The small imbalances do not explain +14.85%.
- **What could still bias it:** this is intent-to-treat on **delivered** orders; cancellations/refunds are excluded from the primary outcome. Cancel/refund behaviour is similar across groups (post-launch cancellations 2,500 vs 2,437; refund rows 2,896 vs 2,814), so selection from delivery failure is unlikely to reverse the result. Spillover is minimal (customer-level randomisation; day orders placebo +0.95%, p=0.28). It is one 8-week window in 4 cities; seasonality, rider supply shocks or repeat-account sharing are not testable here.
- **The bigger uncertainty is not "did orders rise?" but "does it last and is it worth it?"** The effect is concentrated in early weeks and gone by week 16; the margin result is negative and large. Even the most favourable point estimate does not justify a permanent fee waiver.

---

## 5. Dashboard (M5)

**Live URL:** <https://souhadra.github.io/zippto-night-owl/> (opens in incognito in ~2 seconds, no login).

The canonical Streamlit app is in [`dashboard/app.py`](dashboard/app.py). It reads the cleaned delivered-order parquet (`data/delivered_dashboard.parquet`, built by `analysis/run_analysis.py`) and includes:

- **Filters:** city, week range (1–16), hour band (six bands incl. 00–04 Night), experiment group, and a toggle to allocate night store cost.
- **KPI cards:** orders, gross GMV, net GMV (incl. linked refunds), AOV, CM/order (with dynamically allocated city/week store cost), repeat rate (≥2 orders in view), on-time %, night share.
- **Tabs:** Overview (orders/CM by hour, weekly trends, city CM), Unit economics (band × city build-up, night city waterfall, hourly table), Experiment (live weekly novelty + official readout/balance tables + live slice), Drill-down (city → store table, store × hour-band matrix, 500-row order table, CSV download), and **Ask the data** (deterministic chat interface for the key questions).
- **Consistency:** with default filters (weeks 9–16, all cities/bands/groups) the KPI cards reproduce Q1–Q9, Q12 and the experiment tables.

**Hosting:** GitHub Pages serves [`index.html`](../index.html) + [`site/app.js`](../site/app.js), a static mirror generated from the same parquet by [`analysis/build_static_dashboard.py`](../analysis/build_static_dashboard.py); [`stlite.html`](../stlite.html) runs the Streamlit app itself in the browser via Stlite. **Run locally:** `pip install -r requirements.txt && streamlit run dashboard/app.py` (or rebuild the static mirror with `python analysis/build_static_dashboard.py`). **Deploy:** push to the public GitHub repo → Pages from `main`/root serves the fast static dashboard; Streamlit Community Cloud can host `dashboard/app.py` directly (no secrets required).

---

<div class="pagebreak"></div>

## 6. CFO memo (1 page) (M6)

*Also provided as a standalone 1-page PDF: [`report/cfo_memo.pdf`](cfo_memo.pdf).*

**Decision: stop the blanket night free-delivery subsidy and put night operations on a short leash.** Keep only a capped Bengaluru/Mumbai pilot while renegotiating night rider and store costs; exit or renegotiate Hyderabad/Gurugram night stores (break-even needs roughly **double** their current night orders: +105% Hyderabad, +106% Gurugram, vs +3.6% Bengaluru and +20% Mumbai).

**Three pieces of evidence**

1. **Night loses money on every order, in every city.** Night contribution is **−₹21.52/order** vs +₹97.17/day; −₹6.31 lakh over 8 weeks. Hyderabad (−₹52.14) and Gurugram (−₹50.65) are the worst; Bengaluru is closest to break-even (−₹1.77). The loss is structural: 17% lower AOV, 71% higher rider cost (₹58 vs ₹34) and ₹70.23/order of night store cost.
2. **Free delivery buys frequency, not customers or habit.** Orders per assigned user rose +14.85% (p=1.7e-10), but conversion was flat (p=0.38), AOV flat (p=0.71), and the lift fell from +36.6% in week 9 to −0.03% in week 16. It is a promo response that decays.
3. **The subsidy destroys margin.** Waiving the ₹25 fee cut variable contribution by ₹12.48 per assigned user (−31%) and spent ₹3.94 lakh on waived fees over 8 weeks; free group variable contribution was ₹5.87 lakh vs ₹8.42 lakh control despite 2,165 extra night orders.

**Risks / what would change the decision**

- The experiment is 8 weeks in 4 cities; a true long-run habit could take longer, but we see no retention signal by week 16 and cannot fund a permanent subsidy on hope. A smaller paid-threshold test (e.g., free delivery above a basket size) could protect conversion without giving away ₹25 on every order.
- Baseline imbalance (pre-active +1.05pp, p=0.002) is a caveat; adjusted and unadjusted effects match, so it does not change the call. Cancel/refund rates are similar across arms.
- Store costs are fixed per store-night: closing night stores in weak cities saves ₹2,300/store/night quickly, but could hurt brand in those cities; Bengaluru/Mumbai have enough density to test fixes first. Night orders also show better on-time % (80.3% vs 66.6% at 15-min promise) and lower AOV, so re-pricing / minimum basket is a viable lever.

**Ask:** approve stopping the blanket fee waiver immediately; fund a 4-week Bengaluru/Mumbai pilot with a minimum-basket free-delivery threshold and renegotiated night rider rate; re-forecast night demand (~13,500 orders over the next 4 weeks) before committing to any store-night expansion.

<div class="pagebreak"></div>

---

## 7. AI judgment (M7)

**Where AI helped.** I used an AI coding/analysis assistant (DeepSeek in OpenCode) to draft the DuckDB cleaning and answer SQL, write the pandas/scipy experiment and forecast scripts, build the Streamlit dashboard, and turn verified outputs into this report and the CFO memo. It was most useful for speed on boilerplate (SQL date/time parsing, Streamlit layout, chart code) and for suggesting robustness checks I might not have run first (regression adjustment for baseline imbalance, per-week novelty trend, placebo day-orders outcome).

**How I checked it.** Every headline number was recomputed independently: DuckDB SQL (`sql/02_answers.sql`) vs pandas (`analysis/run_analysis.py`) agreed on 340,249 raw rows, 3,702 duplicate rows, 336,547 unique orders, 316,981 delivered orders and all Q1–Q12 values; Q6/Q7 totals reconcile to the same 29,343 night orders and Q2 sums to gross minus refunds; the 10,005 refund linkage is 100%; the timezone conversion was validated on hour-of-day distributions and launch-boundary row counts; the dashboard was run through Streamlit's `AppTest`; forecast model choice was selected on a 14-day holdout (WAPE 8.31% vs 8.43% OLS and 8.40% weekday mean). I did not accept AI-generated prose numbers without reading them from the exported CSVs.

**One place AI was wrong.** The AI's first version of the novelty regression put a customer fixed effect together with a treatment column that is constant within customer; the design matrix became singular, the interaction standard error came out `NaN`, and the script printed a meaningless `t=nan` into the results table. The warning was caught when checking the output CSV. I replaced it with a customer-level weekly-slope comparison (Welch test), which is simpler and robust to within-customer correlation (`t=−7.52`, p=5.5e-14). A second, earlier slip: an AI-written forecast backtest reported 32% MAPE because it aligned city predictions in a custom order against pandas' alphabetically ordered columns; after matching column order, holdout MAPE was ~8%. Both examples are why every AI-generated table in this repo is reconciled against an independent calculation.

---

## 8. Bonus analyses (+30)

### 8.1 Do night users order more during the day too?

**No.** Across all 42,000 assigned customers, customers who ever placed a delivered night order since launch (N=8,968) placed **0.4299 day orders/user/week** after launch vs **0.4297** for non-night customers (N=33,032) — a ratio of 1.0005. Before launch they were already almost identical (0.4317 vs 0.4249). Difference-in-differences on the change in day orders is **−0.0066 orders/user/week** (95% CI −0.0143 to +0.0010, p=0.089), i.e. no evidence night users increase daytime ordering; if anything a tiny decline. Day GMV/user/week is also identical after launch (₹247.07 vs ₹247.25). Control-only results match: 0.4267 vs 0.4279 post-launch. Night buyers are not simply heavier users across the day; the night occasion is incremental. (Table: `outputs/bonus_day_behavior.csv`.)

![Day behaviour of night users](../outputs/charts/fig6_bonus_day_behavior.png)

### 8.2 Four-week night demand forecast (weeks 17–20: 23 Nov–20 Dec 2026)

Per-city nightly night orders (56 nights, 28 Sep–22 Nov) modelled as **log-OLS with linear week trend + day-of-week dummies**; chosen over OLS and weekday-mean on a 14-day holdout (last 14 nights): **MAPE 7.97%, WAPE 8.31%**, 95% intervals from in-sample residual sigma.

| Forecast week | Week start | Bengaluru | Mumbai | Gurugram | Hyderabad | **Total** | 95% PI |
|---:|---|---:|---:|---:|---:|---:|---:|
| 17 | 23 Nov 2026 | 1,150 | 1,072 | 631 | 581 | **3,434** | 2,797–4,071 |
| 18 | 30 Nov 2026 | 1,128 | 1,062 | 626 | 571 | **3,387** | 2,750–4,024 |
| 19 | 7 Dec 2026 | 1,106 | 1,052 | 622 | 561 | **3,341** | 2,704–3,978 |
| 20 | 14 Dec 2026 | 1,085 | 1,042 | 617 | 552 | **3,296** | 2,659–3,933 |
| **Total** | | **4,469** | **4,228** | **2,496** | **2,265** | **13,457** | **10,910–16,005** |

![4-week forecast](../outputs/charts/fig5_forecast.png)

The model extrapolates the mild negative trend (night orders fell from 3,946 in launch week to 3,538 in week 16). Forecast is for delivered night orders at current operations; it assumes no policy/price change and no holidays. Files: `outputs/forecast_4wk_daily.csv`, `outputs/forecast_4wk_weekly.csv`, `outputs/forecast_backtest.csv`.

### 8.3 "Ask the data" chat

A deterministic, query-backed "Ask the data" tab is built into the dashboard (no API key required): it answers questions on margin, worst city, experiment result, duplicates, UTC rows, refunds, repeat rate, AOV, on-time %, forecast and daytime behaviour, with suggested question buttons. It answers from the same cleaned tables and prints the reconciliation numbers rather than free-form generated text.

---

## 9. Walkthrough — three answers to rehearse

**"Talk me through one cleaning decision."** UTC/IST. 102,224 raw `legacy_pos` rows carry a `Z` suffix and must be shifted +05:30; `app` rows are already IST. Evidence: before conversion legacy peaks at 12–15 while app peaks at 17–21; after +05:30 both peak at 17–21. Impact: 10,206 real night rows would be missed and 7,504 non-night rows falsely included; 201 raw rows (173 delivered) sit across the 28 Sep launch boundary. We convert rather than drop, and keep `legacy_pos` rows.

**"How did you compute margin?"** Net revenue = 22% × (GMV − discount) + delivery fee; subtract rider cost from `cost_rider_by_hour.csv` at the order's IST hour and ₹7 packaging. For night orders subtract night store cost: ₹2,300 × 16 night-enabled stores × 56 nights = ₹20,60,800 spread over 29,343 night orders = ₹70.23/order. Day orders get no store cost. Result: night order-level CM +₹48.71, fully loaded **−₹21.52**; day **+₹97.17**. For Q7 the same build-up is done per city using 4 stores × 56 nights per city.

**"Could the experiment result be wrong?"** The average 8-week +14.85% lift is statistically robust (p=1.7e-10, 95% CI +10.1% to +19.8%), and the baseline imbalances (pre-active +1.05pp, p=0.002; 2026 signup +1.16pp, p=0.018) do not change it after adjustment (0.09675 vs 0.09658). But the effect is **not durable**: weekly lift decays from +36.6% to −0.03% (trend p=5.5e-14), conversion and AOV are flat, and margin is clearly worse (−₹12.48 variable contribution per user). So the risk is not that the measured lift is fake; it is over-generalising an early promo bump into a habit.

---

## 10. Limitations & reproducibility

- One 8-week post-launch window (56 nights), 4 Indian cities; festive/holiday effects are not modelled separately (Diwali on 8 Nov 2026 fell in week 14, affecting both experiment arms, so it largely cancels in the treatment comparison but can move weekly totals and the forecast baseline), nor are competitor or rider-supply shocks. Forecast is a statistical baseline, not causal.
- Delivered orders only per brief; assumptions: free-delivery fee waiver is already in `delivery_fee`; refunds are partial and linked by base order; store cost applies from launch night 1 (28 Sep) through 22 Nov (56 nights). If night store count or night eligibility changes, margin changes.
- 163 delivered rows have discount > GMV; left unchanged and flagged. AOV/refund rate denominators use gross delivered GMV.
- **Reproduce:** `pip install -r requirements.txt` → `python analysis/run_analysis.py` → `python analysis/build_static_dashboard.py` → `python analysis/build_report.py` (rebuilds PDFs); `streamlit run dashboard/app.py` runs the canonical Streamlit app locally.

---

## Appendix A — SQL for each answer

All queries are copied from `sql/02_answers.sql` and run on `clean_orders` / views created by `sql/01_clean.sql`.

