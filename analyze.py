"""Answer the 12 Night Owl questions and export cleaning/margin audit tables.

Run with Python 3 and pandas 2.x: python analyze.py
The answer table is printed. Derived audit and margin CSV/JSON files are written
to outputs/analysis unless --report-dir specifies another directory.
"""

import argparse
import json
import math
import sqlite3
from pathlib import Path

import pandas as pd

LAUNCH = "2026-09-28"
START = "2026-08-03"
CITIES = {
    "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
    "mumbai": "Mumbai", "bombay": "Mumbai",
    "gurugram": "Gurugram", "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad", "hyd": "Hyderabad",
}


def canonical_city(value):
    return CITIES[value.strip().lower()]


def ist_timestamps(rows):
    # App timestamps are naive IST. Legacy timestamps carry a UTC offset.
    parsed = pd.to_datetime(rows["created_at"], format="mixed", utc=True)
    local = parsed.dt.tz_localize(None).copy()
    legacy = rows["source_system"].eq("legacy_pos")
    local.loc[legacy] = parsed.loc[legacy].dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    return local


def clean_orders(raw, rider_cost, costs):
    """Clean order rows and retain an auditable count for each cleaning step."""
    raw_count = len(raw)
    duplicate_rows = int(raw["order_id"].duplicated().sum())
    utc_rows = int(raw["created_at"].str.endswith("Z", na=False).sum())
    naive_rows = int((~raw["created_at"].str.contains(
        r"(?:Z|[+-][0-9]{2}:?[0-9]{2})$", regex=True, na=False
    )).sum())
    raw_city_canonical = raw["city"].map(canonical_city)
    city_fix_mask = raw_city_canonical.ne(raw["city"])
    if raw_city_canonical.isna().any():
        raise ValueError("Unknown city spelling found in raw data")
    alias_counts = raw.loc[city_fix_mask, "city"].value_counts().sort_index().to_dict()

    audit = [
        {"step": "Raw order rows", "rows_before": raw_count, "rows_affected": 0,
         "rows_after": raw_count, "fix": "Starting row count before cleaning"},
    ]
    rows = raw.assign(_priority=raw["source_system"].ne("app").astype(int))
    rows = rows.sort_values("_priority", kind="stable").drop_duplicates("order_id").copy()
    dedup_count = len(rows)
    dedup_test_rows = int(rows["is_test"].sum())
    dedup_refund_rows = int(rows["status"].eq("REFUNDED").sum())
    dedup_utc_rows = int(rows["created_at"].str.endswith("Z", na=False).sum())
    dedup_naive_rows = int((~rows["created_at"].str.contains(
        r"(?:Z|[+-][0-9]{2}:?[0-9]{2})$", regex=True, na=False
    )).sum())
    dedup_city_canonical = rows["city"].map(canonical_city)
    dedup_city_fix_count = int(dedup_city_canonical.ne(rows["city"]).sum())
    audit.append({
        "step": "Duplicate order IDs", "rows_before": raw_count,
        "rows_affected": duplicate_rows, "rows_after": dedup_count,
        "fix": "Keep one row per order_id, preferring app copies over legacy copies",
    })

    rows["placed_ist"] = ist_timestamps(rows)
    audit.append({
        "step": "Mixed UTC and IST timestamps", "rows_before": dedup_count,
        "rows_affected": dedup_utc_rows, "rows_after": dedup_count,
        "fix": f"Convert legacy UTC timestamps to Asia/Kolkata; preserve {dedup_naive_rows} naive app timestamps as IST; raw source contained {utc_rows} Z-stamped UTC rows",
    })

    rows["city"] = rows["city"].map(canonical_city)
    audit.append({
        "step": "City spelling standardization", "rows_before": dedup_count,
        "rows_affected": dedup_city_fix_count, "rows_after": dedup_count,
        "fix": "Map known aliases to Bengaluru, Mumbai, Gurugram, or Hyderabad",
    })

    all_refunds = rows.loc[rows["status"].eq("REFUNDED")].copy()
    refunds = all_refunds.loc[~all_refunds["is_test"]].copy()
    if not refunds["order_id"].str.endswith("-R").all():
        raise ValueError("Unexpected refund ID format")
    refunds["original_id"] = refunds["order_id"].str.removesuffix("-R")
    refund_amounts = (-refunds.groupby("original_id")["gmv"].sum()).rename("refund_gmv")
    delivered_ids = set(rows.loc[rows["status"].eq("DELIVERED") & ~rows["is_test"], "order_id"])
    refund_rows_linked = int(refunds["original_id"].isin(delivered_ids).sum())
    refund_gmv_total = float(refunds["gmv"].sum() * -1)
    remaining = rows.loc[~rows["status"].eq("REFUNDED")].copy()
    audit.append({
        "step": "Refund rows", "rows_before": dedup_count,
        "rows_affected": len(all_refunds), "rows_after": len(remaining),
        "fix": f"Move negative refund rows out of the order fact and attach {refund_rows_linked} non-test refund rows to delivered parent orders; total refunded GMV INR {refund_gmv_total:.2f}",
    })

    test_rows = remaining.loc[remaining["is_test"]]
    non_test = remaining.loc[~remaining["is_test"]].copy()
    audit.append({
        "step": "Test orders", "rows_before": len(remaining),
        "rows_affected": len(test_rows), "rows_after": len(non_test),
        "fix": "Remove rows marked is_test after refund rows are separated",
    })

    delivered = non_test.loc[non_test["status"].eq("DELIVERED")].copy()
    non_delivered = len(non_test) - len(delivered)
    audit.append({
        "step": "Non-delivered statuses", "rows_before": len(non_test),
        "rows_affected": non_delivered, "rows_after": len(delivered),
        "fix": "Keep delivered orders only",
    })

    orders = delivered.join(refund_amounts, on="order_id")
    orders["refund_gmv"] = orders["refund_gmv"].fillna(0)
    orders["hour"] = orders["placed_ist"].dt.hour
    orders["period"] = orders["hour"].lt(4).map({True: "night", False: "day"})
    orders["rider_cost"] = orders["hour"].map(rider_cost)
    if orders["rider_cost"].isna().any():
        raise ValueError("Missing hourly rider cost")
    orders["net_revenue"] = (
        costs["gross_margin_on_goods"] * (orders["gmv"] - orders["discount"])
        + orders["delivery_fee"]
    )
    orders["variable_margin"] = (
        orders["net_revenue"] - orders["rider_cost"] - costs["packaging_cost_per_order"]
    )
    orders["placed_ist"] = orders["placed_ist"].dt.strftime("%Y-%m-%d %H:%M:%S")
    columns = [
        "order_id", "customer_id", "store_id", "city", "placed_ist", "hour", "period",
        "gmv", "discount", "delivery_fee", "refund_gmv", "rider_cost",
        "delivered_minutes", "promised_minutes", "net_revenue", "variable_margin",
    ]
    summary = {
        "raw_rows": raw_count,
        "unique_order_ids_after_deduplication": dedup_count,
        "duplicate_rows_removed": duplicate_rows,
        "utc_Z_stamped_raw_rows": utc_rows,
        "naive_timestamps_treated_as_ist": naive_rows,
        "raw_city_rows_standardized": int(city_fix_mask.sum()),
        "deduplicated_city_rows_standardized": dedup_city_fix_count,
        "raw_city_alias_counts": alias_counts,
        "raw_refund_rows": int(raw["status"].eq("REFUNDED").sum()),
        "deduplicated_refund_rows_found": dedup_refund_rows,
        "non_test_refund_rows_linked_to_delivered_orders": refund_rows_linked,
        "refund_rows_not_linked_to_delivered_parent": int(len(refunds) - refund_rows_linked),
        "refunded_gmv_inr": round(refund_gmv_total, 2),
        "raw_test_rows": int(raw["is_test"].sum()),
        "deduplicated_test_rows_before_other_filters": dedup_test_rows,
        "test_rows_removed_from_remaining_order_rows": len(test_rows),
        "non_delivered_non_test_rows_removed": non_delivered,
        "final_clean_delivered_orders": len(orders),
    }
    stats = {"duplicate_rows": duplicate_rows, "utc_rows": utc_rows,
             "audit_steps": audit, "audit_summary": summary}
    return orders[columns], stats

