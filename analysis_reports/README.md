# Data quality audit and unit economics

## Run

From the project root, run:

    python analyze.py

This preserves the 12-answer table and writes the additional M1/M2 files under
outputs/analysis/. To choose another folder:

    python analyze.py --report-dir path/to/report

## M1 data-quality files

- data_quality_audit.csv lists each cleaning step with rows before, rows
  affected, rows after, and the fix.
- data_quality_summary.json contains raw and deduplicated counts, city-alias
  counts, UTC-stamped and naive timestamps, refund linkage and value, test
  rows, non-delivered rows, and final delivered-order count.

Duplicate rows are removed by order ID, preferring the app copy. Legacy
timestamps are converted from UTC to IST while naive app timestamps are treated
as IST. City aliases are mapped to the four canonical city names. Refund rows
are kept out of the delivered-order fact and their amount is attached to the
delivered parent. Test rows and non-delivered rows are excluded from the final
order fact.

## M2 margin files

- margin_by_city_hour.csv provides all four cities and each hour from 00
  through 23.
- margin_by_city_band.csv groups hours 00–03 as night and 04–23 as day.
- store_night_costs_by_city.csv shows enabled stores, store-nights, zero-order
  store-nights, zero-order store cost, and total fixed night-store cost.

The build-up is the cost sheet's goods-margin rate times GMV after discounts,
plus delivery fees, minus rider and packaging costs, then minus the same
goods-margin rate on refunded GMV. Night orders also carry the full enabled
store-night cost. Q6 and Q7 in `answers.md` use this same refund-adjusted
definition; the SQL reads the goods-margin rate from the loaded cost sheet.

For active store-nights, the per-store-night cost is spread across that
store-night's orders. Costs from zero-order store-nights are included by
allocating that city-level idle cost across the city's night orders in
proportion to hourly order counts. This makes the hourly rows sum back to all
enabled-store night costs, including nights with no orders. If a city has no
night orders, its fixed cost remains visible in the city cost file and its
per-order margin is blank. The experiment readout and Power BI fact builder
also read the refund margin rate from `cost_sheet.json`.

## Report model fact

Run `python analysis_reports/build_model_fact.py` to write
`outputs/report/order_activity.csv` and refresh the embedded PBIP fact. It
reuses the cleaning rules in `analyze.py`, keeps assigned post-launch orders,
and aggregates at customer, city, experiment week, date, hour, hour band, and
experiment group. Customer-level grain supports a filter-aware night repeat
rate; recorded delivery-time counts support on-time percentage. The same
measure table includes orders, GMV, AOV, and contribution per order. The PBIP
embeds the generated fact, so opening the project does not depend on a local
CSV path. Close Power BI Desktop before running the builder.
