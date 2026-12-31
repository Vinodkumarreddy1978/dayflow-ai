# Changelog

All notable changes to the DayFlow skill. Versions follow [semantic versioning](https://semver.org):
a major version changes the data file in a way older skills cannot read.

## 1.0.0

First release. DayFlow moves from a hosted web app into a skill that runs inside
the user's own AI assistant, with the data in one file the user owns.

- Data file `dayflow-data.json`, schema version 1, one record per line, local
  times with UTC offsets, a change log for undo, and a `.bak` copy on every save.
- Logging from chat: add, start/stop timers, edit, delete, undo; overlaps and a
  second running timer ask first; entries crossing midnight; 24-hour limit.
- The app's default categories, including the system Distracted Time group with
  its fixed -0.8 productivity weight.
- Reports (day, week, month, all, custom) with the app's definitions: Local Day
  splitting, category and group shares, distracted share, daily productivity
  score, goals (`at_least` / `at_most`), streaks per the app's rules, and the
  app's findings and suggestions. Text bars, or an SVG chart with no plotting
  library needed.
- Goals, categories, groups, weights and settings managed from chat.
- Calendar meeting sync from an `.ics` export or a calendar connector: recurring
  events, exceptions, moved and cancelled instances, Windows and IANA time zones,
  user edits always win, tombstones for deletions.
- Reminder `.ics` file (daily log, weekly review) for any calendar app.
- Import of the DayFlow website's "Download my data" JSON; CSV export.
- Works without code execution by following the same definitions by hand.
- Paste-in instructions and a single-file engine for ChatGPT, Gemini, Claude
  Projects and other assistants.
- Released under the Apache License 2.0 (`LICENSE`, `NOTICE`).