def store_nights(stores, costs):
    # The 16-week window ends at the start of 23 November IST.
    end = pd.Timestamp(START) + pd.Timedelta(weeks=16)
    dates = pd.date_range(LAUNCH, end, inclusive="left", freq="D")
    enabled = stores.loc[stores["night_enabled"].eq(True)].copy()
    enabled["city"] = enabled["city"].map(canonical_city)
    return pd.DataFrame(
        [(row.store_id, row.city, date.strftime("%Y-%m-%d"),
          costs["night_store_cost_per_store_per_night_inr"])
         for row in enabled.itertuples() for date in dates],
        columns=["store_id", "city", "night_date", "cost"],
    )


SINCE = f"placed_ist >= '{LAUNCH} 00:00:00'"
QUERIES = [
    "SELECT COUNT(*) AS delivered_orders FROM orders",
    f"""SELECT city, ROUND(SUM(gmv - refund_gmv), 2) AS net_gmv
        FROM orders WHERE {SINCE} GROUP BY city ORDER BY net_gmv DESC""",
    f"""SELECT ROUND(100.0 * SUM(period = 'night') / COUNT(*), 2) AS night_pct
        FROM orders WHERE {SINCE}""",
    f"""SELECT period, ROUND(AVG(gmv), 2) AS aov
        FROM orders WHERE {SINCE} GROUP BY period ORDER BY period""",
    f"""SELECT period, ROUND(100.0 * SUM(delivered_minutes <= promised_minutes)
        / COUNT(delivered_minutes), 2) AS on_time_pct
        FROM orders WHERE {SINCE} GROUP BY period ORDER BY period""",
    f"""SELECT period, ROUND((SUM(variable_margin)
        - (SELECT gross_margin_on_goods FROM cost_parameters) * SUM(refund_gmv)
        - CASE WHEN period = 'night' THEN (SELECT SUM(cost) FROM store_nights)
          ELSE 0 END) / COUNT(*), 2) AS margin_per_order
        FROM orders WHERE {SINCE} GROUP BY period ORDER BY period""",
    f"""SELECT city, ROUND((SUM(variable_margin)
        - (SELECT gross_margin_on_goods FROM cost_parameters) * SUM(refund_gmv) -
        (SELECT COALESCE(SUM(s.cost), 0) FROM store_nights s WHERE s.city = o.city))
        / COUNT(*), 2) AS night_margin_per_order FROM orders o
        WHERE {SINCE} AND period = 'night' GROUP BY city
        ORDER BY night_margin_per_order ASC""",
    f"""WITH counts AS (SELECT customer_id, COUNT(*) AS n FROM orders
        WHERE {SINCE} AND period = 'night' GROUP BY customer_id)
        SELECT ROUND(100.0 * SUM(n >= 2) / COUNT(*), 2) AS repeat_pct FROM counts""",
    f"""SELECT period, ROUND(100.0 * SUM(refund_gmv) / SUM(gmv), 2) AS refund_pct
        FROM orders WHERE {SINCE} GROUP BY period ORDER BY period""",
    "SELECT duplicate_rows FROM raw_stats",
    "SELECT utc_rows FROM raw_stats",
    f"""WITH rates AS (SELECT a.experiment_group,
        1.0 * COUNT(o.order_id) / COUNT(DISTINCT a.customer_id) AS orders_per_user
        FROM assignment a LEFT JOIN orders o ON a.customer_id = o.customer_id
        AND o.period = 'night' AND o.{SINCE}
        GROUP BY a.experiment_group)
        SELECT experiment_group, ROUND(orders_per_user, 6) AS orders_per_user,
        ROUND(100.0 * ((SELECT orders_per_user FROM rates WHERE experiment_group = 'free_delivery')
        / (SELECT orders_per_user FROM rates WHERE experiment_group = 'control') - 1), 2) AS lift_pct
        FROM rates ORDER BY experiment_group""",
]

