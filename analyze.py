"""Answer the 12 Night Owl questions. Reads source files without modifying them.

Run with Python 3 and pandas 2.x: python analyze.py
The generated answers.md contains each result and its executable SQLite query.
"""

import argparse
import json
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
    """Deduplicate all statuses, then attach refunds to delivered orders."""
    stats = {
        "duplicate_rows": int(raw["order_id"].duplicated().sum()),
        "utc_rows": int(raw["created_at"].str.endswith("Z", na=False).sum()),
    }
    # Prefer app copies when an order appears in both systems.
    rows = raw.assign(_priority=raw["source_system"].ne("app").astype(int))
    rows = rows.sort_values("_priority", kind="stable").drop_duplicates("order_id").copy()
    rows["placed_ist"] = ist_timestamps(rows)
    rows["city"] = rows["city"].map(canonical_city)
    refunds = rows.loc[rows["status"].eq("REFUNDED") & ~rows["is_test"]].copy()
    if not refunds["order_id"].str.endswith("-R").all():
        raise ValueError("Unexpected refund ID format")
    refunds["original_id"] = refunds["order_id"].str.removesuffix("-R")
    refund_amounts = (-refunds.groupby("original_id")["gmv"].sum()).rename("refund_gmv")
    orders = rows.loc[rows["status"].eq("DELIVERED") & ~rows["is_test"]].copy()
    orders = orders.join(refund_amounts, on="order_id")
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
    columns = ["order_id", "customer_id", "store_id", "city", "placed_ist", "period",
               "gmv", "refund_gmv", "delivered_minutes", "promised_minutes",
               "net_revenue", "variable_margin"]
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
    f"""SELECT period, ROUND((SUM(variable_margin) - CASE WHEN period = 'night'
        THEN (SELECT SUM(cost) FROM store_nights) ELSE 0 END) / COUNT(*), 2) AS margin_per_order
        FROM orders WHERE {SINCE} GROUP BY period ORDER BY period""",
    f"""SELECT city, ROUND((SUM(variable_margin) -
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


def build_database(data_dir):
    costs = json.loads((data_dir / "cost_sheet.json").read_text(encoding="utf-8"))
    hourly = pd.read_csv(data_dir / "cost_rider_by_hour.csv").set_index("hour")["rider_cost_per_order"]
    raw = pd.read_csv(data_dir / "orders.csv")
    orders, stats = clean_orders(raw, hourly, costs)
    nights = store_nights(pd.read_csv(data_dir / "stores.csv"), costs)
    assignment = pd.read_csv(data_dir / "experiment_assignment.csv")
    if assignment["customer_id"].duplicated().any():
        raise ValueError("Experiment assignment must have one row per customer")
    db = sqlite3.connect(":memory:")
    orders.to_sql("orders", db, index=False)
    nights.to_sql("store_nights", db, index=False)
    assignment[["customer_id", "experiment_group"]].to_sql("assignment", db, index=False)
    pd.DataFrame([stats]).to_sql("raw_stats", db, index=False)
    return db


def render_answers(db):
    lines = [
        "# Night Owl answers", "",
        "All dates and hours are IST. Since launch begins 28 September 2026.",
        "GMV and AOV use delivered order GMV before discounts. Refunds are linked to the original order.",
        "Contribution uses the cost sheet's net revenue formula, with all enabled store-nights charged",
        "through 22 November, including zero-order nights. Q7 lists all cities in ascending order.",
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
    finally:
        db.close()
    if args.output:
        args.output.write_text(result, encoding="utf-8")
    else:
        print(result)


if __name__ == "__main__":
    main()
