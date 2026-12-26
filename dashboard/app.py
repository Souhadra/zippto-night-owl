"""
Zippto Night Owl — Streamlit dashboard
Run locally:  streamlit run dashboard/app.py
Requires:     data/delivered_dashboard.parquet (produced by analysis/run_analysis.py)
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT / "data" / "delivered_dashboard.parquet"
OUT = ROOT / "outputs"
ASSIGN_FILE = ROOT / "experiment_assignment.csv"
CUSTOMERS_FILE = ROOT / "customers.csv"
STORES_FILE = ROOT / "stores.csv"

NAVY, TEAL, CORAL, AMBER, GREY = "#1f3a5f", "#178f8f", "#d1495b", "#e09f3e", "#8d99ae"
NIGHT_COST_STORE = 2300.0
BAND_ORDER = ["00-04 Night", "06-10 Morning", "10-14 Midday", "14-18 Afternoon", "18-22 Evening", "22-24 Late"]

st.set_page_config(page_title="Zippto Night Owl Dashboard", page_icon="🌙", layout="wide")


@st.cache_data(show_spinner=False)
def load_data():
    df = pd.read_parquet(DATA_FILE)
    df["ts_ist"] = pd.to_datetime(df["ts_ist"])
    stores = pd.read_csv(STORES_FILE)
    return df, stores


@st.cache_data(show_spinner=False)
def load_meta():
    summary = json.loads((OUT / "summary.json").read_text(encoding="utf-8"))
    answers = pd.read_csv(OUT / "answer_table.csv")
    return summary, answers


@st.cache_data(show_spinner=False)
def load_csv(name: str) -> pd.DataFrame:
    return pd.read_csv(OUT / name)


def inr(x: float, dec: int = 0) -> str:
    return f"₹{x:,.{dec}f}"


def pct(x: float, dec: int = 1) -> str:
    return f"{x:.{dec}f}%"


df, stores = load_data()
summary, answer_table = load_meta()
stores["night_enabled"] = stores["night_enabled"].astype(str).str.lower().eq("true")
night_stores_by_city = stores[stores.night_enabled].groupby("city").size().to_dict()
night_stores_by_city = {c: int(night_stores_by_city.get(c, 0)) for c in df.city.unique()}

# ---------------------------------------------------------------------------
# Filters
# ---------------------------------------------------------------------------
st.sidebar.title("🌙 Night Owl filters")
st.sidebar.caption("Delivered, cleaned orders (317k, 16 weeks). Night = 00:00–04:00 IST. Launch = week 9 (28 Sep 2026).")

all_cities = sorted(df.city.unique())
sel_cities = st.sidebar.multiselect("City", all_cities, default=all_cities)
sel_weeks = st.sidebar.slider("Week range (week 1 = 3 Aug 2026)", 1, 16, (9, 16))
sel_bands = st.sidebar.multiselect("Hour band", BAND_ORDER, default=BAND_ORDER)
sel_groups = st.sidebar.multiselect("Experiment group", ["control", "free_delivery"], default=["control", "free_delivery"])
include_store_cost = st.sidebar.checkbox("Allocate night store cost (₹2,300 / store-night)", value=True)
st.sidebar.markdown("---")
st.sidebar.markdown(
    "**Definitions**\n\n"
    "- **Night** = 00:00–03:59 IST; day = everything else.\n"
    "- **GMV** = gross order value; **Net GMV** = GMV + linked refund rows.\n"
    "- **Net revenue** = 22% × (GMV − discount) + delivery fee.\n"
    "- **CM / order** = net revenue − rider cost (by hour) − ₹7 packaging − night store cost.\n"
    "- **Store cost** = ₹2,300 × night-enabled stores × nights in scope, spread over night orders in scope."
)

if not sel_cities or not sel_bands or not sel_groups:
    st.warning("Select at least one city, hour band and experiment group.")
    st.stop()

wlo, whi = sel_weeks
f = df[
    df.city.isin(sel_cities)
    & df.week.between(wlo, whi)
    & df.hour_band.isin(sel_bands)
    & df.experiment_group.isin(sel_groups)
].copy()

# Nights of operation in scope: launch weeks 9-16 only (7 nights each)
launch_weeks_in_scope = [w for w in range(wlo, whi + 1) if w >= 9]
nights_in_scope = 7 * len(launch_weeks_in_scope)

# Store-cost allocation in the city/week scope, independent of the experiment-group filter.
scope_cw = df[df.city.isin(sel_cities) & df.week.between(wlo, whi)]
cost_per_night_city: dict[str, float] = {}
for c in sel_cities:
    n_stores = night_stores_by_city.get(c, 0)
    night_orders_city = int(((scope_cw.city == c) & scope_cw.night).sum())
    if nights_in_scope > 0 and n_stores > 0 and night_orders_city > 0:
        cost_per_night_city[c] = NIGHT_COST_STORE * n_stores * nights_in_scope / night_orders_city
    else:
        cost_per_night_city[c] = 0.0

f["alloc_store_cost"] = np.where(f.night, f.city.map(cost_per_night_city), 0.0)
if not include_store_cost:
    f["alloc_store_cost"] = 0.0
f["cm_alloc"] = f.order_level_cm - f.alloc_store_cost

# ---------------------------------------------------------------------------
# Header + KPIs
# ---------------------------------------------------------------------------
st.title("Zippto Night Owl — are late-night orders making or losing money?")
st.caption("Data Analyst (Gen AI) · BuildZippto Night Owl · cleaned delivered orders, IST timestamps, deduplicated, test orders removed")
st.markdown(
    f"**View:** {', '.join(sel_cities)} · weeks {wlo}–{whi} · {', '.join(sel_bands)} · "
    f"{', '.join('All groups' if len(sel_groups) == 2 else sel_groups)}"
)

if len(f) == 0:
    st.warning("No orders match the current filters.")
    st.stop()

n_orders = len(f)
gross_gmv = f.gmv.sum()
refunds = f.refund_gmv.sum()
net_gmv = gross_gmv + refunds
aov = f.gmv.mean()
cm_order = f.cm_alloc.mean()
on_time = (f.delivered_minutes <= f.promised_minutes).mean() * 100
night_share = f.night.mean() * 100
cust_counts = f.groupby("customer_id").size()
repeat_rate = (cust_counts >= 2).mean() * 100 if len(cust_counts) else np.nan
n_customers = f.customer_id.nunique()

k1, k2, k3, k4 = st.columns(4)
k1.metric("Orders", f"{n_orders:,}")
k2.metric("Gross GMV", inr(gross_gmv))
k3.metric("Net GMV (after refunds)", inr(net_gmv), delta=f"{inr(refunds)} refunds", delta_color="off")
k4.metric("AOV (GMV)", inr(aov, 2))
k5, k6, k7, k8 = st.columns(4)
k5.metric("CM / order", inr(cm_order, 2), delta="incl. night store cost" if include_store_cost else "before store cost", delta_color="off")
k6.metric("Repeat rate (≥2 orders in view)", pct(repeat_rate), delta=f"{n_customers:,} customers", delta_color="off")
k7.metric("On-time %", pct(on_time), delta="delivered ≤ promised", delta_color="off")
k8.metric("Night order share", pct(night_share), delta=f"{int(f.night.sum()):,} night orders", delta_color="off")

st.caption(
    f"Store-cost allocation in view: ₹{NIGHT_COST_STORE:,.0f} × {sum(night_stores_by_city[c] for c in sel_cities)} night-enabled stores × {nights_in_scope} nights "
    f"= ₹{NIGHT_COST_STORE * sum(night_stores_by_city[c] for c in sel_cities) * nights_in_scope:,.0f}. "
    "Repeat rate is computed within the current view (a customer needs ≥2 orders inside the filtered slice)."
)

tabs = st.tabs(["📊 Overview", "💸 Unit economics", "🧪 Experiment", "🔎 Drill-down", "💬 Ask the data"])

# ---------------------------------------------------------------------------
# Overview tab
# ---------------------------------------------------------------------------
with tabs[0]:
    c1, c2 = st.columns((1.05, 1))
    with c1:
        by_hour = f.groupby("hour").agg(orders=("order_id", "size"), cm=("cm_alloc", "mean")).reindex(range(24)).fillna({"orders": 0})
        by_hour["cm"] = by_hour["cm"].where(by_hour["orders"] > 0)
        fig = go.Figure()
        fig.add_bar(x=by_hour.index, y=by_hour.orders, marker_color=[CORAL if h < 4 else TEAL for h in by_hour.index], name="Orders")
        fig.update_layout(title="Orders by hour of day (IST)", xaxis_title="Hour", yaxis_title="Orders", xaxis=dict(dtick=2))
        st.plotly_chart(fig, width="stretch")
    with c2:
        by_hour_cm = by_hour.dropna(subset=["cm"])
        fig = px.line(by_hour_cm.reset_index(), x="hour", y="cm", markers=True, title="Contribution margin per order by hour (incl. store cost)")
        fig.add_hline(y=0, line_color="black", line_width=1)
        fig.update_traces(line_color=NAVY)
        fig.update_layout(xaxis_title="Hour of day (IST)", yaxis_title="INR per order", xaxis=dict(dtick=2))
        st.plotly_chart(fig, width="stretch")

    c3, c4 = st.columns(2)
    with c3:
        wk = f.groupby("week").agg(orders=("order_id", "size"), gmv=("gmv", "sum"), cm=("cm_alloc", "mean")).reset_index()
        fig = go.Figure()
        fig.add_bar(x=wk.week, y=wk.orders, name="Orders", marker_color=TEAL, opacity=0.55, yaxis="y")
        fig.add_trace(go.Scatter(x=wk.week, y=wk.cm, name="CM / order", mode="lines+markers", line=dict(color=CORAL, width=2.5), yaxis="y2"))
        fig.update_layout(title="Weekly orders and CM per order", xaxis_title="Week", yaxis_title="Orders",
                          yaxis2=dict(title="INR per order", overlaying="y", side="right", showgrid=False),
                          legend=dict(orientation="h", y=1.1))
        st.plotly_chart(fig, width="stretch")
    with c4:
        cc = f.groupby("city").agg(orders=("order_id", "size"), gmv=("gmv", "sum"), cm=("cm_alloc", "mean")).reset_index()
        fig = px.bar(cc, x="city", y="cm", color="city", text_auto=".1f", title="CM per order by city (current filters)")
        fig.add_hline(y=0, line_color="black", line_width=1)
        fig.update_layout(showlegend=False, xaxis_title="", yaxis_title="INR per order")
        st.plotly_chart(fig, width="stretch")

    c5, c6 = st.columns(2)
    with c5:
        sn = f[f.night].groupby("week").agg(night_orders=("order_id", "size"), cm=("cm_alloc", "mean")).reset_index()
        fig = px.bar(sn, x="week", y="night_orders", title="Night orders by week", color_discrete_sequence=[CORAL])
        fig.update_layout(xaxis_title="Week", yaxis_title="Night orders")
        st.plotly_chart(fig, width="stretch")
    with c6:
        if len(sel_groups) > 1:
            wg = f[f.post_launch].groupby(["week", "experiment_group"]).agg(orders=("order_id", "size")).reset_index()
            fig = px.line(wg, x="week", y="orders", color="experiment_group", markers=True,
                          title="Orders by week and experiment group", color_discrete_map={"control": NAVY, "free_delivery": TEAL})
            fig.update_layout(xaxis_title="Week", yaxis_title="Orders")
            st.plotly_chart(fig, width="stretch")
        else:
            ct = f.groupby("hour_band").agg(orders=("order_id", "size"), cm=("cm_alloc", "mean")).reindex(BAND_ORDER).reset_index()
            fig = px.bar(ct, x="hour_band", y="orders", title="Orders by hour band", color_discrete_sequence=[TEAL])
            fig.update_layout(xaxis_title="", yaxis_title="Orders")
            st.plotly_chart(fig, width="stretch")

# ---------------------------------------------------------------------------
# Unit economics tab
# ---------------------------------------------------------------------------
with tabs[1]:
    st.subheader("Contribution margin build-up")
    st.latex(r"\text{CM per order} = 0.22\,(\text{GMV}-\text{discount}) + \text{delivery fee} - \text{rider cost} - ₹7 - \text{allocated night store cost}")
    g = f.groupby(["hour_band", "city"]).agg(
        orders=("order_id", "size"),
        gmv=("gmv", "sum"),
        net_revenue_per_order=("net_revenue", "mean"),
        rider_per_order=("rider_cost_per_order", "mean"),
        order_level_cm_per_order=("order_level_cm", "mean"),
        store_cost_per_order=("alloc_store_cost", "mean"),
        cm_per_order=("cm_alloc", "mean"),
        on_time_pct=("delivered_minutes", lambda s: np.nan),
    ).reset_index()
    # on-time separately (avoid lambda confusion)
    ot = f.assign(ot=(f.delivered_minutes <= f.promised_minutes).astype(float)).groupby(["hour_band", "city"]).ot.mean().reset_index(name="on_time_pct")
    g = g.drop(columns="on_time_pct").merge(ot, on=["hour_band", "city"])
    g["packaging_per_order"] = 7.0
    g["hour_band"] = pd.Categorical(g.hour_band, BAND_ORDER, ordered=True)
    g = g.sort_values(["hour_band", "city"])
    display = g[["hour_band", "city", "orders", "gmv", "net_revenue_per_order", "rider_per_order", "packaging_per_order",
                 "order_level_cm_per_order", "store_cost_per_order", "cm_per_order", "on_time_pct"]].copy()
    st.dataframe(
        display.style.format({
            "orders": "{:,.0f}", "gmv": "₹{:,.0f}", "net_revenue_per_order": "₹{:.2f}", "rider_per_order": "₹{:.2f}",
            "packaging_per_order": "₹{:.2f}", "order_level_cm_per_order": "₹{:.2f}", "store_cost_per_order": "₹{:.2f}",
            "cm_per_order": "₹{:.2f}", "on_time_pct": "{:.1%}",
        }),
        width="stretch", hide_index=True, height=430,
    )

    st.subheader("Are night orders margin-positive?")
    night_f = f[f.night]
    if len(night_f):
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Night order-level CM / order", inr(night_f.order_level_cm.mean(), 2), delta="before store cost", delta_color="off")
        col2.metric("Night store cost / night order (view)", inr(night_f.alloc_store_cost.mean(), 2))
        col3.metric("Night CM / order", inr(night_f.cm_alloc.mean(), 2))
        col4.metric("Night total CM in view", inr(night_f.cm_alloc.sum()))
        cn = night_f.groupby("city").agg(
            night_orders=("order_id", "size"), order_level_cm=("order_level_cm", "mean"),
            store_cost=("alloc_store_cost", "mean"), cm_per_order=("cm_alloc", "mean")
        ).reset_index().sort_values("cm_per_order")
        fig = go.Figure()
        fig.add_bar(x=cn.city, y=cn.order_level_cm, name="Order-level CM / order", marker_color=TEAL)
        fig.add_bar(x=cn.city, y=-cn.store_cost, name="− Night store cost / order", marker_color=AMBER)
        fig.add_scatter(x=cn.city, y=cn.cm_per_order, name="Fully-loaded CM / order", mode="markers+lines",
                        marker=dict(color=CORAL, size=10), line=dict(color=CORAL, dash="dot"))
        fig.add_hline(y=0, line_color="black", line_width=1)
        fig.update_layout(barmode="relative", title="Night margin by city — order-level CM vs store cost",
                          yaxis_title="INR per night order", legend=dict(orientation="h", y=1.12))
        st.plotly_chart(fig, width="stretch")
    else:
        st.info("No night orders in the current filter (night = 00:00–04:00 IST).")

    st.subheader("Hourly unit economics")
    hr = f.groupby("hour").agg(
        orders=("order_id", "size"), net_revenue=("net_revenue", "mean"), rider=("rider_cost_per_order", "mean"),
        order_level_cm=("order_level_cm", "mean"), store_cost=("alloc_store_cost", "mean"), cm=("cm_alloc", "mean")
    ).reindex(range(24)).reset_index()
    st.dataframe(hr.style.format({"orders": "{:,.0f}", "net_revenue": "₹{:.2f}", "rider": "₹{:.2f}",
                                  "order_level_cm": "₹{:.2f}", "store_cost": "₹{:.2f}", "cm": "₹{:.2f}"}, na_rep="—"),
                 width="stretch", hide_index=True)

# ---------------------------------------------------------------------------
# Experiment tab
# ---------------------------------------------------------------------------
with tabs[2]:
    st.subheader("Free-delivery experiment: readout")
    st.caption("Randomised at customer level on 28 Sep 2026 (free delivery waives the night delivery fee, ₹25 in control). "
               "Official readout uses all cleaned delivered orders since launch; novelty chart below responds to city/week filters.")
    main_res = load_csv("experiment_main_results.csv")
    show_cols = ["outcome", "control", "free_delivery", "diff", "lift_pct", "lift_ci_low", "lift_ci_high", "p_value", "note"]
    st.dataframe(main_res[show_cols].style.format({
        "control": "{:,.4f}", "free_delivery": "{:,.4f}", "diff": "{:+,.4f}", "lift_pct": "{:+.2f}%",
        "lift_ci_low": "{:+.2f}%", "lift_ci_high": "{:+.2f}%", "p_value": "{:.2e}",
    }, na_rep="—"), width="stretch", hide_index=True)

    st.markdown("#### Novelty effect — lift decays to zero over the 8 weeks")
    # Live weekly novelty for selected cities/weeks; denominators = assigned users in selected cities
    with st.spinner("Recomputing weekly novelty for filters…"):
        asg = pd.read_csv(ASSIGN_FILE)
        cust = pd.read_csv(CUSTOMERS_FILE)[["customer_id", "city"]]
        asg = asg.merge(cust, on="customer_id", how="left")
        denom = asg[asg.city.isin(sel_cities)].groupby("experiment_group").size().to_dict()
        n_scope = df[df.city.isin(sel_cities) & df.night & df.post_launch & df.week.between(9, 16)].copy()
        if wlo > 9 or whi < 16:
            n_scope = n_scope[n_scope.week.between(max(wlo, 9), min(whi, 16))]
        wkl = n_scope.groupby(["week", "experiment_group"]).size().reset_index(name="orders")
        wkl["assigned"] = wkl.experiment_group.map(denom)
        wkl["orders_per_user"] = wkl.orders / wkl.assigned
        piv = wkl.pivot(index="week", columns="experiment_group", values="orders_per_user")
        for grp in ["control", "free_delivery"]:
            if grp not in piv.columns:
                piv[grp] = np.nan
        piv = piv.sort_index().reset_index()
        piv["lift_pct"] = 100 * (piv["free_delivery"] / piv["control"] - 1)
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=piv.week, y=piv.control, mode="lines+markers", name="Control", line=dict(color=NAVY, width=2.5)))
        fig.add_trace(go.Scatter(x=piv.week, y=piv.free_delivery, mode="lines+markers", name="Free delivery", line=dict(color=TEAL, width=2.5)))
        fig.update_layout(title="Night orders per assigned user by week", xaxis_title="Week (9 = launch)",
                          yaxis_title="Night orders per assigned user", yaxis2=None)
        st.plotly_chart(fig, width="stretch")
        bar = go.Figure(go.Bar(x=piv.week, y=piv.lift_pct, marker_color=CORAL, text=[f"{v:.0f}%" for v in piv.lift_pct], textposition="outside"))
        bar.update_layout(title="Free-delivery lift % by week (novelty decays)", xaxis_title="Week", yaxis_title="Lift %")
        st.plotly_chart(bar, width="stretch")
        st.dataframe(piv.style.format({"control": "{:.4f}", "free_delivery": "{:.4f}", "lift_pct": "{:+.1f}%"}, na_rep="—"),
                     width="stretch", hide_index=True)

    c1, c2 = st.columns(2)
    with c1:
        st.markdown("#### Randomisation checks")
        bal = load_csv("experiment_balance.csv")
        st.dataframe(bal.style.format({"control": "{:,.4f}", "free_delivery": "{:,.4f}", "diff": "{:+,.4f}", "p_value": "{:.4f}"}, na_rep="—"),
                     width="stretch", hide_index=True)
    with c2:
        st.markdown("#### Novelty / robustness tests")
        nov = load_csv("experiment_novelty_tests.csv")
        st.dataframe(nov, width="stretch", hide_index=True)

    st.markdown("#### Live experiment slice (responds to filters)")
    if len(sel_groups) == 2:
        exp = df[df.city.isin(sel_cities) & df.week.between(max(wlo, 9), min(whi, 16)) & df.post_launch & df.experiment_group.isin(["control", "free_delivery"])].copy()
        if len(exp):
            exp["ot"] = (exp.delivered_minutes <= exp.promised_minutes).astype(float)
            live = exp.groupby("experiment_group").agg(
                night_orders=("night", "sum"), day_orders=("night", lambda s: int((~s).sum())),
                night_gmv=("gmv", lambda s: np.nan), gmv=("gmv", "sum"), orders=("order_id", "size"),
                avg_discount=("discount", "mean"), on_time=("ot", "mean"),
            ).reset_index()
            nd = exp[exp.night].groupby("experiment_group").agg(
                night_gmv=("gmv", "sum"), night_aov=("gmv", "mean"), net_rev=("net_revenue", "mean"),
                var_cm=("order_level_cm", "mean"))
            ld = exp.groupby("experiment_group").agg(orders=("order_id", "size"), avg_discount=("discount", "mean"), on_time=("ot", "mean"))
            n_assigned = asg[asg.city.isin(sel_cities)].groupby("experiment_group").size()
            summ = n_assigned.rename("assigned").to_frame().join(nd).join(ld[["avg_discount", "on_time"]])
            summ["night_orders"] = exp[exp.night].groupby("experiment_group").size()
            summ["night_orders"] = summ["night_orders"].fillna(0)
            summ["night_orders_per_user"] = summ.night_orders / summ.assigned
            summ["conversion"] = exp[exp.night].groupby("experiment_group").customer_id.nunique() / summ.assigned
            summ["night_gmv_per_user"] = summ.night_gmv / summ.assigned
            st.dataframe(summ.reset_index().style.format({
                "assigned": "{:,}", "night_orders": "{:,.0f}", "night_orders_per_user": "{:.4f}", "conversion": "{:.2%}",
                "night_gmv": "₹{:,.0f}", "night_aov": "₹{:.2f}", "net_rev": "₹{:.2f}", "var_cm": "₹{:.2f}",
                "night_gmv_per_user": "₹{:.1f}", "avg_discount": "₹{:.2f}", "on_time": "{:.1%}",
            }), width="stretch", hide_index=True)
        else:
            st.info("No post-launch orders in this slice.")
    else:
        st.info("Select both experiment groups to compare live slices.")

# ---------------------------------------------------------------------------
# Drill-down tab
# ---------------------------------------------------------------------------
with tabs[3]:
    st.subheader("Drill-down: city → store")
    city_pick = st.selectbox("City", sel_cities)
    sub = f[f.city == city_pick].copy()
    store_tbl = sub.groupby("store_id").agg(
        orders=("order_id", "size"), night_orders=("night", "sum"), gmv=("gmv", "sum"),
        refunds=("refund_gmv", "sum"), aov=("gmv", "mean"),
        order_level_cm=("order_level_cm", "mean"), on_time=("delivered_minutes", lambda s: np.nan),
        customers=("customer_id", "nunique"),
    ).reset_index()
    ot_s = sub.assign(ot=(sub.delivered_minutes <= sub.promised_minutes).astype(float)).groupby("store_id").ot.mean()
    store_tbl["on_time_pct"] = store_tbl.store_id.map(ot_s)
    store_tbl = store_tbl.drop(columns="on_time")
    store_tbl = store_tbl.merge(stores[["store_id", "night_enabled"]], on="store_id", how="left")
    # Store-level night economics: store cost per store-night applied to that store's night orders
    sc = store_tbl.store_id.map(
        {r.store_id: (NIGHT_COST_STORE * nights_in_scope if r.night_enabled else 0.0) for r in stores.itertuples()})
    store_tbl["night_store_cost"] = sc
    store_tbl["night_cm_total"] = (
        sub[sub.night].groupby("store_id").order_level_cm.sum().reindex(store_tbl.store_id).fillna(0).values
        - store_tbl.night_store_cost.values)
    store_tbl["night_cm_per_night_order"] = np.where(store_tbl.night_orders > 0, store_tbl.night_cm_total / store_tbl.night_orders, np.nan)
    st.dataframe(store_tbl.style.format({
        "orders": "{:,.0f}", "night_orders": "{:,.0f}", "gmv": "₹{:,.0f}", "refunds": "₹{:,.0f}", "aov": "₹{:.2f}",
        "order_level_cm": "₹{:.2f}", "on_time_pct": "{:.1%}", "night_store_cost": "₹{:,.0f}",
        "night_cm_total": "₹{:,.0f}", "night_cm_per_night_order": "₹{:.2f}",
    }, na_rep="—"), width="stretch", hide_index=True)

    st.markdown("#### Store × hour band matrix (orders)")
    mat = sub.pivot_table(index="store_id", columns="hour_band", values="order_id", aggfunc="size", fill_value=0)
    mat = mat.reindex(columns=[b for b in BAND_ORDER if b in mat.columns], fill_value=0)
    st.dataframe(mat, width="stretch")

    st.markdown("#### Order-level drill-down (first 500 rows of current filter)")
    show = f[["order_id", "ts_ist", "city", "store_id", "hour", "hour_band", "night", "week", "experiment_group",
              "gmv", "discount", "delivery_fee", "promo_code", "promised_minutes", "delivered_minutes",
              "net_revenue", "rider_cost_per_order", "order_level_cm", "alloc_store_cost", "cm_alloc", "refund_gmv"]].head(500)
    st.dataframe(show, width="stretch", hide_index=True)
    st.download_button("Download filtered orders (CSV)", data=f.to_csv(index=False).encode("utf-8"),
                       file_name="night_owl_filtered_orders.csv", mime="text/csv")

# ---------------------------------------------------------------------------
# Ask the data tab
# ---------------------------------------------------------------------------
with tabs[4]:
    st.subheader("💬 Ask the data")
    st.caption("Deterministic, query-backed answers from the cleaned data (no external LLM key needed). "
               "Try the suggested questions or type your own.")

    q2tab = pd.read_csv(OUT / "answers" / "q02.csv")
    q6tab = pd.read_csv(OUT / "answers" / "q06.csv").set_index("hour_band")
    q7tab = pd.read_csv(OUT / "answers" / "q07.csv")
    q4tab = pd.read_csv(OUT / "answers" / "q04.csv").set_index("hour_band")
    q5tab = pd.read_csv(OUT / "answers" / "q05.csv").set_index("hour_band")
    q9tab = pd.read_csv(OUT / "answers" / "q09.csv").set_index("hour_band")
    exp_main = load_csv("experiment_main_results.csv").set_index("outcome")

    def answer_question(question: str) -> str:
        ql = question.lower()
        city_hit = next((c for c in all_cities if c.lower() in ql), None)
        if any(k in ql for k in ["duplicate", "dedup"]):
            return ("3,702 duplicate order rows were removed (340,249 raw rows → 336,547 unique orders). "
                    "That is 1,133 exact raw duplicates + 1,022 city-spelling-only + 775 UTC/IST-format-only + 772 both.")
        if "utc" in ql or "timezone" in ql or "time zone" in ql:
            return ("102,224 raw rows (30.0% of 340,249) have UTC timestamps — all are source_system='legacy_pos' with a 'Z' suffix. "
                    "They were shifted +05:30 to IST.")
        if "test" in ql and ("order" in ql or "row" in ql or "remove" in ql):
            return "917 raw test-order rows (one QA customer C_TEST_QA); 900 after dedupe (870 delivered + 30 cancelled) were excluded."
        if "refund" in ql and ("rate" in ql or "%" in ql or "percent" in ql):
            return (f"Refund rate since launch: night {q9tab.loc['night','refund_rate_pct']:.2f}% of GMV "
                    f"(₹{q9tab.loc['night','refunded_gmv']:,.0f} on ₹{q9tab.loc['night','gmv']:,.0f}); "
                    f"day {q9tab.loc['day','refund_rate_pct']:.2f}% of GMV.")
        if "repeat" in ql:
            return "Night repeat rate is 85.72%: 7,687 of 8,968 customers who placed at least one delivered night order since launch placed 2+."
        if "on-time" in ql or "on time" in ql or "ontime" in ql:
            return f"On-time % since launch: night {q5tab.loc['night','on_time_pct']:.2f}%, day {q5tab.loc['day','on_time_pct']:.2f}% (delivered_minutes ≤ promised_minutes)."
        if "worst" in ql or ("negative" in ql and "city" in ql):
            r = q7tab.sort_values("contribution_margin_per_night_order").iloc[0]
            return (f"{r.city} has the most negative night contribution margin: ₹{r.contribution_margin_per_night_order:.2f} per night order "
                    f"(order-level CM ₹{r.order_level_cm_per_order:.2f} − store cost ₹{r.night_store_cost_per_order:.2f}).")
        if "margin" in ql or "contribution" in ql or "store cost" in ql or "profit" in ql or "lose" in ql or "losing" in ql or "burn" in ql:
            if city_hit:
                r = q7tab[q7tab.city == city_hit].iloc[0]
                return (f"{city_hit} night CM is ₹{r.contribution_margin_per_night_order:.2f} per night order "
                        f"(₹{r.order_level_cm_per_order:.2f} order-level CM − ₹{r.night_store_cost_per_order:.2f} store cost); {int(r.night_orders):,} night orders.")
            return (f"Since launch, night contribution margin is ₹{q6tab.loc['night','contribution_margin_per_order']:.2f} per order "
                    f"(order-level ₹{q6tab.loc['night','order_level_cm_per_order']:.2f} − ₹{q6tab.loc['night','night_store_cost_per_order']:.2f} night store cost), "
                    f"versus +₹{q6tab.loc['day','contribution_margin_per_order']:.2f} for day orders. "
                    "Night orders are margin-negative in every city; total night store cost is ₹20,60,800 (16 stores × 56 nights × ₹2,300). "
                    "The free-delivery experiment also destroyed variable contribution (−₹12.48 per assigned user).")
        if "experiment" in ql or "free delivery" in ql or "free-delivery" in ql or "lift" in ql or "control" in ql:
            p = exp_main.loc["Night orders per assigned user (primary)"]
            return (f"Free delivery: {p.free_delivery:.4f} night orders per assigned user vs {p.control:.4f} control — lift +{p.lift_pct:.2f}% "
                    f"(95% CI +{p.lift_ci_low:.1f}% to +{p.lift_ci_high:.1f}%, p={p.p_value:.1e}). "
                    "But conversion is flat (p=0.38), AOV is flat, the lift decays from +36.6% in week 9 to ~0% in week 16, "
                    "and variable contribution per assigned user falls by ₹12.48 (subsidy ≈ ₹3.94 lakh over 8 weeks).")
        if "gmv" in ql or "net gmv" in ql:
            if city_hit:
                r = q2tab[q2tab.city == city_hit].iloc[0]
                return f"{city_hit} net GMV since launch is ₹{r.net_gmv:,.2f} (gross ₹{r.gmv:,.2f} + refunds ₹{r.refunds:,.2f}); rank {int(r['rank'])}."
            return "Net GMV since launch: " + "; ".join(f"{int(r['rank'])}. {r.city} ₹{r.net_gmv:,.2f}" for _, r in q2tab.iterrows()) + "."
        if "aov" in ql or "average order" in ql:
            return f"AOV since launch: night ₹{q4tab.loc['night','aov_gmv']:.2f}, day ₹{q4tab.loc['day','aov_gmv']:.2f}."
        if "share" in ql or "night order" in ql and "%" in ql:
            return "Night orders are 16.89% of delivered orders since launch (29,343 of 173,726)."
        if "forecast" in ql or "next 4" in ql or "predict" in ql:
            fw = pd.read_csv(OUT / "forecast_4wk_weekly.csv")
            return ("4-week night demand forecast (23 Nov–20 Dec 2026, log-OLS trend + weekday per city): "
                    + ", ".join(f"week {int(r.week)}: {r.Total:,.0f}" for _, r in fw.iterrows())
                    + f". Total ≈ {fw.Total.sum():,.0f} night orders (95% range {fw.Total_lo95.sum():,.0f}–{fw.Total_hi95.sum():,.0f}).")
        if "during the day" in ql or "day too" in ql or ("night user" in ql and "day" in ql):
            return ("No. After launch, customers who ever ordered at night placed 0.430 day orders per user per week vs 0.430 for non-night customers "
                    "(pre-launch 0.432 vs 0.425). Night buyers are not heavier day users; the night occasion is incremental.")
        if "how many delivered" in ql or "delivered orders" in ql or "cleaned orders" in ql:
            return "There are 316,981 cleaned delivered orders across all 16 weeks (after removing 3,702 duplicates, 900 test rows and separating 10,005 refunds/cancelled)."
        if "store-night" in ql or "store night" in ql or "no orders" in ql:
            return "Night store cost applies to 16 night-enabled stores × 56 nights (28 Sep–22 Nov) × ₹2,300 = ₹20,60,800, spread across 29,343 night orders = ₹70.23 per night order."
        return ("I can answer questions about: delivered orders, duplicates, UTC timestamps, test orders, net GMV by city, night share, AOV, "
                "on-time %, contribution margin (night/day/city), worst city, repeat rate, refund rate, the free-delivery experiment, "
                "the 4-week forecast, or whether night users order more during the day.")

    suggestions = [
        "Are night orders making or losing money?",
        "Which city has the worst night margin?",
        "What is the free-delivery experiment result?",
        "How many duplicate rows were removed?",
        "Did night users order more during the day too?",
        "What is the 4-week night demand forecast?",
    ]
    cols = st.columns(3)
    chosen = None
    for i, s in enumerate(suggestions):
        if cols[i % 3].button(s, key=f"sugg_{i}", width="stretch"):
            chosen = s
    typed = st.chat_input("Ask the data…")
    question = typed or chosen
    if question:
        with st.chat_message("user"):
            st.write(question)
        with st.chat_message("assistant"):
            st.write(answer_question(question))