LABELS = [
    "Delivered orders", "Net GMV by city (INR, descending)", "Night share (%)",
    "AOV (INR)", "On-time (%)", "Contribution per order (INR)",
    "Night margin per order by city (INR, lowest first)", "Night repeat (%)",
    "Refund rate (%)", "Duplicate rows removed", "UTC raw rows",
    "Experiment orders per assigned user and lift (%)",
]



def build_margin_tables(orders, nights, stores, costs):
    """Build transparent city/hour margins and include zero-order store-nights."""
    margin_rate = costs["gross_margin_on_goods"]
    since = orders.loc[orders["placed_ist"].ge(f"{LAUNCH} 00:00:00")].copy()
    since["order_date"] = since["placed_ist"].str.slice(0, 10)
    since["refund_margin_loss"] = margin_rate * since["refund_gmv"]
    since["packaging_cost"] = costs["packaging_cost_per_order"]

    night_orders = since.loc[since["period"].eq("night")].copy()
    per_store_night = night_orders.groupby(["store_id", "order_date"]).size().rename("orders")
    store_night_detail = nights.merge(
        per_store_night.reset_index().rename(columns={"order_date": "night_date"}),
        on=["store_id", "night_date"], how="left"
    )
    store_night_detail["orders"] = store_night_detail["orders"].fillna(0).astype(int)
    store_night_detail["zero_order_cost"] = store_night_detail["cost"].where(
        store_night_detail["orders"].eq(0), 0.0
    )
    store_night_detail["cost_per_order"] = (
        store_night_detail["cost"] / store_night_detail["orders"].where(
            store_night_detail["orders"].ne(0)
        )
    )

    active_night_orders = night_orders.merge(
        store_night_detail[["store_id", "night_date", "cost_per_order"]],
        left_on=["store_id", "order_date"], right_on=["store_id", "night_date"],
        how="left", validate="many_to_one"
    )
    if active_night_orders["cost_per_order"].isna().any():
        raise ValueError("A night order does not map to an enabled store-night")

    direct_store_cost = active_night_orders.groupby(["city", "hour"])[
        "cost_per_order"
    ].sum().rename("active_store_night_cost").reset_index()

    zero_store_cost = store_night_detail.loc[
        store_night_detail["orders"].eq(0)
    ].groupby("city")["cost"].sum().to_dict()

    cities = sorted(set(CITIES.values()))
    grid = pd.MultiIndex.from_product(
        [cities, range(24)], names=["city", "hour"]
    ).to_frame(index=False)
    hourly = since.groupby(["city", "hour"], as_index=False).agg(
        orders=("order_id", "size"),
        gmv=("gmv", "sum"),
        discounts=("discount", "sum"),
        refunds=("refund_gmv", "sum"),
        delivery_fee=("delivery_fee", "sum"),
        rider_cost=("rider_cost", "sum"),
        packaging_cost=("packaging_cost", "sum"),
        refund_margin_loss=("refund_margin_loss", "sum"),
    )
    goods = since.assign(
        goods_margin=margin_rate * (since["gmv"] - since["discount"])
    ).groupby(["city", "hour"])["goods_margin"].sum().rename(
        "goods_margin_before_refunds"
    ).reset_index()
    hourly = grid.merge(hourly, on=["city", "hour"], how="left").merge(
        goods, on=["city", "hour"], how="left"
    ).merge(direct_store_cost, on=["city", "hour"], how="left")
    numeric = [
        "orders", "gmv", "discounts", "refunds", "delivery_fee", "rider_cost",
        "packaging_cost", "refund_margin_loss", "goods_margin_before_refunds",
        "active_store_night_cost",
    ]
    hourly[numeric] = hourly[numeric].fillna(0)
    hourly["orders"] = hourly["orders"].astype(int)
    hourly["hour_band"] = hourly["hour"].map(
        lambda hour: "Night 00-03" if hour < 4 else "Day 04-23"
    )

    city_night_orders = hourly.loc[hourly["hour"].lt(4)].groupby("city")[
        "orders"
    ].sum().to_dict()
    hourly["zero_order_store_night_cost_allocated"] = 0.0
    for idx, row in hourly.loc[hourly["hour"].lt(4)].iterrows():
        city_orders = city_night_orders.get(row["city"], 0)
        if city_orders:
            hourly.loc[idx, "zero_order_store_night_cost_allocated"] = (
                zero_store_cost.get(row["city"], 0.0) * row["orders"] / city_orders
            )
    hourly["allocated_night_store_cost"] = (
        hourly["active_store_night_cost"]
        + hourly["zero_order_store_night_cost_allocated"]
    )
    hourly["net_revenue_after_discounts"] = (
        hourly["goods_margin_before_refunds"] + hourly["delivery_fee"]
    )
    hourly["variable_contribution_before_refunds"] = (
        hourly["net_revenue_after_discounts"]
        - hourly["rider_cost"] - hourly["packaging_cost"]
    )
    hourly["variable_contribution_after_refunds"] = (
        hourly["variable_contribution_before_refunds"] - hourly["refund_margin_loss"]
    )
    hourly["contribution_after_store_cost"] = (
        hourly["variable_contribution_after_refunds"]
        - hourly["allocated_night_store_cost"]
    )
    hourly["contribution_per_order"] = hourly["contribution_after_store_cost"].div(
        hourly["orders"].where(hourly["orders"].ne(0))
    )

    store_costs = store_night_detail.groupby("city", as_index=False).agg(
        enabled_stores=("store_id", "nunique"),
        store_nights=("night_date", "size"),
        zero_order_store_nights=("orders", lambda values: int((values == 0).sum())),
        zero_order_store_cost=("zero_order_cost", "sum"),
        total_night_store_cost=("cost", "sum"),
    )
    band_columns = [
        "orders", "gmv", "discounts", "refunds", "goods_margin_before_refunds",
        "delivery_fee", "rider_cost", "packaging_cost", "refund_margin_loss",
        "active_store_night_cost", "zero_order_store_night_cost_allocated",
        "allocated_night_store_cost", "net_revenue_after_discounts",
        "variable_contribution_before_refunds", "variable_contribution_after_refunds",
        "contribution_after_store_cost",
    ]
    band = hourly.groupby(["city", "hour_band"], as_index=False)[band_columns].sum()
    if int(hourly["orders"].sum()) != len(since) or int(band["orders"].sum()) != len(since):
        raise ValueError("City/hour margin order totals do not reconcile to cleaned delivered orders")
    band["contribution_per_order"] = band["contribution_after_store_cost"].div(
        band["orders"].where(band["orders"].ne(0))
    )
    for city_row in store_costs.itertuples():
        hourly_cost = hourly.loc[
            hourly["city"].eq(city_row.city) & hourly["hour"].lt(4),
            "allocated_night_store_cost",
        ].sum()
        band_cost = band.loc[
            band["city"].eq(city_row.city) & band["hour_band"].eq("Night 00-03"),
            "allocated_night_store_cost",
        ].sum()
        if not math.isclose(hourly_cost, city_row.total_night_store_cost, abs_tol=0.01):
            raise ValueError(f"Hourly night-store allocation does not reconcile for {city_row.city}")
        if not math.isclose(band_cost, hourly_cost, abs_tol=0.01):
            raise ValueError(f"City-band night-store allocation does not reconcile for {city_row.city}")
    return hourly, band, store_costs

