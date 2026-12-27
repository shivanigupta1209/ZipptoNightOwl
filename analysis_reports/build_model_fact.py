"""Build the compact, filterable post-launch order fact used by report_work."""
from __future__ import annotations

import argparse
import base64
import gzip
import json
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
LAUNCH = pd.Timestamp("2026-09-28")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT)
    parser.add_argument(
        "--output", type=Path,
        default=ROOT / "outputs" / "report" / "order_activity.csv",
    )
    args = parser.parse_args()

    sys.path.insert(0, str(args.data_dir.resolve()))
    import analyze

    db = analyze.build_database(args.data_dir)
    try:
        orders = pd.read_sql_query("SELECT * FROM orders", db)
    finally:
        db.close()

    orders["placed_ist"] = pd.to_datetime(orders["placed_ist"])
    orders = orders.loc[orders["placed_ist"].ge(LAUNCH)].copy()
    assignment = pd.read_csv(args.data_dir / "experiment_assignment.csv")
    if assignment["customer_id"].duplicated().any():
        raise ValueError("Experiment assignment must have one row per customer")
    orders = orders.merge(
        assignment[["customer_id", "experiment_group"]],
        on="customer_id", how="left", validate="many_to_one",
    )
    if orders["experiment_group"].isna().any():
        raise ValueError("Post-launch orders are missing experiment assignments")

    orders["date"] = orders["placed_ist"].dt.normalize()
    orders["week_start"] = LAUNCH + pd.to_timedelta(
        ((orders["date"] - LAUNCH).dt.days // 7) * 7, unit="D"
    )
    orders["hour_band"] = orders["hour"].map(
        lambda h: "Night 00-03" if h < 4 else "Day 04-23"
    )
    orders["on_time_order"] = (
        orders["delivered_minutes"].notna()
        & orders["promised_minutes"].notna()
        & orders["delivered_minutes"].le(orders["promised_minutes"])
    ).astype("int64")
    orders["timed_order"] = orders["delivered_minutes"].notna().astype("int64")
    orders["net_gmv"] = orders["gmv"] - orders["refund_gmv"]
    # Use the cost sheet's goods-margin rate to reverse refunded goods margin.
    costs = json.loads((args.data_dir / "cost_sheet.json").read_text(encoding="utf-8"))
    orders["contribution_after_refunds"] = (
        orders["variable_margin"]
        - costs["gross_margin_on_goods"] * orders["refund_gmv"]
    )

    group_columns = [
        "city", "week_start", "date", "hour", "hour_band",
        "experiment_group", "customer_id",
    ]
    fact = orders.groupby(
        group_columns,
        as_index=False, observed=True,
    ).agg(
        orders=("order_id", "size"),
        on_time_orders=("on_time_order", "sum"),
        timed_orders=("timed_order", "sum"),
        gmv=("gmv", "sum"),
        net_gmv=("net_gmv", "sum"),
        refund_gmv=("refund_gmv", "sum"),
        discount=("discount", "sum"),
        delivery_fee=("delivery_fee", "sum"),
        contribution_after_refunds=("contribution_after_refunds", "sum"),
    )
    stores = pd.read_csv(args.data_dir / "stores.csv")
    city_cost = analyze.store_nights(stores, costs).groupby(
        ["city", "night_date"], as_index=False
    )["cost"].sum().rename(columns={"night_date": "date", "cost": "night_store_cost"})
    city_cost["date"] = pd.to_datetime(city_cost["date"])
    night_orders_by_day = fact.loc[fact["hour"].lt(4)].groupby(
        ["city", "date"], as_index=False
    )["orders"].sum().rename(columns={"orders": "night_orders_city_day"})
    fact = fact.merge(city_cost, on=["city", "date"], how="left", validate="many_to_one")
    fact = fact.merge(
        night_orders_by_day,
        on=["city", "date"], how="left", validate="many_to_one",
    )
    fact["store_night_cost_allocated"] = 0.0
    is_night = fact["hour"].lt(4)
    fact.loc[is_night, "store_night_cost_allocated"] = (
        fact.loc[is_night, "night_store_cost"]
        * fact.loc[is_night, "orders"]
        / fact.loc[is_night, "night_orders_city_day"]
    )
    fact["contribution_after_store_cost"] = (
        fact["contribution_after_refunds"] - fact["store_night_cost_allocated"]
    )
    fact = fact.drop(columns=["night_store_cost", "night_orders_city_day"])
    fact = fact.sort_values(
        ["city", "week_start", "date", "hour", "experiment_group"]
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    fact.to_csv(args.output, index=False, date_format="%Y-%m-%d")

    # Keep the portable PBIP snapshot in sync with the generated customer-level fact.
    model_path = (
        args.data_dir / "report_work.SemanticModel" / "definition" / "tables"
        / "OrderActivity.tmdl"
    )
    if model_path.exists():
        compressed = gzip.compress(args.output.read_bytes(), mtime=0)
        encoded = base64.b64encode(compressed).decode("ascii")
        types = {
            "city": "type text",
            "week_start": "type date",
            "date": "type date",
            "hour": "Int64.Type",
            "hour_band": "type text",
            "experiment_group": "type text",
            "customer_id": "type text",
            "orders": "Int64.Type",
            "on_time_orders": "Int64.Type",
            "timed_orders": "Int64.Type",
            "gmv": "type number",
            "net_gmv": "type number",
            "refund_gmv": "type number",
            "discount": "type number",
            "delivery_fee": "type number",
            "contribution_after_refunds": "type number",
            "store_night_cost_allocated": "type number",
            "contribution_after_store_cost": "type number",
        }
        type_steps = ", ".join(
            "{{\"{}\", {}}}".format(column, data_type)
            for column, data_type in types.items()
        )
        partition = (
	"\tpartition OrderActivity = m\n"
            "\t\tmode: import\n"
            "\t\tsource = let Source = Csv.Document(Binary.Decompress(Binary.FromText(\"{}\", BinaryEncoding.Base64), Compression.GZip), [Delimiter=\",\", Columns={}, Encoding=65001, QuoteStyle=QuoteStyle.Csv]), Promoted = Table.PromoteHeaders(Source, [PromoteAllScalars=true]), Typed = Table.TransformColumnTypes(Promoted, {{{}}}) in Typed\n"
        ).format(encoded, len(types), type_steps)
        model_text = model_path.read_text(encoding="utf-8")
        match = re.search(
            r"(?m)^[ \t]*partition[ \t]+OrderActivity[ \t]*=[ \t]*m[ \t]*(?:\r?\n|$)",
            model_text,
        )
        if not match:
            raise ValueError(f"Could not find OrderActivity partition in {model_path}")
        model_path.write_text(model_text[:match.start()] + partition, encoding="utf-8")

    print(
        f"Wrote {len(fact):,} customer/city/week/date/hour/experiment rows; "
        f"{fact['orders'].sum():,} post-launch orders; "
        f"groups={', '.join(sorted(fact['experiment_group'].unique()))}."
    )


if __name__ == "__main__":
    main()
