# Zippto Night Owl dataset (v1.1)

India AI Open, Round 2, Data Analyst (Build).

**Live dashboard:** [Zippto Night Owl report](https://shivanigupta1209-zipptonightowl-bonusask-data-fkdbmi.streamlit.app/)

**Submission report:** [12 answers and CFO memo](submission_report.md)

The dashboard is hosted on Streamlit Community Cloud. Its app entry point is
`bonus/ask_data.py`.

## Three-line submission description

An interactive report evaluates Zippto’s midnight–4 AM launch, city economics, service levels, and randomized free-delivery experiment.  
Built from cleaned order data with SQL/Python audits, user-level confidence intervals, a four-week forecast, and a filterable Streamlit dashboard.  
Next, I would test targeted fees and store coverage longer, using contribution and retention thresholds before expanding.

- `orders.csv`: about 340,000 raw order rows over 16 weeks (from 3 August 2026), with promo codes, delivery fees, promised and delivered minutes, refunds (negative rows, status REFUNDED) and real-world mess: duplicates, city spellings, UTC and IST timestamps mixed (`source_system`), test orders.
- `customers.csv`, `stores.csv`, `riders.csv`: dimensions.
- `experiment_assignment.csv`: each customer's group (`free_delivery` or `control`) for the night free-delivery experiment.
- `cost_sheet.json`, `cost_rider_by_hour.csv`: margin, packaging, night store and rider costs.
- `questions.md`: the 12 business questions and the definitions to use.

v1.1 adds `questions.md` and this README. The data files are unchanged from v1.

## M1 data-quality audit and M2 unit economics

Run python analyze.py from the repository root to print the 12 answers and
create the data-quality and city/hour margin tables under outputs/analysis/.
The methodology and output definitions are documented in
analysis_reports/README.md.

The one-page CFO recommendation is in [analysis_reports/CFO_MEMO.md](analysis_reports/CFO_MEMO.md).

## Experiment and bonus analysis

Run `python experiments/readout.py` for the assigned-user experiment analysis,
including the daytime order spillover effect. Run
`python bonus/night_day_spillover.py` for the descriptive pre/post daytime
ordering comparison between night users and other assigned customers. The
four-week forecast and its holdout comparison are under `forecasting/` and
`outputs/forecast/`.

Before refreshing the portable Power BI model, close Power BI Desktop and run
`python analysis_reports/build_model_fact.py`. It rebuilds the customer-level
fact, embeds it in the PBIP model, and supplies filter-aware on-time and night
repeat measures alongside orders, GMV, AOV, and contribution.