def write_analysis_reports(db, report_dir):
    report_dir.mkdir(parents=True, exist_ok=True)
    pd.read_sql_query("SELECT * FROM quality_audit", db).to_csv(
        report_dir / "data_quality_audit.csv", index=False
    )
    summary = json.loads(pd.read_sql_query(
        "SELECT summary_json FROM quality_summary", db
    ).iloc[0, 0])
    (report_dir / "data_quality_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    for table, filename in (
        ("margin_by_city_hour", "margin_by_city_hour.csv"),
        ("margin_by_city_band", "margin_by_city_band.csv"),
        ("store_night_costs_by_city", "store_night_costs_by_city.csv"),
    ):
        pd.read_sql_query(f"SELECT * FROM {table}", db).to_csv(
            report_dir / filename, index=False
        )

def build_database(data_dir):
    costs = json.loads((data_dir / "cost_sheet.json").read_text(encoding="utf-8"))
    hourly_cost = pd.read_csv(data_dir / "cost_rider_by_hour.csv").set_index("hour")["rider_cost_per_order"]
    raw = pd.read_csv(data_dir / "orders.csv")
    orders, stats = clean_orders(raw, hourly_cost, costs)
    stores = pd.read_csv(data_dir / "stores.csv")
    nights = store_nights(stores, costs)
    assignment = pd.read_csv(data_dir / "experiment_assignment.csv")
    if assignment["customer_id"].duplicated().any():
        raise ValueError("Experiment assignment must have one row per customer")
    margin_hour, margin_band, store_costs = build_margin_tables(orders, nights, stores, costs)

    db = sqlite3.connect(":memory:")
    orders.to_sql("orders", db, index=False)
    nights.to_sql("store_nights", db, index=False)
    pd.DataFrame([{"gross_margin_on_goods": costs["gross_margin_on_goods"]}]).to_sql(
        "cost_parameters", db, index=False
    )
    assignment[["customer_id", "experiment_group"]].to_sql("assignment", db, index=False)
    scalar_stats = {key: value for key, value in stats.items()
                    if key in {"duplicate_rows", "utc_rows"}}
    pd.DataFrame([scalar_stats]).to_sql("raw_stats", db, index=False)
    pd.DataFrame(stats["audit_steps"]).to_sql("quality_audit", db, index=False)
    pd.DataFrame([{"summary_json": json.dumps(stats["audit_summary"])}]).to_sql(
        "quality_summary", db, index=False
    )
    margin_hour.to_sql("margin_by_city_hour", db, index=False)
    margin_band.to_sql("margin_by_city_band", db, index=False)
    store_costs.to_sql("store_night_costs_by_city", db, index=False)

    answer_margins = dict(db.execute(QUERIES[5]).fetchall())
    report_margins = {
        "day": db.execute(
            "SELECT ROUND(SUM(contribution_after_store_cost) / SUM(orders), 2) "
            "FROM margin_by_city_band WHERE hour_band = 'Day 04-23'"
        ).fetchone()[0],
        "night": db.execute(
            "SELECT ROUND(SUM(contribution_after_store_cost) / SUM(orders), 2) "
            "FROM margin_by_city_band WHERE hour_band = 'Night 00-03'"
        ).fetchone()[0],
    }
    if any(not math.isclose(answer_margins[period], report_margins[period], abs_tol=0.01)
           for period in report_margins):
        raise ValueError("Q6 margins do not reconcile to the city/hour margin report")

    answer_city_margins = dict(db.execute(QUERIES[6]).fetchall())
    report_city_margins = dict(db.execute(
        "SELECT city, ROUND(contribution_after_store_cost / orders, 2) "
        "FROM margin_by_city_band WHERE hour_band = 'Night 00-03'"
    ).fetchall())
    if any(not math.isclose(answer_city_margins[city], report_city_margins[city], abs_tol=0.01)
           for city in report_city_margins):
        raise ValueError("Q7 margins do not reconcile to the city/hour margin report")
    return db

