# Metric definitions

One set of definitions, shared by `scripts/dayflow.py` and by anyone computing by
hand. They are the DayFlow app's own definitions (its SQL functions and
`insights.ts`). If you compute without the script, follow this page step by step
and say so in the report.

## Days, periods and rounding

- **Local Day**: midnight to midnight in `settings.timezone`. An entry that crosses
  midnight is split, so 22:30-01:30 gives 90 minutes to each day.
- **Running entry**: counts up to now.
- **Week**: the 7 days starting on `week_starts_on` that contain the chosen date.
  **Month**: the calendar month. **All**: from the earlier of file creation and the
  first entry, to today.
- A period that has not finished is cut at today (`cutAtToday`); say "so far".
- **Rounding**: each day's total is rounded to whole minutes, half up. Period
  totals are sums of the rounded days. Category and group totals round their own
  sums.
- **Time format**: `1h 15m`, `45m`, `2h`. Never decimals of hours.

## Totals

| Figure                   | Definition                                                                                                                                       |
| ------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| Recorded time            | Sum of daily totals in the period.                                                                                                               |
| Days with data           | Days whose rounded total is above 0.                                                                                                             |
| Average per recorded day | Recorded time ÷ days with data, rounded. Never divide by calendar days.                                                                          |
| Entries (`momentCount`)  | Sum over days of the entries touching each day. An overnight entry counts on both days, as in the app. `distinctEntries` counts each entry once. |
| Distracted time          | Minutes in groups with `is_distraction: true`.                                                                                                   |
| Distracted share         | Distracted ÷ recorded.                                                                                                                           |
| Group or category share  | Its minutes ÷ recorded time.                                                                                                                     |
| Previous period          | The same number of days immediately before; not computed for **all**.                                                                            |

## Productivity score (per day)

For one Local Day, with `w` each group's weight (missing means 0):

```
raw      = Σ minutes_g × w_g
positive = Σ minutes_g over groups with w_g > 0
score    = clamp(round(50 + 50 × raw / max(positive, 1)), 0, 100)
```

A day with nothing recorded has **no score** (not 0). For a period, report the
daily scores, plus their average over scored days (`averageDailyScore`).

Worked example: Work 330m (0.8), Health 450m (0.9), Learning 45m (1.0), Distracted
40m (-0.8). raw = 264 + 405 + 45 - 32 = 682, positive = 825, score = 50 + 41.3 = 91.

## Goals

- **Progress**: the minutes logged against the target (a category, or every
  category in a group) in the goal's current period, which is the day, week (by
  `week_starts_on`) or month containing the date in question.
- **Met**: `at_least` if minutes ≥ target. `at_most` if minutes ≤ target, so zero
  minutes is met.
- **Progress bar**: min(1, minutes ÷ target).

## Streaks (daily goals only)

Walk back one day at a time from today to the earlier of file creation and the
first entry.

- `at_least` day counts if minutes ≥ target.
- `at_most` day counts only if **something at all was recorded that day** and
  minutes ≤ target. An empty day breaks an `at_most` streak; it is not evidence of
  restraint.
- **Today** never breaks a streak while it can still change. The exception is an
  `at_most` goal already over target today, which breaks it.
- **Current** streak: consecutive counting days ending today (or yesterday if today
  does not count yet). **Longest**: the longest run anywhere.
- Weekly and monthly goals have no streaks.

## Findings (in this order; skip any that do not apply)

| Finding       | Condition                                         | Wording                                                                                            |
| ------------- | ------------------------------------------------- | -------------------------------------------------------------------------------------------------- |
| Estimates     | auto-closed entries ≥ 15% of entries              | "N activities were closed automatically" (warning)                                                 |
| Largest share | recorded ≥ 120m and top group ≥ 20%               | "<Group> took the largest share"                                                                   |
| Distraction   | recorded ≥ 120m and distracted > 0                | ≥ 25%: "Distraction was X% of your recorded time" (warning); else "Distraction stayed at X%"       |
| Heavy days    | ≥ 4 days and ≥ 3 consecutive days of ≥ 10h        | "N heavy days in a row" (warning)                                                                  |
| Fragmentation | a category with ≥ 6 entries, ≥ 60m, ≤ 20m average | "<Category> came in N short bursts"                                                                |
| Consistency   | period ≥ 4 days; recorded days ≥ 85% / < 50%      | "You recorded N of M days" / "Only N of M days have records"                                       |
| Trend         | both periods ≥ 120m                               | change < 15%: "Roughly the same as last period"; else "You recorded X% more/less than last period" |

Percentages in findings are whole numbers. Suggestions follow only from these
findings (see report-guide.md).

## Breakdowns (DayFlow skill additions)

`byWeekday` (totals and average per recorded day for each weekday) and
`byHourOfDay` (minutes falling in each local clock hour) are not in the app. They
follow the same day-splitting rules.
