# Zippto Night Owl: decision report

**Analysis window:** 28 September–22 November 2026 · **Timezone:** IST · **Currency:** INR

## Answers to the 12 business questions

| # | Answer |
|---|---|
| 1 | **316,981** cleaned delivered orders across the 16-week dataset. |
| 2 | Net GMV since launch: **Bengaluru ₹32,123,771.74**, **Mumbai ₹29,164,027.49**, **Gurugram ₹17,017,372.66**, **Hyderabad ₹16,815,852.52**. |
| 3 | Night orders were **16.89%** of delivered orders since launch. |
| 4 | AOV: **day ₹575.30**, **night ₹475.08**. |
| 5 | On-time delivery: **day 66.58%**, **night 80.31%**. |
| 6 | Contribution after refund adjustment and enabled night-store costs: **day ₹94.88/order**, **night −₹24.36/order**. |
| 7 | Night contribution by city, lowest first: **Hyderabad −₹54.67**, **Gurugram −₹53.49**, **Mumbai −₹12.34**, **Bengaluru −₹4.69** per order. |
| 8 | Night repeat rate: **85.72%** of customers with a night order placed at least two. |
| 9 | Refund rate: **day 1.81%**, **night 2.72%** of GMV. |
| 10 | **3,702** duplicate order rows removed. |
| 11 | **102,224** raw rows had UTC-stamped timestamps. |
| 12 | Night orders per assigned user: **control 0.650129**, **free delivery 0.746706**, **+14.85% lift**. The user-level bootstrap 95% CI for the difference is **0.0660 to 0.1263** orders/user. |

Detailed SQLite queries for every answer are in [`answers.md`](answers.md). Cleaning counts and the city/hour margin build are in `outputs/analysis/`.

## CFO memo

**To:** CFO  
**Subject:** Midnight–4 AM delivery and free-delivery test

### Decision

Do not expand the blanket free-delivery offer or the current night operating model yet. Keep the service available while testing targeted changes to fees, store coverage, and city-level operating hours. Reconsider expansion only after contribution is positive after full night-store cost or a sustained customer benefit is demonstrated.

### Evidence

1. **Night demand is meaningful, but the economics are weak.** Night orders are 16.89% of post-launch delivered orders. Using the same refund-adjusted formula as questions 6 and 7, contribution after allocated night-store costs is negative in every city: Bengaluru −₹4.69, Mumbai −₹12.34, Gurugram −₹53.49, and Hyderabad −₹54.67 per night order. Each city carries ₹515,200 of night-store cost over the 224 store-nights. Weighted night contribution is −₹24.36/order; day contribution is ₹94.88/order.

2. **Free delivery increased night frequency and GMV, while reducing contribution.** Night orders per assigned user rose from 0.6501 to 0.7467, a difference of 0.0966 (95% CI 0.0660–0.1263). GMV per assigned user increased by ₹46.57 (95% CI ₹32.52–₹61.34). Variable contribution per assigned user fell by ₹12.73 (95% CI −₹14.36 to −₹11.12). Conversion and AOV differences were not statistically clear.

3. **No clear daytime spillover or durable habit is established.** The randomized daytime-order difference was +0.0326 per assigned user (95% CI −0.0280 to +0.0942; p=0.275). The night-order lift weakened across the eight weeks, with an estimated slope of −0.00337 orders/user/week (95% CI −0.00428 to −0.00247). The 85.72% night repeat rate is descriptive and does not show that the offer caused profitable retention.

### Risks and next decision gate

The experiment covers eight weeks, so it cannot establish long-run retention. Arm-level variable contribution excludes shared fixed store costs and should not be read as total program profit. City margin allocation applies the supplied store-night cost across each city’s night orders. Verify that allocation with Finance and run a longer, targeted test with pre-set contribution and retention thresholds before expanding.

**Recommendation:** preserve the option to serve night demand, but do not subsidize it broadly until city-level contribution after fixed costs is non-negative or a separately measured long-term benefit covers the gap.
