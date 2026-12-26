"""Build the no-login static mirror of the Streamlit dashboard (GitHub Pages).

The full Streamlit app in dashboard/app.py remains the canonical source. This
script exports the same cleaned order rows plus all lookup tables into one
gzip-compressed JSON file, so site/index.html can reproduce the filters,
KPIs, charts, drill-down and Ask-the-data tab instantly in any browser.

Run after analysis/run_analysis.py:
    python analysis/build_static_dashboard.py
"""
from __future__ import annotations

import gzip
import json
import math
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "outputs"
SITE = ROOT / "site"
BANDS = ["00-04 Night", "06-10 Morning", "10-14 Midday", "14-18 Afternoon", "18-22 Evening", "22-24 Late"]
GROUPS = ["control", "free_delivery"]


def json_safe(obj):
    if isinstance(obj, dict):
        return {k: json_safe(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [json_safe(v) for v in obj]
    if isinstance(obj, float) and (math.isnan(obj) or math.isinf(obj)):
        return None
    if hasattr(obj, "item"):
        return json_safe(obj.item())
    return obj


def records(df: pd.DataFrame) -> list[dict]:
    return json_safe(df.to_dict(orient="records"))


def main() -> None:
    SITE.mkdir(exist_ok=True)
    df = pd.read_parquet(ROOT / "data" / "delivered_dashboard.parquet")
    stores = pd.read_csv(ROOT / "stores.csv")
    stores["night_enabled"] = stores["night_enabled"].astype(str).str.lower().eq("true")

    cities = sorted(df["city"].unique().tolist())
    store_ids = sorted(stores["store_id"].unique().tolist())
    cust_ids = sorted(df["customer_id"].unique().tolist())
    c2i = {c: i for i, c in enumerate(cities)}
    s2i = {s: i for i, s in enumerate(store_ids)}
    b2i = {b: i for i, b in enumerate(BANDS)}
    g2i = {g: i for i, g in enumerate(GROUPS)}
    cu2i = {c: i for i, c in enumerate(cust_ids)}

    rows: list[list] = []
    for r in df.itertuples(index=False):
        ts = int(r.ts_ist.value // 1_000_000_000)  # naive IST wall-clock as epoch seconds
        promo = "" if pd.isna(r.promo_code) else str(r.promo_code)
        delivered = None if pd.isna(r.delivered_minutes) else float(r.delivered_minutes)
        rows.append([
            r.order_id, cu2i[r.customer_id], c2i[r.city], s2i[r.store_id], ts,
            int(r.week), int(r.hour), b2i[r.hour_band], 1 if r.night else 0,
            1 if r.post_launch else 0, g2i[r.experiment_group],
            round(float(r.gmv), 2), round(float(r.discount), 2),
            round(float(r.delivery_fee), 2), promo, int(r.promised_minutes),
            delivered, round(float(r.refund_gmv), 2),
            round(float(r.rider_cost_per_order), 2),
            round(float(r.net_revenue), 4), round(float(r.order_level_cm), 4),
        ])

    # Assigned users by city / experiment group for novelty + live slices.
    asg = pd.read_csv(ROOT / "experiment_assignment.csv")
    cust = pd.read_csv(ROOT / "customers.csv")[["customer_id", "city"]]
    asg = asg.merge(cust, on="customer_id", how="left")
    assigned = {
        city: {g: int(((asg.city == city) & (asg.experiment_group == g)).sum()) for g in GROUPS}
        for city in cities
    }

    exp_main = pd.read_csv(OUT / "experiment_main_results.csv")
    exp_main = exp_main.where(pd.notna(exp_main), None)

    meta = {
        "cities": cities,
        "stores": [
            {"store_id": s.store_id, "city": s.city, "night_enabled": bool(s.night_enabled)}
            for s in stores.itertuples(index=False)
        ],
        "bands": BANDS,
        "groups": GROUPS,
        "customers": cust_ids,
        "assigned": assigned,
        "answers": {
            "q02": records(pd.read_csv(OUT / "answers" / "q02.csv")),
            "q04": records(pd.read_csv(OUT / "answers" / "q04.csv")),
            "q05": records(pd.read_csv(OUT / "answers" / "q05.csv")),
            "q06": records(pd.read_csv(OUT / "answers" / "q06.csv")),
            "q07": records(pd.read_csv(OUT / "answers" / "q07.csv")),
            "q09": records(pd.read_csv(OUT / "answers" / "q09.csv")),
        },
        "experiment_main": records(exp_main),
        "experiment_balance": records(pd.read_csv(OUT / "experiment_balance.csv")),
        "experiment_novelty_tests": records(pd.read_csv(OUT / "experiment_novelty_tests.csv")),
        "forecast_weekly": records(pd.read_csv(OUT / "forecast_4wk_weekly.csv")),
    }

    payload = json.dumps({"meta": meta, "rows": rows}, separators=(",", ":")).encode("utf-8")
    gz = gzip.compress(payload, compresslevel=9)
    dest = SITE / "dashboard_data.json.gz"
    dest.write_bytes(gz)
    print(f"rows={len(rows):,} json={len(payload)/1e6:.2f} MB gz={len(gz)/1e6:.2f} MB -> {dest}")


if __name__ == "__main__":
    main()
