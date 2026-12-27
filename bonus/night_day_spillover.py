"""Describe daytime ordering before and after launch for night-order cohorts."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
LAUNCH = pd.Timestamp("2026-09-28")
WINDOW_DAYS = 56
BOOTSTRAPS = 2000
SEED = 20261227


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs" / "bonus")
    parser.add_argument("--bootstraps", type=int, default=BOOTSTRAPS)
    args = parser.parse_args()

    sys.path.insert(0, str(args.data_dir.resolve()))
    import analyze

    db = analyze.build_database(args.data_dir)
    try:
        orders = pd.read_sql_query("SELECT * FROM orders", db)
    finally:
        db.close()

    orders["placed_ist"] = pd.to_datetime(orders["placed_ist"])
    pre_start = LAUNCH - pd.Timedelta(days=WINDOW_DAYS)
    post_end = LAUNCH + pd.Timedelta(days=WINDOW_DAYS)
    pre_day = orders.loc[
        orders["placed_ist"].ge(pre_start)
        & orders["placed_ist"].lt(LAUNCH)
        & orders["period"].eq("day")
    ]
    post = orders.loc[orders["placed_ist"].ge(LAUNCH) & orders["placed_ist"].lt(post_end)]
    post_day = post.loc[post["period"].eq("day")]
    post_night = post.loc[post["period"].eq("night")]

    assignment = pd.read_csv(args.data_dir / "experiment_assignment.csv")
    customers = pd.read_csv(args.data_dir / "customers.csv")
    customers["city"] = customers["city"].map(analyze.canonical_city)
    users = assignment.merge(
        customers[["customer_id", "city"]], on="customer_id", validate="one_to_one"
    )
    for frame, output_name in (
        (pre_day, "pre_day_orders"),
        (post_day, "post_day_orders"),
        (post_night, "night_orders"),
    ):
        counts = frame.groupby("customer_id").size().rename(output_name)
        users = users.join(counts, on="customer_id")
        users[output_name] = users[output_name].fillna(0).astype(int)

    users["night_user"] = users["night_orders"].gt(0)
    # Both comparison periods are 56 days, so divide by two for a 28-day rate.
    users["pre_day_orders_per_28d"] = users["pre_day_orders"] / 2
    users["post_day_orders_per_28d"] = users["post_day_orders"] / 2
    users["change_day_orders_per_28d"] = (
        users["post_day_orders_per_28d"] - users["pre_day_orders_per_28d"]
    )

    cohort = users.groupby("night_user", as_index=False).agg(
        assigned_users=("customer_id", "size"),
        pre_day_orders_per_user_per_28d=("pre_day_orders_per_28d", "mean"),
        post_day_orders_per_user_per_28d=("post_day_orders_per_28d", "mean"),
        mean_change_per_user_per_28d=("change_day_orders_per_28d", "mean"),
    )
    cohort["night_user"] = cohort["night_user"].map(
        {True: "Placed a night order", False: "No night order"}
    )

    rng = np.random.default_rng(SEED)
    night_changes = users.loc[users["night_user"], "change_day_orders_per_28d"].to_numpy()
    no_night_changes = users.loc[~users["night_user"], "change_day_orders_per_28d"].to_numpy()
    observed_diff = float(night_changes.mean() - no_night_changes.mean())
    draws = np.empty(args.bootstraps)
    for index in range(args.bootstraps):
        night_sample = rng.choice(night_changes, size=len(night_changes), replace=True)
        no_night_sample = rng.choice(no_night_changes, size=len(no_night_changes), replace=True)
        draws[index] = night_sample.mean() - no_night_sample.mean()
    ci_low, ci_high = np.quantile(draws, [0.025, 0.975])

    by_city = users.groupby(["city", "night_user"], as_index=False).agg(
        assigned_users=("customer_id", "size"),
        pre_day_orders_per_user_per_28d=("pre_day_orders_per_28d", "mean"),
        post_day_orders_per_user_per_28d=("post_day_orders_per_28d", "mean"),
        mean_change_per_user_per_28d=("change_day_orders_per_28d", "mean"),
    )
    by_city["night_user"] = by_city["night_user"].map(
        {True: "Placed a night order", False: "No night order"}
    )

    summary = {
        "pre_window": [pre_start.strftime("%Y-%m-%d"), (LAUNCH - pd.Timedelta(days=1)).strftime("%Y-%m-%d")],
        "post_window": [LAUNCH.strftime("%Y-%m-%d"), (post_end - pd.Timedelta(days=1)).strftime("%Y-%m-%d")],
        "unit": "delivered daytime orders per assigned user per 28 days",
        "night_user_definition": "At least one cleaned delivered order from 00:00 through 03:59 IST during the post-launch window",
        "difference_in_daytime_order_change_night_users_minus_others": observed_diff,
        "bootstrap_95_ci": [float(ci_low), float(ci_high)],
        "bootstrap_resamples": args.bootstraps,
        "seed": SEED,
        "interpretation": "Descriptive association only. Cohorts are defined by post-launch night behavior, so differences do not establish that night ordering caused daytime changes.",
    }

    args.output_dir.mkdir(parents=True, exist_ok=True)
    cohort.to_csv(args.output_dir / "night_day_spillover.csv", index=False)
    by_city.to_csv(args.output_dir / "night_day_spillover_by_city.csv", index=False)
    (args.output_dir / "night_day_spillover_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    report = [
        "# Do night users also order during the day?",
        "",
        f"Comparison windows: {summary['pre_window'][0]}–{summary['pre_window'][1]} before launch and {summary['post_window'][0]}–{summary['post_window'][1]} after launch. Both windows are 56 days.",
        "",
        "Night users are customers with at least one delivered order from 00:00 to 03:59 IST after launch. Daytime orders are 04:00–23:59 IST. Rates are expressed per assigned customer per 28 days, including customers with zero daytime orders.",
        "",
        "The table compares each cohort's daytime order rate before and after launch. The difference-in-changes compares the night-user cohort's change with the change among customers who placed no night order.",
        "",
        "| Cohort | Assigned users | Pre daytime orders / user / 28d | Post daytime orders / user / 28d | Change |",
        "|---|---:|---:|---:|---:|",
    ]
    for row in cohort.itertuples(index=False):
        report.append(
            f"| {row.night_user} | {row.assigned_users:,} | {row.pre_day_orders_per_user_per_28d:.3f} | {row.post_day_orders_per_user_per_28d:.3f} | {row.mean_change_per_user_per_28d:+.3f} |"
        )
    report.extend([
        "",
        f"Difference in changes, night users minus others: **{observed_diff:+.3f} daytime orders per user per 28 days** (user-level bootstrap 95% CI {ci_low:+.3f} to {ci_high:+.3f}).",
        "",
        "This is descriptive, not causal. The cohorts are defined by night behavior during the same post-launch period, so customer activity and selection can explain the difference. The randomized free-delivery comparison of daytime orders is reported separately in the experiment readout.",
        "",
        "City-level results are in `night_day_spillover_by_city.csv`.",
    ])
    (args.output_dir / "NIGHT_DAY_SPILLOVER.md").write_text(
        "\n".join(report) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
