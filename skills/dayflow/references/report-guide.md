# Writing a DayFlow report

The DayFlow app's narrative rules, kept as they were. The numbers come from the
script (or, without code, from metrics.md worked by hand). The writing only
phrases them.

## Rules

- Use only the figures and findings you were given. Never introduce a statistic,
  category or claim that is not in the report data. Never estimate a number by
  reading a chart.
- You can see hours, not reasons. Do not speculate about causes, mood, health or
  motivation.
- Do not moralise. Entertainment is not a failing; long hours are not a virtue.
  Do not congratulate or scold. Describe.
- If the data is thin, say less. A short, honest paragraph is right; padding is not.
- Address the reader as "you". Write in plain language with no jargon.
- Times as `3h 20m`, never `3.33 hours`. Percentages as whole numbers in prose.
- Each suggestion must follow from one finding, and must be small and concrete.
  Use at most five, and none at all is fine.

## Shape

1. **Summary**: one paragraph of up to about 1200 characters, with no headings or
   bullets inside it. Cover the recorded total and days, the top two or three
   groups with their times, and any warning-level findings. If the period is still
   running, say "so far". The script's `appSummary` is the app's own plain version;
   improve the phrasing but keep its facts.
2. **Findings**: one short line for each item in `insights`, in the order given:
   the title, then the detail. Keep the evidence numbers exactly.
3. **Goals**: for each goal, the progress in its current period, met or not, and
   the streak for daily goals (current and best). An `at_most` streak only counts
   days with something recorded; if the user asks why a streak broke, that is
   usually the reason.
4. **Productivity**: only if `productivity.enabled`. Give the daily scores or their
   average, and note that days without records have no score.
5. **Suggestions**: from `appRecommendations`, reworded if you like, plus at most
   one of your own if it follows directly from a finding.
6. **A chart** if you can make one (`--chart`, or your own plotting library from
   `byGroup` and `byDay`). Otherwise use the text bars from `--format text`.
7. **Offer follow-ups**: compare with last week or month, drill into one
   category, check goal progress, or export to CSV.

State "Figures computed by the DayFlow script" when you used it. If you computed
by hand, say "Figures computed without the script, following DayFlow's
definitions; small rounding differences are possible."

## Example

> You recorded 73h 45m across 6 of 7 days this week, 30% less than last week.
> Health took the largest share at 38h 15m, most of it sleep, followed by Work at
> 22h 30m and Personal at 5h. Distraction stayed at 4%, about 28m on an average
> recorded day. Monday to Wednesday each passed ten hours of recorded time.
>
> Goals: Social Media at most 30m a day, met today (20m), streak 3 days (Thursday
> had no records, which ends an at-most streak). Learning at least 30m a day, met
> today, streak 1 (best 2). Work at least 20h this week: 22h 30m, met.
>
> Suggestion: plan one genuinely lighter day this week rather than waiting for one
> to happen.
