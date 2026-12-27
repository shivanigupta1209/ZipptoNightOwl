# Night Owl answers

All dates and hours are IST. Since launch begins 28 September 2026.
GMV and AOV use delivered order GMV before discounts. Refunds are linked to the original order.
Contribution reverses refunded goods margin and charges all enabled store-nights
through 22 November, including zero-order nights. Q7 lists cities from lowest to highest margin.
Q10 counts repeated order IDs across all raw statuses. Q12 includes assigned users with zero orders.

| Question | Answer | SQLite query |
|---|---|---|
| 1. Delivered orders | delivered_orders=316981 | `SELECT COUNT(*) AS delivered_orders FROM orders` |
| 2. Net GMV by city (INR, descending) | city=Bengaluru, net_gmv=32123771.74<br>city=Mumbai, net_gmv=29164027.49<br>city=Gurugram, net_gmv=17017372.66<br>city=Hyderabad, net_gmv=16815852.52 | `SELECT city, ROUND(SUM(gmv - refund_gmv), 2) AS net_gmv FROM orders WHERE placed_ist >= '2026-09-28 00:00:00' GROUP BY city ORDER BY net_gmv DESC` |
| 3. Night share (%) | night_pct=16.89 | `SELECT ROUND(100.0 * SUM(period = 'night') / COUNT(*), 2) AS night_pct FROM orders WHERE placed_ist >= '2026-09-28 00:00:00'` |
| 4. AOV (INR) | period=day, aov=575.3<br>period=night, aov=475.08 | `SELECT period, ROUND(AVG(gmv), 2) AS aov FROM orders WHERE placed_ist >= '2026-09-28 00:00:00' GROUP BY period ORDER BY period` |
| 5. On-time (%) | period=day, on_time_pct=66.58<br>period=night, on_time_pct=80.31 | `SELECT period, ROUND(100.0 * SUM(delivered_minutes <= promised_minutes) / COUNT(delivered_minutes), 2) AS on_time_pct FROM orders WHERE placed_ist >= '2026-09-28 00:00:00' GROUP BY period ORDER BY period` |
| 6. Contribution per order (INR) | period=day, margin_per_order=94.88<br>period=night, margin_per_order=-24.36 | `SELECT period, ROUND((SUM(variable_margin) - (SELECT gross_margin_on_goods FROM cost_parameters) * SUM(refund_gmv) - CASE WHEN period = 'night' THEN (SELECT SUM(cost) FROM store_nights) ELSE 0 END) / COUNT(*), 2) AS margin_per_order FROM orders WHERE placed_ist >= '2026-09-28 00:00:00' GROUP BY period ORDER BY period` |
| 7. Night margin per order by city (INR, lowest first) | city=Hyderabad, night_margin_per_order=-54.67<br>city=Gurugram, night_margin_per_order=-53.49<br>city=Mumbai, night_margin_per_order=-12.34<br>city=Bengaluru, night_margin_per_order=-4.69 | `SELECT city, ROUND((SUM(variable_margin) - (SELECT gross_margin_on_goods FROM cost_parameters) * SUM(refund_gmv) - (SELECT COALESCE(SUM(s.cost), 0) FROM store_nights s WHERE s.city = o.city)) / COUNT(*), 2) AS night_margin_per_order FROM orders o WHERE placed_ist >= '2026-09-28 00:00:00' AND period = 'night' GROUP BY city ORDER BY night_margin_per_order ASC` |
| 8. Night repeat (%) | repeat_pct=85.72 | `WITH counts AS (SELECT customer_id, COUNT(*) AS n FROM orders WHERE placed_ist >= '2026-09-28 00:00:00' AND period = 'night' GROUP BY customer_id) SELECT ROUND(100.0 * SUM(n >= 2) / COUNT(*), 2) AS repeat_pct FROM counts` |
| 9. Refund rate (%) | period=day, refund_pct=1.81<br>period=night, refund_pct=2.72 | `SELECT period, ROUND(100.0 * SUM(refund_gmv) / SUM(gmv), 2) AS refund_pct FROM orders WHERE placed_ist >= '2026-09-28 00:00:00' GROUP BY period ORDER BY period` |
| 10. Duplicate rows removed | duplicate_rows=3702 | `SELECT duplicate_rows FROM raw_stats` |
| 11. UTC raw rows | utc_rows=102224 | `SELECT utc_rows FROM raw_stats` |
| 12. Experiment orders per assigned user and lift (%) | experiment_group=control, orders_per_user=0.650129, lift_pct=14.85<br>experiment_group=free_delivery, orders_per_user=0.746706, lift_pct=14.85 | `WITH rates AS (SELECT a.experiment_group, 1.0 * COUNT(o.order_id) / COUNT(DISTINCT a.customer_id) AS orders_per_user FROM assignment a LEFT JOIN orders o ON a.customer_id = o.customer_id AND o.period = 'night' AND o.placed_ist >= '2026-09-28 00:00:00' GROUP BY a.experiment_group) SELECT experiment_group, ROUND(orders_per_user, 6) AS orders_per_user, ROUND(100.0 * ((SELECT orders_per_user FROM rates WHERE experiment_group = 'free_delivery') / (SELECT orders_per_user FROM rates WHERE experiment_group = 'control') - 1), 2) AS lift_pct FROM rates ORDER BY experiment_group` |
