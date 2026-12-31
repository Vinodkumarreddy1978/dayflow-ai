# Command reference

`python scripts/dayflow.py <command> --file <data file> [options]`

Use `python3` on macOS and Linux. `--file` defaults to `$DAYFLOW_FILE`, or to
`dayflow-data.json` in the current folder. Times are the user's local time:
`14:00`, `2pm`, `yesterday 13:00`, `2026-12-14 09:30`, `now`, or ISO with an offset.

Every command prints JSON. Exit code 0 means `ok: true`. Exit code 2 means a
problem with an `error` and a `hint`. Exit code 3 means `needsConfirmation`: put
the `question` to the user, then re-run with the option they choose.

## Setup and status

| Command                                                                    | Purpose                                                             |
| -------------------------------------------------------------------------- | ------------------------------------------------------------------- |
| `version`                                                                  | Skill version, Python version, whether time zone data is available. |
| `detect-timezone`                                                          | A guess from this computer. Always confirm with the user.           |
| `init --timezone Asia/Kolkata [--week-start monday] [--utc-offset +05:30]` | New file with default categories. Refuses to overwrite.             |
| `info`                                                                     | Counts, running entries, last change, last calendar sync.           |
| `validate`                                                                 | Checks the file (run after any hand edit).                          |

## Logging

| Command                                                                                       | Purpose                                                                      |
| --------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| `add --category Office --start 14:00 --end 16:00 [--note text] [--allow-overlap]`             | A finished activity. An end time before the start means the next day.        |
| `start --category Practice [--at 09:30] [--note] [--stop-running] [--allow-overlap]`          | Start a timer.                                                               |
| `stop [--at 11:15] [--id ID]`                                                                 | Stop the running timer.                                                      |
| `edit --id ID [--start] [--end] [--category] [--note text \| --clear-note] [--allow-overlap]` | Change an entry.                                                             |
| `delete --id ID`                                                                              | Delete. A calendar entry leaves a tombstone so syncing never brings it back. |
| `undo`                                                                                        | Reverse the last change. Repeat to go further back. There is no redo.        |
| `list [--from DATE] [--to DATE] [--category X]`                                               | Entries with ids (default: today).                                           |
| `history [--limit 10]`                                                                        | Recent changes.                                                              |

## Reports

`report [--period day|week|month|all] [--date DATE] [--from DATE --to DATE] [--format json|text] [--chart out.svg] [--top 10]`

Use JSON for writing the narrative, text for a quick plain summary, and `--chart`
for an SVG of time by group and by day. Field meanings are in metrics.md.

## Categories, groups, goals, settings

```
category list | add --name N --group G | rename --id X --name N | move --id X --group G | archive --id X | unarchive --id X | delete --id X
group list | add --name N --weight 0.5 [--distraction] | rename --id X --name N | weight --id X --weight 0.3 | archive --id X | delete --id X
goal list | add --target "Social Media" --period daily --direction at_most --minutes 30 | edit --id G [--minutes N] [--active false] | delete --id G
settings show | settings set <key> <value>
```

The settings keys are `timezone`, `utc_offset_fallback`, `week_starts_on`,
`productivity_enabled`, `reminders.daily_enabled`, `reminders.daily_time`,
`reminders.weekly_enabled`, `reminders.weekly_day`, `reminders.weekly_time`,
`calendar.enabled`, `calendar.category`, `calendar.store_titles`,
`calendar.my_emails` (comma-separated), `calendar.tentative` (ask, include or skip),
and `calendar.lookback_days`.

## Calendar, reminders, import, export

| Command                                                                                                                           | Purpose                                                                          |
| --------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------- |
| `calendar sync --ics FILE.ics [--from DATE --to DATE] [--accept KEY]... [--reject KEY]... [--dry-run]`                            | Sync from an exported calendar.                                                  |
| `calendar sync --events events.json ...`                                                                                          | Sync from events fetched with a calendar connector (format in calendar-sync.md). |
| `reminders --out dayflow-reminders.ics [--daily-time 21:00] [--weekly-day sunday --weekly-time 18:00] [--no-daily] [--no-weekly]` | Reminder events to import into any calendar.                                     |
| `import-website --export dayflow-export-YYYY-MM-DD.json [--timezone Z]`                                                           | Bring in the DayFlow website download. Safe to repeat.                           |
| `export-csv --out entries.csv [--from DATE --to DATE]`                                                                            | Entries as CSV for spreadsheets.                                                 |

`--now <ISO time>` treats that moment as now, which is useful for tests and for
replaying a session.
