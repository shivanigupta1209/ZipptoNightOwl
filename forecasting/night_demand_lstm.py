"""Forecast nightly delivered orders by city with a small LSTM and baseline.

Usage from the repository root:
    python forecasting/night_demand_lstm.py
    python forecasting/night_demand_lstm.py --epochs 80 --output-dir outputs/forecast

This is an exploratory bonus analysis. Eight post-launch weeks are a small
sample, so compare the neural model with the seasonal-naive baseline before
using the forecast for a business decision.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from torch import nn
from torch.utils.data import DataLoader, TensorDataset

ROOT = Path(__file__).resolve().parents[1]
LAUNCH = pd.Timestamp("2026-09-28")
END_EXCLUSIVE = pd.Timestamp("2026-11-23")
CITY_NAMES = ["Bengaluru", "Gurugram", "Hyderabad", "Mumbai"]
LOOKBACK = 7


def make_panel(data_dir: Path) -> pd.DataFrame:
    """Use the project's existing cleaning pipeline and retain zero-order days."""
    sys.path.insert(0, str(data_dir.resolve()))
    import analyze  # local project module

    db = analyze.build_database(data_dir)
    try:
        rows = pd.read_sql_query(
            """SELECT city, substr(placed_ist, 1, 10) AS date, COUNT(*) AS orders
               FROM orders
               WHERE placed_ist >= ? AND period = 'night'
               GROUP BY city, substr(placed_ist, 1, 10)""",
            db,
            params=(LAUNCH.strftime("%Y-%m-%d %H:%M:%S"),),
        )
    finally:
        db.close()

    days = pd.date_range(LAUNCH, END_EXCLUSIVE - pd.Timedelta(days=1), freq="D")
    index = pd.MultiIndex.from_product([days, CITY_NAMES], names=["date", "city"])
    panel = rows.assign(date=pd.to_datetime(rows["date"])).set_index(["date", "city"])
    panel = panel.reindex(index, fill_value=0).reset_index()
    calendar = pd.read_csv(data_dir / "experiments" / "calendar_matrix.csv", parse_dates=["date"])
    panel = panel.merge(calendar[["date", "city", "is_weekend", "is_public_holiday"]],
                        on=["date", "city"], how="left", validate="one_to_one")
    panel[["is_weekend", "is_public_holiday"]] = panel[["is_weekend", "is_public_holiday"]].fillna(0)
    panel["orders"] = panel["orders"].astype(float)
    return panel.sort_values(["city", "date"]).reset_index(drop=True)


def features_for_day(day: pd.Timestamp, city: str, count: float, scale: float,
                     is_weekend: int, is_public_holiday: int) -> np.ndarray:
    weekday = np.eye(7, dtype=np.float32)[day.weekday()]
    city_code = np.eye(len(CITY_NAMES), dtype=np.float32)[CITY_NAMES.index(city)]
    calendar_flags = np.asarray([is_weekend, is_public_holiday], dtype=np.float32)
    return np.concatenate(([count / scale], city_code, weekday, calendar_flags)).astype(np.float32)


def training_examples(panel: pd.DataFrame, cutoff: pd.Timestamp, scale: float):
    xs, ys = [], []
    by_city = {city: frame.sort_values("date") for city, frame in panel.groupby("city")}
    for city, frame in by_city.items():
        dates = frame["date"].tolist()
        values = frame["orders"].to_numpy(dtype=float)
        for end in range(LOOKBACK, len(frame)):
            target_date = dates[end]
            if target_date >= cutoff:
                continue
            seq = [features_for_day(dates[i], city, values[i], scale,
                                    int(frame.iloc[i]["is_weekend"]),
                                    int(frame.iloc[i]["is_public_holiday"]))
                   for i in range(end - LOOKBACK, end)]
            xs.append(seq)
            ys.append(values[end] / scale)
    if not xs:
        raise ValueError("Not enough history to construct LSTM training windows")
    return torch.tensor(np.asarray(xs)), torch.tensor(np.asarray(ys), dtype=torch.float32)


class NightLSTM(nn.Module):
    def __init__(self, input_size: int = 14, hidden_size: int = 16):
        super().__init__()
        self.lstm = nn.LSTM(input_size=input_size, hidden_size=hidden_size, batch_first=True)
        self.head = nn.Sequential(nn.Linear(hidden_size, 8), nn.ReLU(), nn.Linear(8, 1))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        sequence, _ = self.lstm(x)
        return self.head(sequence[:, -1, :]).squeeze(-1)


def fit_model(panel: pd.DataFrame, cutoff: pd.Timestamp, scale: float,
              epochs: int, seed: int) -> NightLSTM:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    x, y = training_examples(panel, cutoff, scale)
    model = NightLSTM()
    optimizer = torch.optim.Adam(model.parameters(), lr=0.01, weight_decay=1e-4)
    loss_fn = nn.SmoothL1Loss()
    loader = DataLoader(TensorDataset(x, y), batch_size=min(32, len(y)), shuffle=True)
    model.train()
    for _ in range(epochs):
        for batch_x, batch_y in loader:
            optimizer.zero_grad()
            loss = loss_fn(model(batch_x), batch_y)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
            optimizer.step()
    return model.eval()