def render_answers(db):
    lines = [
        "# Night Owl answers", "",
        "All dates and hours are IST. Since launch begins 28 September 2026.",
        "GMV and AOV use delivered order GMV before discounts. Refunds are linked to the original order.",
        "Contribution reverses refunded goods margin and charges all enabled store-nights",
        "through 22 November, including zero-order nights. Q7 lists cities from lowest to highest margin.",
        "Q10 counts repeated order IDs across all raw statuses. Q12 includes assigned users with zero orders.",
        "", "| Question | Answer | SQLite query |", "|---|---|---|",
    ]
    for number, (label, query) in enumerate(zip(LABELS, QUERIES), 1):
        cursor = db.execute(query)
        names = [col[0] for col in cursor.description]
        results = cursor.fetchall()
        answer = "<br>".join(", ".join(f"{name}={value}" for name, value in zip(names, row))
                             for row in results)
        sql = " ".join(query.split())
        lines.append(f"| {number}. {label} | {answer} | `{sql}` |")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--output", type=Path, help="Write the answer table to this file")
    parser.add_argument(
        "--report-dir", type=Path,
        default=Path(__file__).resolve().parent / "outputs" / "analysis",
        help="Directory for the data-quality and unit-economics CSV/JSON reports",
    )
    args = parser.parse_args()
    # Never allow the output to overwrite a source file.
    if args.output and args.output.resolve() in {
        (args.data_dir / name).resolve() for name in (
            "orders.csv", "customers.csv", "stores.csv", "riders.csv",
            "experiment_assignment.csv", "cost_sheet.json", "cost_rider_by_hour.csv",
            "README.md", "questions.md",
        )
    }:
        parser.error("Output must not overwrite a source file")
    db = build_database(args.data_dir)
    try:
        result = render_answers(db)
        write_analysis_reports(db, args.report_dir)
    finally:
        db.close()
    if args.output:
        args.output.write_text(result, encoding="utf-8")
    else:
        print(result)


if __name__ == "__main__":
    main()
