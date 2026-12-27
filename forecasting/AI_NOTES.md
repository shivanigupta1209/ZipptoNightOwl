# AI use and verification note

AI assistance drafted the forecast and experiment analysis code. The user
suggested adding weekend and holiday effects. That suggestion was incorporated
as explicit calendar fields and checked against city/state public-holiday
calendars.

## Example of an AI-generated mistake and its check

The first weekly experiment table showed zero assigned users in every week.
The assistant found that a one-index reindex had dropped group labels, replaced
it with a customer-by-week cross join, and reran the analysis. The corrected
table shows all 20,902 control and 21,098 free-delivery users in each week's
denominator, including users with zero orders. The first forecast report also
miscounted training days as two Boolean values. That count was corrected and
verified as 42 distinct days.

The user should review the methodology and be ready to explain these checks in
the walkthrough. The calendar-aware LSTM scored worse than the seasonal-naive
baseline on the single two-week holdout, so the forecast output selects the
baseline and treats the LSTM as an exploratory comparison.