def recursive_forecast(model: NightLSTM, history: pd.DataFrame, future_days: pd.DatetimeIndex,
                       scale: float, calendar: pd.DataFrame) -> pd.DataFrame:
    result = []
    calendar_lookup = calendar.set_index(["date", "city"])
    for city in CITY_NAMES:
        city_hist = history.loc[history["city"].eq(city)].sort_values("date")
        dates = city_hist["date"].tolist()
        values = city_hist["orders"].astype(float).tolist()
        if len(values) < LOOKBACK:
            raise ValueError(f"Need at least {LOOKBACK} observations for {city}")
        for day in future_days:
            seq = np.stack([features_for_day(
                dates[-LOOKBACK + i], city, values[-LOOKBACK + i], scale,
                int(city_hist.iloc[-LOOKBACK + i]["is_weekend"]),
                int(city_hist.iloc[-LOOKBACK + i]["is_public_holiday"]))
                for i in range(LOOKBACK)])
            day_flags = calendar_lookup.loc[(day, city)]
            with torch.no_grad():
                pred = max(0.0, float(model(torch.tensor(seq[None, :, :])).item() * scale))
            result.append({"date": day, "city": city, "lstm_orders": pred,
                           "is_weekend": int(day_flags["is_weekend"]),
                           "is_public_holiday": int(day_flags["is_public_holiday"]),
                           "holiday_name": day_flags["holiday_name"]})
            dates.append(day)
            values.append(pred)
    return pd.DataFrame(result)


def seasonal_naive(history: pd.DataFrame, future_days: pd.DatetimeIndex,
                   output_col: str) -> pd.DataFrame:
    result = []
    for city, frame in history.groupby("city"):
        frame = frame.sort_values("date")
        values = frame["orders"].astype(float).tolist()
        for day in future_days:
            pred = values[-7]
            result.append({"date": day, "city": city, output_col: pred})
            values.append(pred)
    return pd.DataFrame(result)


def metrics(actual: np.ndarray, predicted: np.ndarray) -> dict[str, float]:
    error = predicted - actual
    denom = float(np.abs(actual).sum())
    return {
        "mae": float(np.abs(error).mean()),
        "rmse": float(np.sqrt(np.square(error).mean())),
        "wape_pct": float(100 * np.abs(error).sum() / denom) if denom else float("nan"),
    }


def run(data_dir: Path, output_dir: Path, epochs: int, seed: int) -> dict:
    panel = make_panel(data_dir)
    calendar = pd.read_csv(data_dir / "experiments" / "calendar_matrix.csv", parse_dates=["date"])
    unique_days = pd.DatetimeIndex(sorted(panel["date"].unique()))
    # Hold out the last two weeks for a simple out-of-time comparison.
    validation_days = unique_days[-14:]
    validation_start = validation_days[0]
    scale = max(1.0, float(panel.loc[panel["date"] < validation_start, "orders"].quantile(.95)))

    model = fit_model(panel, validation_start, scale, epochs, seed)
    validation_history = panel.loc[panel["date"] < validation_start]
    lstm_validation = recursive_forecast(model, validation_history, validation_days, scale, calendar)
    baseline_validation = seasonal_naive(validation_history, validation_days, "baseline_orders")
    actual = panel.loc[panel["date"].isin(validation_days), ["date", "city", "orders"]]
    validation = actual.merge(lstm_validation, on=["date", "city"]).merge(
        baseline_validation, on=["date", "city"])
    validation["lstm_orders"] = validation["lstm_orders"].round().clip(lower=0)
    validation["baseline_orders"] = validation["baseline_orders"].round().clip(lower=0)
    scores = {
        "lstm": metrics(validation["orders"].to_numpy(), validation["lstm_orders"].to_numpy()),
        "seasonal_naive": metrics(validation["orders"].to_numpy(), validation["baseline_orders"].to_numpy()),
    }

    # Refit on all available post-launch days, then forecast the next 28 days.
    future_days = pd.date_range(unique_days[-1] + pd.Timedelta(days=1), periods=28, freq="D")
    final_scale = max(1.0, float(panel["orders"].quantile(.95)))
    final_model = fit_model(panel, future_days[0], final_scale, epochs, seed)
    lstm_forecast = recursive_forecast(final_model, panel, future_days, final_scale, calendar)
    baseline_forecast = seasonal_naive(panel, future_days, "baseline_orders")
    forecast = lstm_forecast.merge(baseline_forecast, on=["date", "city"], validate="one_to_one")
    selected_method = min(scores, key=lambda name: scores[name]["wape_pct"])
    selected_column = "lstm_orders" if selected_method == "lstm" else "baseline_orders"
    forecast["forecast_orders"] = forecast[selected_column].round().clip(lower=0).astype(int)
    forecast["forecast_method"] = selected_method

    output_dir.mkdir(parents=True, exist_ok=True)
    panel.to_csv(output_dir / "night_demand_history.csv", index=False)
    validation.to_csv(output_dir / "validation_comparison.csv", index=False)
    forecast.to_csv(output_dir / "night_demand_forecast_4_weeks.csv", index=False)
    report = {
        "model": "small per-city LSTM with weekday, weekend, public-holiday, and city indicators",
        "calendar_flags": ["is_weekend", "is_public_holiday"],
        "selected_forecast_method": selected_method,
        "training_days": int(panel.loc[panel["date"] < validation_start, "date"].nunique()),
        "validation_days": len(validation_days),
        "forecast_days": len(future_days),
        "seed": seed,
        "epochs": epochs,
        "metrics_orders_per_city_day": scores,
        "caution": "Only eight post-launch weeks are available. Treat this as exploratory and prefer the seasonal baseline if it scores better.",
    }
    (output_dir / "forecast_metrics.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs" / "forecast")
    parser.add_argument("--epochs", type=int, default=60)
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()
    if args.epochs < 1:
        parser.error("--epochs must be positive")
    report = run(args.data_dir, args.output_dir, args.epochs, args.seed)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

