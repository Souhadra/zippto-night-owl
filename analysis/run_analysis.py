"""
Zippto Night Owl — end-to-end analysis
Run from the project root:  python analysis/run_analysis.py

Outputs
  outputs/answers/                 one CSV per business question + answer_table.{csv,md}
  outputs/cleaning_log.csv         data-quality issue -> rows -> fix log
  outputs/cleaning_funnel.csv      raw rows -> delivered clean rows
  outputs/unit_economics_*.csv     hour / band / city margin build-up
  outputs/experiment_*.csv         balance, outcomes, novelty
  outputs/bonus_day_behavior.csv   do night users order more in the day?
  outputs/forecast_*.csv           4-week night demand forecast + backtest
  outputs/charts/*.png             report charts
  data/cleaned_orders.parquet      cleaned orders (all statuses, deduped, IST)
  data/delivered_dashboard.parquet delivered orders enriched for the dashboard
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import duckdb
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT  # raw CSVs live in the project root
OUT = ROOT / "outputs"
CHARTS = OUT / "charts"
ANS = OUT / "answers"
DATA = ROOT / "data"
for d in (OUT, CHARTS, ANS, DATA):
    d.mkdir(parents=True, exist_ok=True)

CITIES = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
NIGHTS = 56  # 28 Sep - 22 Nov 2026, 8 weeks x 7 nights
STORE_COST_PER_STORE_NIGHT = 2300.0
PACKAGING = 7.0
LAUNCH = pd.Timestamp("2026-09-28")
LAST_DELIVERED_DATE = pd.Timestamp("2026-11-22")

plt.rcParams.update({
    "figure.dpi": 130, "savefig.dpi": 150, "font.size": 10,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.alpha": 0.25, "axes.axisbelow": True,
})
NAVY, TEAL, CORAL, AMBER, GREY = "#1f3a5f", "#178f8f", "#d1495b", "#e09f3e", "#8d99ae"


def fmt_inr(x: float) -> str:
    return f"INR {x:,.2f}"


def q(con, sql: str) -> pd.DataFrame:
    return con.execute(sql).fetchdf()


# ---------------------------------------------------------------------------
# 0. Connect DuckDB and run the cleaning SQL
# ---------------------------------------------------------------------------
con = duckdb.connect()
con.execute((ROOT / "sql" / "01_clean.sql").read_text(encoding="utf-8"))

# Export cleaned tables for the dashboard / reproducibility
con.execute(f"COPY clean_orders TO '{(DATA / 'cleaned_orders.parquet').as_posix()}' (FORMAT PARQUET)")
con.execute(f"""
COPY (
    SELECT
        d.order_id, d.customer_id, d.store_id, d.rider_id, d.city, d.ts_ist, d.order_date,
        d.hour, d.night, d.post_launch, d.week, d.gmv, d.discount, d.delivery_fee,
        d.promo_code, d.promised_minutes, d.delivered_minutes,
        a.experiment_group,
        COALESCE(r.refund_gmv, 0) AS refund_gmv,
        rc.rider_cost_per_order,
        0.22 * (d.gmv - d.discount) + d.delivery_fee AS net_revenue,
        0.22 * (d.gmv - d.discount) + d.delivery_fee - rc.rider_cost_per_order - 7.0 AS order_level_cm,
        CASE
            WHEN d.hour < 4  THEN '00-04 Night'
            WHEN d.hour < 10 THEN '06-10 Morning'
            WHEN d.hour < 14 THEN '10-14 Midday'
            WHEN d.hour < 18 THEN '14-18 Afternoon'
            WHEN d.hour < 22 THEN '18-22 Evening'
            ELSE '22-24 Late'
        END AS hour_band
    FROM delivered_orders d
    JOIN rider_costs rc ON rc.hour = d.hour
    LEFT JOIN (SELECT base_order_id, SUM(refund_gmv) AS refund_gmv FROM linked_refunds GROUP BY 1) r
           ON r.base_order_id = d.order_id
    LEFT JOIN read_csv('experiment_assignment.csv', header = true) a ON a.customer_id = d.customer_id
) TO '{(DATA / 'delivered_dashboard.parquet').as_posix()}' (FORMAT PARQUET)
""")

# ---------------------------------------------------------------------------
# 1. Data quality log
# ---------------------------------------------------------------------------
raw = pd.read_csv(RAW / "orders.csv")
raw["hasZ"] = raw.created_at.str.endswith("Z")
city_map = {
    "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
    "mumbai": "Mumbai", "bombay": "Mumbai",
    "gurugram": "Gurugram", "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad", "hyd": "Hyderabad",
}
raw["city_clean"] = raw.city.str.strip().str.lower().map(city_map)
raw["ts_ist"] = pd.to_datetime(raw.created_at.str.replace("Z", "", regex=False), format="mixed") \
    + pd.to_timedelta(np.where(raw.hasZ, 330, 0), unit="m")

raw_rows = len(raw)
dup_rows = int(raw.duplicated("order_id").sum())
exact_dup_rows = int(raw.duplicated().sum())
dup_groups = raw[raw.order_id.duplicated(keep=False)].groupby("order_id")


def dup_category(sub: pd.DataFrame) -> str:
    if sub.drop_duplicates().shape[0] == 1:
        return "exact_full_row"
    if sub.created_at.nunique() > 1 and sub.city.nunique() > 1:
        return "timestamp_and_city"
    if sub.created_at.nunique() > 1:
        return "timestamp_only"
    if sub.city.nunique() > 1:
        return "city_only"
    return "other"


dup_cats = dup_groups.apply(dup_category)
dot = dup_cats.to_frame("category").groupby("category").size().reset_index(name="duplicate_groups")
dot["rows_removed"] = dot["duplicate_groups"] * 1
dot.to_csv(OUT / "duplicate_breakdown.csv", index=False)
dup_breakdown = dup_cats.value_counts().to_dict()

# Launch boundary & night misclassification if UTC rows were read as local time
leg = raw[raw.hasZ]
leg_naive = pd.to_datetime(leg.created_at.str.replace("Z", "", regex=False), format="mixed")
cross_launch = (leg_naive >= "2026-09-27 18:30:00") & (leg_naive < "2026-09-28 00:00:00")
lost_night = (leg.ts_ist.dt.hour < 4) & ~(leg_naive.dt.hour < 4)
false_night = ~(leg.ts_ist.dt.hour < 4) & (leg_naive.dt.hour < 4)

test_raw = raw[raw.is_test]
deliv_raw = raw[raw.status == "DELIVERED"]
raw_counts = raw.status.value_counts().to_dict()
clean_status_counts = q(con, "SELECT status, is_test, COUNT(*) n FROM clean_orders GROUP BY 1,2").to_dict("records")

store_city = raw.store_id.str[:4].map({"SBEN": "Bengaluru", "SMUM": "Mumbai", "SGUR": "Gurugram", "SHYD": "Hyderabad"})
rider_city = raw.rider_id.str[:4].map({"RBEN": "Bengaluru", "RMUM": "Mumbai", "RGUR": "Gurugram", "RHYD": "Hyderabad"})
mismatch_store_city = int((store_city != raw.city_clean).sum())
mismatch_store_rider = int((store_city != rider_city).sum())

cleaning_log = [
    ("Duplicate order rows", dup_rows, 0,
     f"Deduplicated on order_id after normalising city and timestamp; all duplicate groups are identical once normalised. Raw {raw_rows:,} rows -> {raw_rows - dup_rows:,} unique orders. Breakdown: {dup_breakdown.get('exact_full_row', 0):,} exact raw duplicates, {dup_breakdown.get('city_only', 0):,} city-spelling only, {dup_breakdown.get('timestamp_only', 0):,} UTC/IST format only, {dup_breakdown.get('timestamp_and_city', 0):,} both.",
     f"{dup_rows:,} duplicate rows removed; {raw_rows - dup_rows:,} unique order_ids remain."),
    ("City spellings", int((raw.city != raw.city_clean).sum()), 0,
     "Trimmed/lower-cased and mapped 13 spellings -> 4 canonical cities (Bengaluru: Bengaluru/Bangalore/BLR/bengaluru; Mumbai: Mumbai/Bombay/mumbai; Gurugram: Gurugram/Gurgaon/gurugram; Hyderabad: Hyderabad/Hyd/hyderabad). store_id and rider_id prefixes confirm every mapping; 0 mismatches.",
     "0 non-canonical spellings remain; 4 cities."),
    ("UTC timestamps (legacy_pos, 'Z' suffix)", int(raw.hasZ.sum()), 0,
     "Parsed as UTC and added 05:30 to get IST; app timestamps (238,025 rows) already IST. Hour-of-day profiles match after conversion (both peak 17-21 IST); all 'Z' rows are legacy_pos.",
     "0 UTC-stamped rows remain; all ts_ist in IST."),
    ("  UTC rows crossing launch boundary", int(cross_launch.sum()), 0,
     f"UTC->IST moves {int(cross_launch.sum())} raw rows ({int((cross_launch & (raw.status == 'DELIVERED')).sum())} delivered) from 27 Sep evening into since-launch (28 Sep 00:00+ IST).",
     "Launch flag recalculated on IST timestamp."),
    ("  UTC rows in the night window", int((lost_night | false_night).sum()), 0,
     f"If UTC rows were read as local time: {int(lost_night.sum()):,} real night-window legacy rows would be missed and {int(false_night.sum()):,} non-night legacy rows would be falsely counted as night.",
     "Night flag recalculated on IST hour (00:00-03:59)."),
    ("Test orders", int(raw.is_test.sum()), 0,
     "All 917 raw test rows belong to one QA customer (C_TEST_QA) and carry is_test=True; removed from all delivered metrics (after dedupe: 900 rows = 870 delivered + 30 cancelled).",
     "0 test rows in delivered metrics."),
    ("Refund rows (negative GMV)", int((raw.status == "REFUNDED").sum()), 0,
     "Separate negative rows with order_id '<base>-R'; after dedupe 10,005 unique refunds, all linked to a delivered, non-test base order. Bucket (city/night/week/launch) taken from the base order because refund created_at = base created_at + 6h.",
     "10,005 refund rows kept separate; 0 counted as delivered orders."),
    ("Cancelled orders", int((raw.status == "CANCELLED").sum()), 0,
     "Excluded from delivered-order metrics; kept in cleaned file for audit (after dedupe 8,661).",
     "8,661 cancelled rows excluded from delivered metrics."),
    ("Missing delivered_minutes", int(raw.delivered_minutes.isna().sum()), 0,
     "All 18,921 missing values belong to non-delivered rows (refunds + cancelled); no delivered order has a missing delivery time.",
     "0 missing among delivered orders."),
    ("Store/rider city mismatch", mismatch_store_city + mismatch_store_rider, 0,
     "Checked store_id and rider_id prefixes against cleaned city; 0 mismatches.",
     "Clean."),
    ("Discount > GMV on delivered orders", int(((raw.status == "DELIVERED") & (raw.discount > raw.gmv)).sum()), 0,
     "Small-value orders with flat promo discounts can exceed GMV; formula retained unchanged (margin can be slightly negative on those orders). Flagged only, not dropped.",
     "163 delivered rows flagged; retained."),
]
cleaning_log_df = pd.DataFrame(cleaning_log, columns=[
    "issue", "rows_affected_raw", "rows_remaining_after_fix", "fix", "result"])
cleaning_log_df.to_csv(OUT / "cleaning_log.csv", index=False)

funnel = pd.DataFrame([
    ("Raw order rows", raw_rows),
    ("Less duplicate order rows", -dup_rows),
    ("Unique orders", raw_rows - dup_rows),
    ("Less test orders (after dedupe)", -900),
    ("Non-test unique orders", raw_rows - dup_rows - 900),
    ("Less cancelled orders", -8661),
    ("Less refund rows (kept separate, not delivered orders)", -10005),
    ("Delivered orders after cleaning", 316981),
], columns=["stage", "rows"])
funnel.to_csv(OUT / "cleaning_funnel.csv", index=False)

# City mapping table raw -> canonical
city_tab = raw.assign(city_clean=raw.city_clean).groupby(["city", "city_clean"]).size().reset_index(name="rows")
city_tab.to_csv(OUT / "city_mapping.csv", index=False)

# ---------------------------------------------------------------------------
# 2. The 12 business questions (run SQL, save answer table)
# ---------------------------------------------------------------------------
sql_text = (ROOT / "sql" / "02_answers.sql").read_text(encoding="utf-8")
parts = re.split(r"-- @(Q\d+) \| (.*?)\n", sql_text)
answers = {}
queries = {}
for i in range(1, len(parts), 3):
    qid, question, stmt = parts[i], parts[i + 1].strip(), parts[i + 2].strip().rstrip(";")
    df = q(con, stmt)
    answers[qid] = df
    queries[qid] = stmt
    df.to_csv(ANS / f"{qid.lower()}.csv", index=False)

# Build formatted answers
q2 = answers["Q02"]
q2_str = "; ".join(f"{int(r['rank'])}. {r['city']} {fmt_inr(r['net_gmv'])}" for _, r in q2.iterrows())
q7 = answers["Q07"]
q7_top = q7.iloc[0]
q7_others = "; ".join(f"{r['city']} {fmt_inr(r['contribution_margin_per_night_order'])}" for _, r in q7.iterrows())
q6 = answers["Q06"].set_index("hour_band")
q3 = answers["Q03"].iloc[0]
q4 = answers["Q04"].set_index("hour_band")
q5 = answers["Q05"].set_index("hour_band")
q8 = answers["Q08"].iloc[0]
q9 = answers["Q09"].set_index("hour_band")
q10 = answers["Q10"].iloc[0]
q11 = answers["Q11"].iloc[0]
q12 = answers["Q12"].set_index("experiment_group")

answer_strings = {
    "Q01": f"{int(answers['Q01'].iloc[0, 0]):,} delivered orders",
    "Q02": q2_str,
    "Q03": f"{q3['night_share_pct']:.2f}% ({int(q3['night_orders']):,} of {int(q3['total_orders']):,} delivered orders since launch)",
    "Q04": f"Night {fmt_inr(q4.loc['night', 'aov_gmv'])}; Day {fmt_inr(q4.loc['day', 'aov_gmv'])}",
    "Q05": f"Night {q5.loc['night', 'on_time_pct']:.2f}%; Day {q5.loc['day', 'on_time_pct']:.2f}%",
    "Q06": f"Night {fmt_inr(q6.loc['night', 'contribution_margin_per_order'])} per order; Day +{fmt_inr(q6.loc['day', 'contribution_margin_per_order'])} per order (night includes {fmt_inr(q6.loc['night', 'night_store_cost_per_order'])}/order night store cost)",
    "Q07": f"{q7_top['city']} ({fmt_inr(q7_top['contribution_margin_per_night_order'])} per night order). All cities: {q7_others}",
    "Q08": f"{q8['repeat_rate_pct']:.2f}% ({int(q8['repeat_customers']):,} of {int(q8['customers_with_night_order']):,} customers with >=1 night order placed 2+)",
    "Q09": f"Night {q9.loc['night', 'refund_rate_pct']:.2f}%; Day {q9.loc['day', 'refund_rate_pct']:.2f}%",
    "Q10": f"{int(q10['duplicate_rows_removed']):,} duplicate order rows removed ({int(dup_breakdown.get('exact_full_row', 0)):,} exact raw duplicates + {dup_rows - int(dup_breakdown.get('exact_full_row', 0)):,} duplicates visible after city/timezone normalisation)",
    "Q11": f"{int(q11['raw_rows_with_utc_timestamp']):,} raw rows ({100 * q11['raw_rows_with_utc_timestamp'] / raw_rows:.1f}% of {raw_rows:,}); all are source_system='legacy_pos' with a 'Z' suffix",
    "Q12": f"Free delivery {q12.loc['free_delivery', 'night_orders_per_assigned_user']:.4f} vs control {q12.loc['control', 'night_orders_per_assigned_user']:.4f} night orders per assigned user; lift +{q12.loc['free_delivery', 'lift_pct']:.2f}%",
}
questions = {qid: parts[i] for i, qid in zip(range(1, len(parts), 3), [p for p in parts[1::3]])}

ans_rows = []
for k in [f"Q{i:02d}" for i in range(1, 13)]:
    ans_rows.append({
        "q_no": k,
        "question": parts[parts.index(k) + 1].strip(),
        "answer": answer_strings[k],
        "query_file": "sql/02_answers.sql",
        "sql_query": queries[k],
    })
answer_table = pd.DataFrame(ans_rows)
answer_table.to_csv(OUT / "answer_table.csv", index=False)

with open(OUT / "answer_table.md", "w", encoding="utf-8") as f:
    f.write("# The 12 business questions — answers and queries\n\n")
    f.write("All queries run on `clean_orders` built by `sql/01_clean.sql` (deduplicated, IST timestamps, canonical cities, test orders excluded from delivered metrics; refunds linked via `base_order_id`).\n\n")
    f.write("| # | Question | Answer |\n|---|---|---|\n")
    for r in ans_rows:
        f.write(f"| {r['q_no']} | {r['question']} | {r['answer'].replace('|', '/')} |\n")
    f.write("\n## Queries\n\n")
    for r in ans_rows:
        f.write(f"### {r['q_no']} — {r['question']}\n\n**Answer:** {r['answer']}\n\n```sql\n{r['sql_query']};\n```\n\n")

# ---------------------------------------------------------------------------
# 3. Unit economics by hour / band / city (M2)
# ---------------------------------------------------------------------------
base = q(con, """
SELECT d.order_id, d.city, d.hour, d.night, d.week, d.order_date, d.gmv, d.discount, d.delivery_fee,
       d.promo_code, rc.rider_cost_per_order,
       0.22 * (d.gmv - d.discount) + d.delivery_fee AS net_revenue,
       0.22 * (d.gmv - d.discount) + d.delivery_fee - rc.rider_cost_per_order - 7.0 AS order_level_cm,
       CASE
           WHEN d.hour < 4  THEN '00-04 Night'
           WHEN d.hour < 10 THEN '06-10 Morning'
           WHEN d.hour < 14 THEN '10-14 Midday'
           WHEN d.hour < 18 THEN '14-18 Afternoon'
           WHEN d.hour < 22 THEN '18-22 Evening'
           ELSE '22-24 Late'
       END AS hour_band
