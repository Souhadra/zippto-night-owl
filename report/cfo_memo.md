# Zippto Night Owl — CFO memo

**To:** CFO · **From:** Data Analytics · **Re:** Are late-night orders making or losing money? · **Date:** 23 Dec 2026

## Decision

**Stop the blanket night free-delivery subsidy now.** Keep night operations only as a capped, measured pilot in Bengaluru and Mumbai while fixing the unit economics (night rider rate, minimum basket / paid-threshold free delivery, store-night density). Exit or renegotiate Gurugram and Hyderabad night stores unless their night order density roughly **doubles** (break-even needs ~+105% Hyderabad, ~+106% Gurugram, vs +3.6% Bengaluru and +20% Mumbai).

## Three pieces of evidence

1. **Night loses money on every order, in every city.** Since launch (28 Sep–22 Nov, 29,343 night orders), night contribution margin is **−₹21.52 per order** after net revenue, rider, packaging and night store cost, versus **+₹97.17 per daytime order**; that is **−₹6.31 lakh** over 8 weeks against **+₹1.40 crore** in the day. The cause is structural: night AOV is 17% lower (₹475 vs ₹575), night rider cost is 71% higher (₹58 vs ₹34), and night store cost is ₹70.23 per order (₹2,300 × 16 stores × 56 nights ÷ 29,343). Hyderabad (**−₹52.14/order**) and Gurugram (−₹50.65) are worst; Bengaluru is closest to break-even (−₹1.77).
2. **Free delivery bought frequency, not customers or habit.** In the customer-randomised experiment (21,098 free delivery vs 20,902 control), night orders per assigned user rose **+14.85%** (0.7467 vs 0.6501; 95% CI +10.1% to +19.8%; p=1.7e-10). But conversion was flat (+0.35pp, p=0.38), AOV was flat (p=0.71), and the weekly lift **decayed from +36.6% in week 9 to −0.03% in week 16** (trend p=5.5e-14). Baseline checks are mostly balanced; two small imbalances (pre-active +1.05pp, 2026 signup +1.16pp) do not change the effect after adjustment (0.09675 vs 0.09658).
3. **The subsidy destroys contribution.** Waiving the ₹25 night delivery fee cut variable contribution by **₹24.73 per night order** and **₹12.48 per assigned user (−31%)**; the free group generated ₹5.87 lakh variable contribution vs ₹8.42 lakh for control over 8 weeks, despite 2,165 extra night orders. Waived fees cost **₹3.94 lakh**; allocating fixed store cost per order makes free-delivery users look ₹19.26 worse, but the incremental cash effect of the experiment is **−₹12.48 variable contribution per user** (≈ −₹2.6 lakh over 8 weeks).

## Risks and what would change the call

- **Evidence window:** 8 weeks, 4 cities, delivered orders only. A genuine habit could take longer, but there is no retention signal by week 16 and the current subsidy costs cash monthly; it should not be funded on hope. Test a paid-threshold offer instead (e.g., free delivery above a basket threshold) in Bengaluru/Mumbai, where density is highest.
- **Fixed store costs:** each night store-night costs ₹2,300 whether or not it trades; closing Gurugram/Hyderabad night stores saves cash quickly but may hurt brand and rider supply. City-level night CM is negative everywhere, so any continuation should be a capped pilot, not a national rollout.
- **Measurement caveat:** randomisation had small baseline imbalances and the primary outcome excludes cancellations/refunds; both are documented and adjustment leaves the result unchanged. Cancel/refund behaviour is similar across arms.
- **Demand base:** our 4-week baseline forecast is ~13,500 night orders (weeks 17–20, 95% range ~10,900–16,000), assuming no policy change.

## Next steps

1. End the blanket fee waiver; redeploy free delivery only above a minimum basket in Bengaluru/Mumbai.
2. Renegotiate night rider rates toward the ₹34 daytime rate; review 2,300/store-night fixed cost for Hyderabad/Gurugram.
3. Re-forecast and review in 4 weeks against a pre-registered margin and 4-week retention bar.

*Full workings: `report/report.pdf`, `outputs/answer_table.md`, `dashboard/app.py`.*
