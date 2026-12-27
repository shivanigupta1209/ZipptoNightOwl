# Experiment readout and calendar matrix

`readout.py` analyzes the randomized free-delivery assignment using the assigned
customer as the unit. Users with no night orders remain in the denominator.
It reports conversion, night orders per assigned user, GMV per user, AOV per
order, variable contribution per user, and daytime orders per assigned user.
It also reports bootstrap 95% intervals, Welch tests for user-level outcomes,
pre-period behavior and city balance checks, plus descriptive week-by-week
effects. `DAYTIME_SPILLOVER.md` is generated with the randomized treatment
effect on daytime order frequency.

```powershell
python experiments/calendar_matrix.py
python experiments/readout.py
```

Outputs are written to `outputs/experiment/`. Shared night-store fixed costs
are shown separately from arm-level variable contribution because those costs
are common to both randomly assigned groups. Weekly results are descriptive
checks for novelty or decay, not eight separate confirmatory experiments.

The daytime order comparison is an intent-to-treat estimate, so it tests
whether assignment to free delivery changed daytime ordering. The separate
night-user cohort comparison in `bonus/` is descriptive because cohort
membership is determined by post-launch night behavior.

## Weekend and holiday adjustment

The calendar matrix covers 3 August through 20 December 2026 for Bengaluru,
Gurugram, Hyderabad, and Mumbai. It includes weekday, weekend, local state
public-holiday flags and holiday names. The period covers the source data and
the full four-week forecast horizon. Public-office holiday calendars are a
proxy for local demand events and may not match every customer's observance.

The weekend and holiday feature request came from the project owner. The
existing forecast encoded day of week but did not have explicit weekend or
holiday flags. The calendar matrix makes those effects available for the
forecast and for experiment diagnostics.

Holiday dates were compiled from official state calendar sources:

- Telangana State Portal, [2026 calendar](https://www.telangana.gov.in/downloads/calendar-2026/)
- Government of Haryana, [2026 public-holiday notification](https://csharyana.gov.in/WriteReadData/Instructions/Human-Resources-I/15689.pdf)
- Maharashtra Government, [2026 public-holiday notification](https://maharashtra.gov.in/site/Upload/pdf/Public-Holiday-2026.pdf)
- Karnataka Government, DPAR notification No. DPAR 16 HHL 2025 (17 November 2025), as surfaced in the [Karnataka holiday notification](https://www.encompliancehr.com/wp-content/uploads/2025/11/Karnataka-List-of-Holidays-2026.pdf)

The calendars are government-office lists, not a direct measurement of
customer behavior. Check for later local amendments and treat the flags as
candidate controls, not proof that a holiday changes demand.
