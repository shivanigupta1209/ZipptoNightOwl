# M4 experiment readout

## Design

The free-delivery assignment is analyzed as an intent-to-treat experiment. Each
assigned customer is one analysis unit, and users with no night orders remain
in the denominator. The readout covers 28 September through 22 November 2026.

There are 20,902 control users and 21,098 free-delivery users. Treatment is
50.23% of assignments. City allocation is balanced (chi-square p = 0.492).
Pre-launch delivered order frequency is also balanced (3.414 control versus
3.408 treatment orders per assigned user, standardized difference = -0.002,
Welch p = 0.826). These checks support comparability on observed measures.
They do not prove the assignment mechanism was random, so retain the original
assignment description for the walkthrough.

## Treatment effects

Differences are free delivery minus control. Confidence intervals are
user-level bootstrap intervals with 2,000 resamples. Welch tests are shown for
user-level outcomes. AOV is a ratio among ordering users, so its interval is
bootstrapped by resampling users and no Welch p-value is reported.

| Outcome | Control | Free delivery | Difference | 95% CI | p-value |
|---|---:|---:|---:|---:|---:|
| Night conversion | 21.18% | 21.53% | +0.35 percentage points | [-0.46, +1.10] pp | 0.377 |
| Night orders per assigned user | 0.6501 | 0.7467 | +0.0966 | [+0.0660, +0.1263] | 1.66e-10 |
| AOV per night order | ₹474.54 | ₹475.54 | +₹0.99 | [-₹4.30, +₹6.34] | — |
| GMV per assigned user | ₹308.51 | ₹355.09 | +₹46.57 | [+₹32.52, +₹61.34] | 3.47e-10 |
| Variable contribution per assigned user | ₹38.44 | ₹25.71 | -₹12.73 | [-₹14.36, -₹11.12] | 7.31e-54 |

Variable contribution applies the cost sheet's 22% goods margin, adds recorded
delivery fee, subtracts rider and packaging costs, and reverses the 22% goods
margin on refunded GMV. Night store costs are shared fixed operating costs and
are excluded from arm-level contribution. Show those costs separately in the
overall night-economics decision.

## Novelty and calendar

The weekly free-delivery lift in orders per assigned user was approximately
+36.6%, +27.2%, +12.0%, +14.4%, +10.2%, +12.5%, +7.5%, and -0.0% across the
eight weeks. A user-cluster bootstrap of the linear weekly treatment-effect
slope estimates -0.00337 orders per assigned user per week (95% CI
[-0.00428, -0.00247]). This is evidence that the effect decayed during this
short test window. Week-by-week rates remain descriptive because they share
the same users and calendar conditions.

The calendar matrix adds weekend and local public-holiday flags to each city
and date. The weekend/holiday adjustment was suggested by the project owner.
It helps describe demand conditions and is available to the forecast model.
The randomized groups ran concurrently, so shared holiday demand shocks do not
by themselves explain the treatment-versus-control difference. Public-office
holiday lists are proxies for customer behavior, and treatment-by-holiday
effects are not estimated here.

## Interpretation

The waiver increased night-order frequency and GMV per assigned user. It did
not show a clear conversion or AOV change. Variable contribution per assigned
user fell by about ₹12.73. The order-frequency effect also faded toward zero
by week eight. The evidence supports a short-run order lift with lower variable
contribution, not a demonstrated lasting habit. Do not call the offer
profitable without considering shared night-store costs and longer-term
daytime behavior.

These are six related outcomes and no multiple-testing correction is applied.
Use the intervals and effect sizes alongside p-values.

## Daytime spillover outcome

The refreshed readout also includes `day_orders_per_user`, an intent-to-treat
comparison of delivered daytime orders per assigned user. It uses the same
eight-week launch window and user-level bootstrap intervals. The generated
table and interpretation are in `outputs/experiment/DAYTIME_SPILLOVER.md`;
refresh the readout before using that result in a final decision. The cohort
comparison of night users versus other customers is separate and descriptive.
