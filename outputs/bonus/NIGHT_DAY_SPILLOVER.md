# Do night users also order during the day?

Comparison windows: 2026-08-03–2026-09-27 before launch and 2026-09-28–2026-11-22 after launch. Both windows are 56 days.

Night users are customers with at least one delivered order from 00:00 to 03:59 IST after launch. Daytime orders are 04:00–23:59 IST. Rates are expressed per assigned customer per 28 days, including customers with zero daytime orders.

The table compares each cohort's daytime order rate before and after launch. The difference-in-changes compares the night-user cohort's change with the change among customers who placed no night order.

| Cohort | Assigned users | Pre daytime orders / user / 28d | Post daytime orders / user / 28d | Change |
|---|---:|---:|---:|---:|
| No night order | 33,032 | 1.700 | 1.719 | +0.019 |
| Placed a night order | 8,968 | 1.727 | 1.720 | -0.007 |

Difference in changes, night users minus others: **-0.027 daytime orders per user per 28 days** (user-level bootstrap 95% CI -0.057 to +0.005).

This is descriptive, not causal. The cohorts are defined by night behavior during the same post-launch period, so customer activity and selection can explain the difference. The randomized free-delivery comparison of daytime orders is reported separately in the experiment readout.

City-level results are in `night_day_spillover_by_city.csv`.
