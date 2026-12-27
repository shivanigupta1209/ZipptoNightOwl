# Night demand forecast (exploratory bonus)

This module forecasts daily midnight-to-4 AM delivered order counts by city for
four weeks. It reuses `analyze.py` so the time zone, duplicate, test-order,
refund-row, and city-cleaning rules match the core analysis.

## Run

From the repository root:

```powershell
python forecasting/night_demand_lstm.py
```

Outputs go to `outputs/forecast/`:

- `night_demand_history.csv` — cleaned post-launch city/day counts, including zero-order days
- `validation_comparison.csv` — actuals, LSTM predictions, and seasonal-naive predictions for the final 14 days
- `night_demand_forecast_4_weeks.csv` — 28-day LSTM forecast by city
- `forecast_metrics.json` — MAE, RMSE, and WAPE for both models on the held-out period

## Model and limits

The candidate LSTM uses seven previous days of counts, weekday indicators,
city indicators, and explicit weekend and local-public-holiday flags from the
experiments/calendar_matrix.csv file. Predictions are recursive, so each forecast is fed into the next
step. The seasonal-naive baseline repeats the count from seven days earlier.

There are only eight weeks of post-launch observations. That is very little
training data for deep learning. The calendar-aware LSTM scored worse than the
seasonal baseline on the two-week holdout, so the four-week output selects the
seasonal-naive forecast. Both candidates and the selected method are retained
in the forecast CSV and metrics JSON. The 14-day holdout
is only one time period and does not establish robust performance across
seasons or promotions.