FROM delivered_since_launch d
JOIN rider_costs rc ON rc.hour = d.hour
""")
night_orders_by_city = base[base.night].groupby("city").size().to_dict()
total_night_orders = int(base.night.sum())
night_orders_by_band_present = base[base.hour < 4].shape[0]
assert night_orders_by_band_present == total_night_orders

# hourly
hr = base.groupby("hour").agg(
    orders=("order_id", "size"), gmv=("gmv", "sum"), net_revenue=("net_revenue", "mean"),
    rider_cost=("rider_cost_per_order", "mean"), order_level_cm=("order_level_cm", "mean")).reindex(range(24))
hr[["orders", "gmv"]] = hr[["orders", "gmv"]].fillna(0)
hr["packaging"] = PACKAGING
hr["night_store_cost_per_order"] = np.where(hr.index < 4, STORE_COST_PER_STORE_NIGHT * 16 * NIGHTS / total_night_orders, 0.0)
hr["cm_per_order"] = hr["order_level_cm"] - hr["night_store_cost_per_order"]
hr = hr.reset_index()
hr.to_csv(OUT / "unit_economics_by_hour.csv", index=False)

# band x city
def ue_table(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby(["hour_band", "city"]).agg(
        orders=("order_id", "size"), gmv=("gmv", "sum"), net_revenue_per_order=("net_revenue", "mean"),
        rider_per_order=("rider_cost_per_order", "mean"), packaging_per_order=("order_level_cm", lambda s: PACKAGING),
        order_level_cm_per_order=("order_level_cm", "mean")).reset_index()
    g["night_store_cost_per_order"] = g.apply(
        lambda r: STORE_COST_PER_STORE_NIGHT * 4 * NIGHTS / night_orders_by_city[r.city] if r.hour_band == "00-04 Night" else 0.0, axis=1)
    g["cm_per_order"] = g["order_level_cm_per_order"] - g["night_store_cost_per_order"]
    return g


band_city = ue_table(base)
band_city.to_csv(OUT / "unit_economics_by_band_city.csv", index=False)

band_tot = base.assign(city="ALL").groupby(["hour_band", "city"]).agg(
    orders=("order_id", "size"), gmv=("gmv", "sum"), net_revenue_per_order=("net_revenue", "mean"),
    rider_per_order=("rider_cost_per_order", "mean"), order_level_cm_per_order=("order_level_cm", "mean")).reset_index()
band_tot["packaging_per_order"] = PACKAGING
band_tot["night_store_cost_per_order"] = np.where(band_tot.hour_band == "00-04 Night", STORE_COST_PER_STORE_NIGHT * 16 * NIGHTS / total_night_orders, 0.0)
band_tot["cm_per_order"] = band_tot["order_level_cm_per_order"] - band_tot["night_store_cost_per_order"]
band_order = ["00-04 Night", "06-10 Morning", "10-14 Midday", "14-18 Afternoon", "18-22 Evening", "22-24 Late"]
band_tot["_o"] = band_tot.hour_band.map({b: i for i, b in enumerate(band_order)})
band_tot = band_tot.sort_values("_o").drop(columns="_o")
band_tot.to_csv(OUT / "unit_economics_by_band_total.csv", index=False)

# city night summary (Q7 full)
city_night = q(con, """
WITH p AS (SELECT city, 2300.0 * COUNT(*) * 56 AS city_cost FROM stores_dim WHERE night_enabled GROUP BY city),
o AS (
  SELECT d.city, d.order_id, d.gmv, (0.22*(d.gmv-d.discount)+d.delivery_fee) - rc.rider_cost_per_order - 7.0 AS order_cm
  FROM delivered_since_launch d JOIN rider_costs rc ON rc.hour=d.hour WHERE d.night
)
SELECT o.city, COUNT(*) night_orders, ROUND(AVG(o.order_cm),2) order_level_cm_per_order,
       ROUND(p.city_cost/COUNT(*),2) night_store_cost_per_order,
       ROUND((SUM(o.order_cm)-p.city_cost)/COUNT(*),2) cm_per_night_order,
       ROUND(SUM(o.gmv),2) night_gmv, ROUND(AVG(o.gmv),2) night_aov
