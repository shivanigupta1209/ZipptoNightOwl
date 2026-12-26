# AI use and verification note

AI assistance was used to draft the forecasting module and its documentation.
The model reuses the repository's cleaning pipeline, and its predictions are
compared against a seasonal-naive baseline on a time-ordered holdout.

## A concrete AI-generated mistake found during checking

The first forecast report calculated `training_days` by counting the unique
values of a Boolean date comparison. That always reports at most two values
(`True` and `False`) and incorrectly printed 2, even though the model had six
weeks of training history. I noticed the mismatch in the run output and fixed
the calculation to count distinct dates in the training subset. The forecast
was rerun after the correction and the reported training window is now 42 days.

## Limits

The LSTM's validation WAPE was 7.42% versus 7.61% for the seasonal-naive
baseline in a single 14-day holdout. The small difference is not enough to
claim that the LSTM is reliably better. There are only eight post-launch weeks,
so the forecast is exploratory and should be checked against more future data.
