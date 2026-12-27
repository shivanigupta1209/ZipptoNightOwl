# Bonus analyses and ask-the-data app

## Daytime behavior among night users

Run from the project root:

```powershell
python bonus/night_day_spillover.py
```

The analysis compares each assigned customer's daytime order rate in the 56
days before launch with the 56 days after launch. Rates are reported per 28
days. A night user is defined as a customer with at least one cleaned delivered
order from 00:00 through 03:59 IST in the post-launch window. The output
includes overall cohort rates, city-level rates, and a user-bootstrap interval
for the difference in cohort changes.

This cohort result is descriptive. Since night-user status is determined after
launch, it cannot show that night orders caused daytime orders to change. The
experiment readout separately estimates the randomized free-delivery offer's
effect on daytime orders per assigned user.

Outputs are written to `outputs/bonus/`:

- `NIGHT_DAY_SPILLOVER.md` — short results report
- `night_day_spillover.csv` — overall cohort comparison
- `night_day_spillover_by_city.csv` — city-level comparison
- `night_day_spillover_summary.json` — definitions and bootstrap result

## Ask the data

Install Streamlit in the project environment, then launch the local chat:

```powershell
python -m pip install streamlit
python analysis_reports/build_model_fact.py
python -m streamlit run bonus/ask_data.py
```

The chat answers supported metric questions from the same cleaned report fact
used by the Power BI model. It recognizes city aliases, week numbers, day/night,
and experiment group filters. It shows the applied scope with every answer and
asks for a supported metric when it cannot identify one. It does not generate
SQL or invent values.

## Forecast

The four-week city forecast is in `outputs/forecast/`. Its seasonal-naive
method is selected because it beat the calendar-aware LSTM on the 14-day
holdout. The short history means the forecast should guide capacity planning,
not be treated as a precise commitment.