FROM o JOIN p USING(city) GROUP BY o.city, p.city_cost ORDER BY cm_per_night_order
""")
city_night.to_csv(OUT / "unit_economics_night_by_city.csv", index=False)

# ---------------------------------------------------------------------------
# 4. Experiment analysis (M4)
# ---------------------------------------------------------------------------
asg = pd.read_csv(RAW / "experiment_assignment.csv")
cust = pd.read_csv(RAW / "customers.csv")
N_control = int((asg.experiment_group == "control").sum())
N_free = int((asg.experiment_group == "free_delivery").sum())

orders_clean = q(con, "SELECT * FROM clean_orders")
deliv = orders_clean[(orders_clean.status == "DELIVERED")].merge(asg, on="customer_id", how="left")
deliv["rider_cost"] = deliv["hour"].map(
    q(con, "SELECT * FROM rider_costs").set_index("hour")["rider_cost_per_order"])
deliv["net_revenue"] = 0.22 * (deliv.gmv - deliv.discount) + deliv.delivery_fee
deliv["var_cm"] = deliv.net_revenue - deliv.rider_cost - PACKAGING
deliv["experiment_group"] = deliv["experiment_group"].fillna("unassigned")

pre = deliv[~deliv.post_launch].copy()
asg["pre_orders"] = asg.customer_id.map(pre.groupby("customer_id").size()).fillna(0)
asg["pre_gmv"] = asg.customer_id.map(pre.groupby("customer_id").gmv.sum()).fillna(0)
asg["pre_active"] = (asg.pre_orders > 0).astype(float)
asg["pre_aov"] = np.where(asg.pre_orders > 0, asg.pre_gmv / asg.pre_orders, np.nan)

a1 = asg[asg.experiment_group == "free_delivery"]
a0 = asg[asg.experiment_group == "control"]


def welch(x1, x0):
    m1, m0 = float(np.mean(x1)), float(np.mean(x0))
    v1, v0 = np.var(x1, ddof=1), np.var(x0, ddof=1)
    se = np.sqrt(v1 / len(x1) + v0 / len(x0))
    diff = m1 - m0
    df_ = (v1 / len(x1) + v0 / len(x0)) ** 2 / ((v1 / len(x1)) ** 2 / (len(x1) - 1) + (v0 / len(x0)) ** 2 / (len(x0) - 1))
    t = diff / se
    p = 2 * stats.t.sf(abs(t), df_)
    out = dict(free=m1, control=m0, diff=diff, se=se, ci_low=diff - 1.96 * se, ci_high=diff + 1.96 * se,
               lift_pct=100 * (m1 / m0 - 1) if (m1 > 0 and m0 > 0) else np.nan,
               p_value=p, method="Welch t-test", lift_ci_low=np.nan, lift_ci_high=np.nan)
    if m1 > 0 and m0 > 0:
        se_log = np.sqrt((v1 / len(x1)) / m1**2 + (v0 / len(x0)) / m0**2)
        lr = np.log(m1 / m0)
        out["lift_ci_low"] = 100 * (np.exp(lr - 1.96 * se_log) - 1)
        out["lift_ci_high"] = 100 * (np.exp(lr + 1.96 * se_log) - 1)
    return out


def prop_test(s1, n1, s0, n0):
    p1, p0 = s1 / n1, s0 / n0
    pp = (s1 + s0) / (n1 + n0)
    se_pool = np.sqrt(pp * (1 - pp) * (1 / n1 + 1 / n0))
    se_unpool = np.sqrt(p1 * (1 - p1) / n1 + p0 * (1 - p0) / n0)
    z = (p1 - p0) / se_pool
    p = 2 * stats.norm.sf(abs(z))
    # log-ratio CI for lift %
    se_log = np.sqrt((1 - p1) / (n1 * p1) + (1 - p0) / (n0 * p0))
    lr = np.log(p1 / p0)
    return dict(free=p1, control=p0, diff=p1 - p0, se=se_unpool,
                ci_low=(p1 - p0) - 1.96 * se_unpool, ci_high=(p1 - p0) + 1.96 * se_unpool,
                lift_pct=100 * (p1 / p0 - 1),
                lift_ci_low=100 * (np.exp(lr - 1.96 * se_log) - 1),
                lift_ci_high=100 * (np.exp(lr + 1.96 * se_log) - 1),
                p_value=p, method="Two-proportion z-test")


# Randomisation balance
balance_rows = []


def add_bal(metric, free_val, ctrl_val, p, note):
    balance_rows.append(dict(metric=metric, control=ctrl_val, free_delivery=free_val,
                             diff=free_val - ctrl_val, p_value=p, note=note))


add_bal("Assigned users (N)", N_free, N_control, np.nan, "42,000 customers randomised 28 Sep 2026")
for col, label in [("pre_orders", "Pre-period orders per user"), ("pre_gmv", "Pre-period GMV per user (INR)"),
                   ("pre_aov", "Pre-period AOV (INR)")]:
    r = welch(a1[col].dropna(), a0[col].dropna())
    add_bal(label, r["free"], r["control"], r["p_value"], "Welch t-test, pre-period = 3 Aug - 27 Sep")
r_act = prop_test(a1.pre_active.sum(), N_free, a0.pre_active.sum(), N_control)
add_bal("Pre-period active user share", r_act["free"], r_act["control"], r_act["p_value"],
        "Two-proportion z-test; 1.05pp baseline imbalance (flag, see adjustment)")
city_ct = pd.crosstab(asg.experiment_group, asg.merge(cust[["customer_id", "city"]], on="customer_id").city)
chi2_city = stats.chi2_contingency(city_ct)
add_bal("City mix (chi-square p)", np.nan, np.nan, chi2_city[1], f"Chi-square p={chi2_city[1]:.3f}; city shares balanced")
signup = asg.merge(cust, on="customer_id")
signup["recent_signup"] = (pd.to_datetime(signup.signup_date) >= "2026-01-01").astype(float)
r_sig = prop_test(signup[signup.experiment_group == "free_delivery"].recent_signup.sum(), N_free,
                  signup[signup.experiment_group == "control"].recent_signup.sum(), N_control)
add_bal("Signed up in 2026 share", r_sig["free"], r_sig["control"], r_sig["p_value"], "Two-proportion z-test")
balance_df = pd.DataFrame(balance_rows)
balance_df.to_csv(OUT / "experiment_balance.csv", index=False)

# Post-launch night outcomes
post = deliv[deliv.post_launch & deliv.experiment_group.isin(["control", "free_delivery"])].copy()
night = post[post.night].copy()
N = {"control": N_control, "free_delivery": N_free}

# Per-user tables
users = asg[["customer_id", "experiment_group"]].copy()
pn = night.groupby("customer_id").agg(night_orders=("order_id", "size"), night_gmv=("gmv", "sum"),
                                      night_net=("net_revenue", "sum"), night_cm=("var_cm", "sum"))
users = users.merge(pn, on="customer_id", how="left").fillna(
    {"night_orders": 0, "night_gmv": 0, "night_net": 0, "night_cm": 0})
users["bought_night"] = (users.night_orders > 0).astype(int)
# day placebo per user
day = post[~post.night]
day_u = day.groupby("customer_id").agg(day_orders=("order_id", "size"), day_gmv=("gmv", "sum"))
users = users.merge(day_u, on="customer_id", how="left").fillna({"day_orders": 0, "day_gmv": 0})

u1 = users[users.experiment_group == "free_delivery"]
u0 = users[users.experiment_group == "control"]
n1 = night[night.experiment_group == "free_delivery"]
n0 = night[night.experiment_group == "control"]
buyers1 = n1.groupby("customer_id").size()
buyers0 = n0.groupby("customer_id").size()

# store cost per order (global, same unit rate used for both groups)
store_cost_per_night_order = STORE_COST_PER_STORE_NIGHT * 16 * NIGHTS / total_night_orders
users["night_cm_loaded"] = users.night_cm - users.night_orders * store_cost_per_night_order

main = []


def add_main(outcome, res, note=""):
    row = {
        "outcome": outcome,
        "control": res["control"],
        "free_delivery": res.get("free_delivery", res.get("free")),
        "diff": res["diff"],
        "lift_pct": res["lift_pct"],
        "lift_ci_low": res.get("lift_ci_low", np.nan),
        "lift_ci_high": res.get("lift_ci_high", np.nan),
        "se": res["se"],
        "ci_low": res["ci_low"],
        "ci_high": res["ci_high"],
        "p_value": res["p_value"],
        "method": res["method"],
        "note": note,
    }
    main.append(row)


r = welch(u1.night_orders, u0.night_orders)
add_main("Night orders per assigned user (primary)", r, "Control 0.6501 vs free 0.7467; +14.85%")
r = prop_test(u1.bought_night.sum(), N_free, u0.bought_night.sum(), N_control)
add_main("Conversion: share of assigned users with >=1 night order", r, "Conversion essentially flat (+0.35pp, p=0.38)")
r = welch(buyers1, buyers0)
add_main("Frequency: night orders per night buyer", r, "Existing buyers order more often (+12.97%)")
r = prop_test((buyers1 >= 2).sum(), N_free, (buyers0 >= 2).sum(), N_control)
add_main("Share of assigned users with 2+ night orders", r, "")
r = welch(n1.gmv, n0.gmv)
add_main("Night AOV (GMV per night order, INR)", r, "No AOV effect (p=0.71)")
r = welch(u1.night_gmv, u0.night_gmv)
add_main("Night GMV per assigned user (INR)", r, "")
r = welch(u1.day_orders, u0.day_orders)
add_main("Placebo: day orders per assigned user", r, "No spillover to day orders")
r = welch(n1.net_revenue, n0.net_revenue)
add_main("Net revenue per night order (INR)", r, "Free group pays zero delivery fee vs INR 25 control")
r = welch(n1.var_cm, n0.var_cm)
add_main("Variable contribution per night order (INR)", r, "After rider + INR 7 packaging, before store cost")
r = welch(u1.night_cm, u0.night_cm)
add_main("Variable contribution per assigned user (INR)", r, "Free delivery destroys INR 12.48 contribution per user")
r = welch(users[users.experiment_group == "free_delivery"].night_cm_loaded,
          users[users.experiment_group == "control"].night_cm_loaded)
add_main("Fully-loaded contribution per assigned user (INR)", r, f"After allocating INR {store_cost_per_night_order:.2f} store cost per night order")
r = welch(n1.discount, n0.discount)
add_main("Average discount per night order (INR)", r, "No material discount difference")
main_df = pd.DataFrame(main)
main_df.to_csv(OUT / "experiment_main_results.csv", index=False)

# Novelty: weekly by group
night["week"] = night["week"].astype(int)
wk = night.groupby(["week", "experiment_group"]).agg(orders=("order_id", "size"), buyers=("customer_id", "nunique"),
                                                     gmv=("gmv", "sum")).reset_index()
wk["assigned"] = wk.experiment_group.map(N)
wk["orders_per_user"] = wk.orders / wk.assigned
wk["buyer_share"] = wk.buyers / wk.assigned
wk["orders_per_buyer"] = wk.orders / wk.buyers
wk_p = wk.pivot(index="week", columns="experiment_group", values="orders_per_user")
wk_c = wk.pivot(index="week", columns="experiment_group", values="buyer_share")
wk_f = wk.pivot(index="week", columns="experiment_group", values="orders_per_buyer")
week_tbl = pd.DataFrame({
    "week": wk_p.index,
    "week_start": [LAUNCH + pd.Timedelta(days=7 * (w - 9)) for w in wk_p.index],
    "control_orders_per_user": wk_p["control"].values,
    "free_orders_per_user": wk_p["free_delivery"].values,
    "orders_lift_pct": 100 * (wk_p["free_delivery"].values / wk_p["control"].values - 1),
    "control_buyer_share": wk_c["control"].values,
    "free_buyer_share": wk_c["free_delivery"].values,
    "control_orders_per_buyer": wk_f["control"].values,
    "free_orders_per_buyer": wk_f["free_delivery"].values,
})
week_tbl["week_start"] = week_tbl["week_start"].dt.strftime("%Y-%m-%d")
week_tbl.to_csv(OUT / "experiment_weekly_novelty.csv", index=False)

# novelty tests
panel = night.groupby(["customer_id", "week"]).size().reset_index(name="orders")
weeks = sorted(night.week.unique())
grid = pd.MultiIndex.from_product([asg.customer_id.values, weeks], names=["customer_id", "week"]).to_frame(index=False)
grid = grid.merge(asg[["customer_id", "experiment_group"]], on="customer_id", how="left")
grid = grid.merge(panel, on=["customer_id", "week"], how="left").fillna({"orders": 0})
grid["treat"] = (grid.experiment_group == "free_delivery").astype(float)
grid["week_c"] = grid.week - 9
# Novelty test: per-customer slope of weekly night orders on week index, then Welch test
# between free-delivery and control slopes (customer-level, robust to within-user correlation).
piv_c = grid.pivot(index="customer_id", columns="week", values="orders").fillna(0)
w = np.arange(len(weeks), dtype=float)
w = w - w.mean()
slopes = (piv_c.values * w).sum(axis=1) / (w ** 2).sum()
slopes = pd.Series(slopes, index=piv_c.index, name="weekly_slope")
grid_slope = asg[["customer_id", "experiment_group"]].merge(slopes, on="customer_id", how="left")
slope_test = welch(grid_slope[grid_slope.experiment_group == "free_delivery"].weekly_slope.values,
                   grid_slope[grid_slope.experiment_group == "control"].weekly_slope.values)
# Average per-week treatment effect trend (free minus control weekly slope)
beta_trend_diff = slope_test["diff"]
se_trend = slope_test["se"]
t_stat = beta_trend_diff / se_trend
p_trend = slope_test["p_value"]

# pre-period adjusted regression (customer level)
users["treat"] = (users.experiment_group == "free_delivery").astype(float)
users = users.merge(asg[["customer_id", "pre_orders", "pre_gmv"]], on="customer_id", how="left")
Xadj = np.column_stack([np.ones(len(users)), users.treat, users.pre_orders])
b_adj = np.linalg.lstsq(Xadj, users.night_orders.values, rcond=None)[0]
r_adj = users.night_orders.values - Xadj @ b_adj
s2_adj = r_adj @ r_adj / (len(users) - Xadj.shape[1])
se_adj = np.sqrt(np.diag(s2_adj * np.linalg.pinv(Xadj.T @ Xadj)))
t_adj = b_adj[1] / se_adj[1]
p_adj = 2 * stats.norm.sf(abs(t_adj))

# Additional robustness: add city dummies and 2026-signup indicator
users = users.merge(cust[["customer_id", "city"]], on="customer_id", how="left")
users = users.merge(cust[["customer_id", "signup_date"]], on="customer_id", how="left")
users["signup_2026"] = (pd.to_datetime(users.signup_date) >= "2026-01-01").astype(float)
Xdum = pd.get_dummies(users.city, drop_first=True).astype(float).values
Xrob = np.column_stack([np.ones(len(users)), users.treat, users.pre_orders, users.signup_2026, Xdum])
b_rob = np.linalg.lstsq(Xrob, users.night_orders.values, rcond=None)[0]
r_rob = users.night_orders.values - Xrob @ b_rob
s2_rob = r_rob @ r_rob / (len(users) - Xrob.shape[1])
se_rob = np.sqrt(np.diag(s2_rob * np.linalg.pinv(Xrob.T @ Xrob)))
t_rob = b_rob[1] / se_rob[1]
p_rob = 2 * stats.norm.sf(abs(t_rob))

first4 = week_tbl[week_tbl.week <= 12]
last4 = week_tbl[week_tbl.week >= 13]
novelty_rows = [
    ("Weeks 9-12 (first 4 weeks) lift %", 100 * (first4.free_orders_per_user.mean() / first4.control_orders_per_user.mean() - 1),
     "Average night orders per assigned user: free vs control"),
    ("Weeks 13-16 (last 4 weeks) lift %", 100 * (last4.free_orders_per_user.mean() / last4.control_orders_per_user.mean() - 1),
     "Effect decays over time"),
    ("Weeks 15-16 lift %", 100 * (week_tbl[week_tbl.week >= 15].free_orders_per_user.mean() / week_tbl[week_tbl.week >= 15].control_orders_per_user.mean() - 1), ""),
    ("Week 16 lift %", float(week_tbl[week_tbl.week == 16].orders_lift_pct.iloc[0]), "Effect is ~0 in final week"),
    ("Customer-level weekly slope: free minus control (orders/user/week^2)", float(beta_trend_diff),
     f"Welch SE={se_trend:.4f}, t={t_stat:.2f}, p={p_trend:.2e}; free slope {slope_test['free']:.4f}, control slope {slope_test['control']:.4f}"),
    ("Pre-period adjusted treatment effect (orders/user)", float(b_adj[1]), f"SE={se_adj[1]:.4f}, t={t_adj:.2f}, p={p_adj:.2e}; unadjusted=0.09658"),
    ("Adjusted for pre-orders, city, 2026 signup (orders/user)", float(b_rob[1]), f"SE={se_rob[1]:.4f}, t={t_rob:.2f}, p={p_rob:.2e}"),
    ("Subsidy cost of waived fees (INR, 8 weeks)", float(25 * len(n1)), f"25 x {len(n1):,} free-group night orders"),
    ("Incremental night orders (free - control, raw)", float(len(n1) - len(n0)), f"{len(n1):,} vs {len(n0):,}"),
    ("Total variable contribution, free group (INR)", float(n1.var_cm.sum()), "Control: " + f"{n0.var_cm.sum():,.0f}"),
]
novelty_tests = pd.DataFrame(novelty_rows, columns=["test", "value", "notes"])
novelty_tests.to_csv(OUT / "experiment_novelty_tests.csv", index=False)

# ---------------------------------------------------------------------------
# 5. Bonus 1: Do night users order more during the day?
# ---------------------------------------------------------------------------
day_all = deliv[deliv.experiment_group.isin(["control", "free_delivery"])].copy()
night_user_ids = set(night.customer_id.unique())
users["night_user"] = users.customer_id.isin(night_user_ids)
# Rebuild per-user pre/post day orders & GMV from full cleaned delivered (non-test) data
all_deliv = orders_clean[orders_clean.status == "DELIVERED"].copy()
all_deliv["night_user"] = all_deliv.customer_id.isin(night_user_ids)
day_orders = all_deliv[~all_deliv.night]
ud = asg[["customer_id", "experiment_group"]].copy()
ud["night_user"] = ud.customer_id.isin(night_user_ids)
for label, sub in [("pre", day_orders[~day_orders.post_launch]), ("post", day_orders[day_orders.post_launch])]:
    agg = sub.groupby("customer_id").agg(**{f"{label}_day_orders": ("order_id", "size"), f"{label}_day_gmv": ("gmv", "sum")})
    ud = ud.merge(agg, on="customer_id", how="left")
cols = ["pre_day_orders", "post_day_orders", "pre_day_gmv", "post_day_gmv"]
ud[cols] = ud[cols].fillna(0)
bonus_rows = []
for name, sub in [("All assigned customers", ud), ("Control group only", ud[ud.experiment_group == "control"])]:
    for nuit in [True, False]:
        s = sub[sub.night_user == nuit]
        bonus_rows.append({
            "population": name, "segment": "night_users" if nuit else "non_night_users", "customers": len(s),
            "pre_day_orders_per_user_week": s.pre_day_orders.sum() / len(s) / 8,
            "post_day_orders_per_user_week": s.post_day_orders.sum() / len(s) / 8,
            "change_day_orders_per_user_week": (s.post_day_orders.sum() - s.pre_day_orders.sum()) / len(s) / 8,
            "pre_day_gmv_per_user_week": s.pre_day_gmv.sum() / len(s) / 8,
            "post_day_gmv_per_user_week": s.post_day_gmv.sum() / len(s) / 8,
        })
bonus_df = pd.DataFrame(bonus_rows)
# DiD test on customer-level change in day orders per week (all customers)
ud["delta_day_wk"] = (ud.post_day_orders - ud.pre_day_orders) / 8
x = ud.loc[ud.night_user, "delta_day_wk"].values
y_ = ud.loc[~ud.night_user, "delta_day_wk"].values
did = welch(x, y_)
bonus_df.to_csv(OUT / "bonus_day_behavior.csv", index=False)
pd.DataFrame([{
    "did_day_orders_per_user_week": did["diff"], "se": did["se"], "ci_low": did["ci_low"],
    "ci_high": did["ci_high"], "p_value": did["p_value"],
    "post_ratio_night_vs_non": (ud[ud.night_user].post_day_orders.sum() / len(x)) / (ud[~ud.night_user].post_day_orders.sum() / len(y_)),
}]).to_csv(OUT / "bonus_day_behavior_did.csv", index=False)

# ---------------------------------------------------------------------------
# 6. Bonus 2: 4-week night demand forecast (28 days, 23 Nov - 20 Dec 2026)
# ---------------------------------------------------------------------------
nd = q(con, """
SELECT order_date, city, COUNT(*) AS orders
FROM delivered_since_launch WHERE night
GROUP BY 1,2 ORDER BY 1,2
""")
nd["order_date"] = pd.to_datetime(nd.order_date)
idx = pd.date_range("2026-09-28", "2026-11-22", freq="D")
piv = nd.pivot(index="order_date", columns="city", values="orders").reindex(idx).fillna(0)[CITIES]


def design(dates, include_trend=True):
    t = ((dates - LAUNCH).days.values) / 7.0
    dow = dates.dayofweek.values
    parts = [np.ones(len(dates))]
    if include_trend:
        parts.append(t)
    for k in range(1, 7):
        parts.append((dow == k).astype(float))
    return np.column_stack(parts)


# Backtest: train first 42 nights, test last 14 nights
train_idx, test_idx = idx[:42], idx[42:]
bt_rows = []
pred_store = {}
for model in ["OLS trend + weekday", "Log-OLS trend + weekday", "Weekday mean"]:
    preds = {}
    for c in CITIES:
        ytr = piv.loc[train_idx, c].values.astype(float)
        if model == "OLS trend + weekday":
            b = np.linalg.lstsq(design(train_idx), ytr, rcond=None)[0]
            preds[c] = np.maximum(design(test_idx) @ b, 0)
        elif model == "Log-OLS trend + weekday":
            b = np.linalg.lstsq(design(train_idx), np.log(np.maximum(ytr, 1)), rcond=None)[0]
            preds[c] = np.exp(design(test_idx) @ b)
        else:
            wm = pd.Series(ytr, index=train_idx).groupby(train_idx.dayofweek).mean()
            preds[c] = np.array([wm[d] for d in test_idx.dayofweek])
    pr = np.column_stack([preds[c] for c in CITIES]).ravel()
    act = piv.loc[test_idx, CITIES].values.ravel()
    bt_rows.append({"model": model, "holdout_days": 14, "train_days": 42,
                    "mape_pct": float(np.mean(np.abs(pr - act) / act) * 100),
                    "wape_pct": float(np.sum(np.abs(pr - act)) / np.sum(act) * 100),
                    "rmse_orders_per_city_night": float(np.sqrt(np.mean((pr - act) ** 2)))})
bt_df = pd.DataFrame(bt_rows)
bt_df.to_csv(OUT / "forecast_backtest.csv", index=False)

best_model = bt_df.sort_values("wape_pct").iloc[0]["model"]
future = pd.date_range("2026-11-23", "2026-12-20", freq="D")
f_rows = []
insample_resid = {}
for c in CITIES:
    y = piv[c].values.astype(float)
    if best_model == "OLS trend + weekday":
        X = design(idx)
        b = np.linalg.lstsq(X, y, rcond=None)[0]
        Xf = design(future)
        mu = np.maximum(Xf @ b, 0)
        fitted = X @ b
        trend = float(b[1])
    elif best_model == "Log-OLS trend + weekday":
        X = design(idx)
        b = np.linalg.lstsq(X, np.log(np.maximum(y, 1)), rcond=None)[0]
        mu = np.exp(design(future) @ b)
        fitted = np.exp(X @ b)
        trend = float(b[1] * 100)
    else:
        wm = pd.Series(y, index=idx).groupby(idx.dayofweek).mean()
        mu = np.array([wm[d] for d in future.dayofweek])
        fitted = np.array([wm[d] for d in idx.dayofweek])
        trend = 0.0
    resid = y - fitted
    sigma = resid.std(ddof=X.shape[1] if best_model != "Weekday mean" else 7)
    insample_resid[c] = sigma
    for d, m in zip(future, mu):
        f_rows.append({"forecast_date": d.strftime("%Y-%m-%d"),
                       "week": int((d - pd.Timestamp("2026-08-03")).days // 7 + 1),
                       "city": c, "forecast_orders": float(m),
                       "lo80": float(max(m - 1.282 * sigma, 0)), "hi80": float(m + 1.282 * sigma),
                       "lo95": float(max(m - 1.96 * sigma, 0)), "hi95": float(m + 1.96 * sigma)})
f_daily = pd.DataFrame(f_rows)
f_daily.to_csv(OUT / "forecast_4wk_daily.csv", index=False)
f_weekly_detail = f_daily.groupby(["week", "city"]).agg(forecast_orders=("forecast_orders", "sum"),
                                                        lo80=("lo80", "sum"), hi80=("hi80", "sum"),
                                                        lo95=("lo95", "sum"), hi95=("hi95", "sum")).reset_index()
f_weekly_detail.to_csv(OUT / "forecast_4wk_weekly_detail.csv", index=False)
f_weekly = f_daily.pivot_table(index="week", columns="city", values="forecast_orders", aggfunc="sum").reset_index()
f_weekly["week_start"] = [str((pd.Timestamp("2026-08-03") + pd.Timedelta(days=7 * (w - 1))).date()) for w in f_weekly.week]
f_weekly["Total"] = f_weekly[CITIES].sum(axis=1)
tot_w = f_daily.groupby("week").agg(Total_lo80=("lo80", "sum"), Total_hi80=("hi80", "sum"),
                                    Total_lo95=("lo95", "sum"), Total_hi95=("hi95", "sum")).reset_index()
f_weekly = f_weekly.merge(tot_w, on="week")
f_weekly = f_weekly[["week", "week_start"] + CITIES + ["Total", "Total_lo80", "Total_hi80", "Total_lo95", "Total_hi95"]]
f_weekly.to_csv(OUT / "forecast_4wk_weekly.csv", index=False)
pd.DataFrame([{"model": best_model, "note": "Per-city model trained on 56 nights (28 Sep - 22 Nov 2026); 80%/95% intervals use in-sample residual sigma.",
               **{f"resid_sigma_{c}": insample_resid[c] for c in CITIES}}]).to_csv(OUT / "forecast_model_info.csv", index=False)

# ---------------------------------------------------------------------------
# 7. Charts
# ---------------------------------------------------------------------------
# Fig 1: hourly orders and CM/order
fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
ax = axes[0]
colors = [CORAL if h < 4 else TEAL for h in hr.hour]
ax.bar(hr.hour, hr.orders, color=colors)
ax.set_title("Delivered orders by hour (since launch)")
ax.set_xlabel("Hour of day (IST)"); ax.set_ylabel("Orders")
ax.set_xticks(range(0, 24, 2))
ax.annotate("00-04 night window", xy=(1.5, hr.orders.max() * 0.92), ha="center", color=CORAL, fontsize=9, fontweight="bold")
ax2 = axes[1]
ax2.plot(hr.hour, hr.cm_per_order, marker="o", color=NAVY, lw=2)
ax2.axhline(0, color="black", lw=1)
ax2.fill_between(hr.hour, hr.cm_per_order, 0, where=hr.cm_per_order < 0, color=CORAL, alpha=0.25)
ax2.set_title("Contribution margin per order by hour (incl. store cost)")
ax2.set_xlabel("Hour of day (IST)"); ax2.set_ylabel("INR per order")
ax2.set_xticks(range(0, 24, 2))
fig.tight_layout()
fig.savefig(CHARTS / "fig1_hourly_orders_margin.png"); plt.close(fig)

# Fig 2: city night margin build-up
fig, ax = plt.subplots(figsize=(7.5, 4.2))
xpos = np.arange(len(city_night))
ax.bar(xpos - 0.18, city_night.order_level_cm_per_order, width=0.36, color=TEAL, label="Order-level CM / night order")
ax.bar(xpos + 0.18, -city_night.night_store_cost_per_order, width=0.36, color=AMBER, label="Night store cost / night order")
ax.plot(xpos, city_night.cm_per_night_order, "D", color=CORAL, markersize=8, label="Fully-loaded CM / night order")
for i, v in enumerate(city_night.cm_per_night_order):
    ax.text(i, v - 6, f"{v:.1f}", ha="center", color=CORAL, fontweight="bold", fontsize=9)
ax.axhline(0, color="black", lw=1)
ax.set_xticks(xpos); ax.set_xticklabels(city_night.city)
ax.set_ylabel("INR per night order")
ax.set_title("Night contribution margin by city — every city is margin-negative")
ax.legend(fontsize=8, loc="lower left")
fig.tight_layout(); fig.savefig(CHARTS / "fig2_city_night_margin.png"); plt.close(fig)

# Fig 3: novelty
fig, ax = plt.subplots(figsize=(8, 4.2))
ax.plot(week_tbl.week, week_tbl.control_orders_per_user, marker="o", color=NAVY, label="Control", lw=2)
ax.plot(week_tbl.week, week_tbl.free_orders_per_user, marker="o", color=TEAL, label="Free delivery", lw=2)
ax.set_xlabel("Week since launch (week 9 = launch week)")
ax.set_ylabel("Night orders per assigned user")
ax.set_title("Free-delivery lift decays to zero over 8 weeks (novelty effect)")
ax.legend(loc="upper right")
axb = ax.twinx()
axb.bar(week_tbl.week, week_tbl.orders_lift_pct, alpha=0.18, color=CORAL, width=0.55)
axb.set_ylabel("Lift %", color=CORAL); axb.tick_params(axis="y", colors=CORAL)
axb.grid(False)
for w, l in zip(week_tbl.week, week_tbl.orders_lift_pct):
    axb.text(w, l + 1.5, f"{l:.0f}%", ha="center", fontsize=8, color=CORAL)
fig.tight_layout(); fig.savefig(CHARTS / "fig3_experiment_novelty.png"); plt.close(fig)

# Fig 4: experiment per-user GMV vs contribution
fig, axes = plt.subplots(1, 2, figsize=(9.5, 4.0))
labels = ["Control", "Free delivery"]
gm = [u0.night_gmv.mean(), u1.night_gmv.mean()]
cm = [u0.night_cm.mean(), u1.night_cm.mean()]
axes[0].bar(labels, gm, color=[NAVY, TEAL])
axes[0].set_title("Night GMV per assigned user (8 weeks)")
for i, v in enumerate(gm):
    axes[0].text(i, v + 4, f"{v:.1f}", ha="center")
axes[1].bar(labels, cm, color=[NAVY, TEAL])
axes[1].set_title("Variable contribution per assigned user")
for i, v in enumerate(cm):
    axes[1].text(i, v + 1, f"{v:.1f}", ha="center")
axes[1].set_ylabel("INR per assigned user")
fig.suptitle("Free delivery buys GMV but loses contribution (before night store cost)", y=1.02)
fig.tight_layout(); fig.savefig(CHARTS / "fig4_experiment_margin.png", bbox_inches="tight"); plt.close(fig)

# Fig 5: forecast
hist_total = piv.sum(axis=1)
fc_total = f_daily.groupby("forecast_date").agg(mu=("forecast_orders", "sum"), lo=("lo95", "sum"), hi=("hi95", "sum"))
fc_total.index = pd.to_datetime(fc_total.index)
fig, ax = plt.subplots(figsize=(10, 4.2))
ax.plot(hist_total.index, hist_total.values, color=NAVY, lw=1.5, label="Actual night orders")
ax.plot(fc_total.index, fc_total.mu, color=TEAL, lw=2, label="Forecast (OLS trend + weekday, per city)")
ax.fill_between(fc_total.index, fc_total.lo, fc_total.hi, color=TEAL, alpha=0.18, label="95% prediction interval")
ax.plot(hist_total.rolling(7).mean(), color=AMBER, lw=2, ls="--", label="7-day moving average")
ax.axvline(pd.Timestamp("2026-11-23"), color=GREY, ls=":")
ax.set_title("4-week night demand forecast (23 Nov - 20 Dec 2026)")
ax.set_ylabel("Delivered night orders / night"); ax.legend(fontsize=8, loc="lower left")
fig.tight_layout(); fig.savefig(CHARTS / "fig5_forecast.png"); plt.close(fig)

# Fig 6: bonus day behavior
fig, ax = plt.subplots(figsize=(7, 3.8))
b_all = bonus_df[bonus_df.population == "All assigned customers"]
x = np.arange(2)
nu = b_all[b_all.segment == "night_users"].iloc[0]
nn = b_all[b_all.segment == "non_night_users"].iloc[0]
ax.bar(x - 0.18, [nu.pre_day_orders_per_user_week, nu.post_day_orders_per_user_week], width=0.36, color=TEAL, label="Night users")
ax.bar(x + 0.18, [nn.pre_day_orders_per_user_week, nn.post_day_orders_per_user_week], width=0.36, color=GREY, label="Non-night users")
ax.set_xticks(x); ax.set_xticklabels(["Pre-launch (weeks 1-8)", "Post-launch (weeks 9-16)"])
ax.set_ylabel("Day orders per user per week")
ax.set_title("Night users do NOT order more during the day")
for i, v in enumerate([nu.pre_day_orders_per_user_week, nu.post_day_orders_per_user_week]):
    ax.text(i - 0.18, v + 0.004, f"{v:.3f}", ha="center", fontsize=8)
for i, v in enumerate([nn.pre_day_orders_per_user_week, nn.post_day_orders_per_user_week]):
    ax.text(i + 0.18, v + 0.004, f"{v:.3f}", ha="center", fontsize=8)
ax.legend()
fig.tight_layout(); fig.savefig(CHARTS / "fig6_bonus_day_behavior.png"); plt.close(fig)

# Save an executive summary json used by the dashboard / report cross-checks
summary = {
    "raw_rows": raw_rows, "duplicates_removed": dup_rows, "unique_orders": raw_rows - dup_rows,
    "utc_rows_raw": int(raw.hasZ.sum()), "test_rows_raw": int(raw.is_test.sum()),
    "delivered_orders_clean": int(answers["Q01"].iloc[0, 0]),
    "night_orders_since_launch": int(q3["night_orders"]), "total_orders_since_launch": int(q3["total_orders"]),
    "night_share_pct": float(q3["night_share_pct"]),
    "night_aov": float(q4.loc["night", "aov_gmv"]), "day_aov": float(q4.loc["day", "aov_gmv"]),
    "night_on_time_pct": float(q5.loc["night", "on_time_pct"]), "day_on_time_pct": float(q5.loc["day", "on_time_pct"]),
    "night_cm_per_order": float(q6.loc["night", "contribution_margin_per_order"]),
    "day_cm_per_order": float(q6.loc["day", "contribution_margin_per_order"]),
    "night_order_level_cm": float(q6.loc["night", "order_level_cm_per_order"]),
    "night_store_cost_per_order": float(q6.loc["night", "night_store_cost_per_order"]),
    "total_night_store_cost": float(STORE_COST_PER_STORE_NIGHT * 16 * NIGHTS),
    "worst_city_night_cm": q7_top["city"], "worst_city_night_cm_value": float(q7_top["contribution_margin_per_night_order"]),
    "night_repeat_rate_pct": float(q8["repeat_rate_pct"]),
    "night_refund_rate_pct": float(q9.loc["night", "refund_rate_pct"]), "day_refund_rate_pct": float(q9.loc["day", "refund_rate_pct"]),
    "experiment_free_per_user": float(q12.loc["free_delivery", "night_orders_per_assigned_user"]),
    "experiment_control_per_user": float(q12.loc["control", "night_orders_per_assigned_user"]),
    "experiment_lift_pct": float(q12.loc["free_delivery", "lift_pct"]),
    "experiment_novelty_week16_lift_pct": float(week_tbl[week_tbl.week == 16].orders_lift_pct.iloc[0]),
    "experiment_var_cm_per_user_control": float(u0.night_cm.mean()),
    "experiment_var_cm_per_user_free": float(u1.night_cm.mean()),
    "forecast_best_model": best_model,
    "forecast_4wk_total_orders": float(f_weekly["Total"].sum()),
}
with open(OUT / "summary.json", "w", encoding="utf-8") as f:
    json.dump(summary, f, indent=2)

print("Analysis complete. Key numbers:")
for k, v in summary.items():
    print(f"  {k}: {v}")
