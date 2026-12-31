# The DayFlow data file

One JSON file per person, normally `dayflow-data.json`. It is the whole product:
there is no server and no other copy.

## Why JSON, laid out this way

- Every assistant reads and writes JSON reliably, and every Python sandbox parses
  it with no packages. Markdown tables and YAML are friendlier to the eye, but
  assistants and parsers disagree on their edge cases, which matters for data you
  cannot afford to corrupt.
- The script writes **one record per line** inside each list. That keeps the file
  readable in any text editor and makes adding an entry by hand a one-line change.
- Times carry their own UTC offset (`2026-12-14T09:00+05:30`). Anyone can read the
  local time at a glance, and the instant is unambiguous even after a time zone
  change or across daylight-saving changes.
- Durations are never stored. They are always `end - start`, so they cannot drift.

## Top level

| Key              | Meaning                                                                                                          |
| ---------------- | ---------------------------------------------------------------------------------------------------------------- |
| `format`         | Always `"dayflow-data"`.                                                                                         |
| `schema_version` | Integer, currently `1`. The script upgrades older files and refuses newer ones.                                  |
| `written_by`     | Skill version that last saved the file, e.g. `"dayflow-skill 1.0.0"`.                                            |
| `about`          | A one-line note for humans.                                                                                      |
| `created_at`     | When the file was started. Streaks never reach back before this or before the first entry, whichever is earlier. |
| `updated_at`     | When the file was last saved.                                                                                    |
| `settings`       | See below.                                                                                                       |
| `groups`         | The top level of the category tree (the app's "parent categories").                                              |
| `categories`     | What entries are logged against.                                                                                 |
| `goals`          | Targets per day, week or month.                                                                                  |
| `entries`        | The time records.                                                                                                |
| `calendar`       | Calendar sync state.                                                                                             |
| `changes`        | Change log for undo (the last 200 changes).                                                                      |

Unknown keys anywhere are kept as they are. Never delete a key you do not understand.

## settings

```json
{
  "timezone": "Asia/Kolkata",
  "utc_offset_fallback": null,
  "week_starts_on": "monday",
  "productivity_enabled": true,
  "reminders": {
    "daily_enabled": true,
    "daily_time": "21:00",
    "weekly_enabled": true,
    "weekly_day": "sunday",
    "weekly_time": "18:00"
  },
  "calendar": {
    "enabled": true,
    "category": "meetings",
    "store_titles": true,
    "my_emails": [],
    "tentative": "ask",
    "lookback_days": 14
  }
}
```

- `timezone`: an IANA name. Days are grouped by midnight in this zone.
- `utc_offset_fallback`: only for Pythons with no time zone data, e.g. `"+05:30"`.
- `week_starts_on`: a day name. Weekly reports and weekly goals start on it.
- `calendar.category`: the category id meetings are logged in.
- `calendar.store_titles`: `false` stores every meeting as just "Meeting".
- `calendar.my_emails`: the user's addresses, used to spot meetings they declined.
- `calendar.tentative`: `ask`, `include` or `skip`.

## groups

```json
{
  "id": "work",
  "name": "Work",
  "color": "#2563eb",
  "weight": 0.8,
  "is_distraction": false,
  "is_system": false,
  "archived": false
}
```

- `weight`: productivity weight from -1 to 1 (see metrics.md).
- `is_distraction`: time here counts as distracted time.
- `is_system`: only **Distracted Time** (`id` `distracted-time`). Its weight is
  fixed at -0.8, and it cannot be renamed, archived or deleted.

Defaults (the same as the DayFlow app): Work 0.8, Learning 1.0, Health 0.9,
Personal 0.3, Entertainment 0.0, Distracted Time -0.8.

## categories

```json
{ "id": "office", "name": "Office", "group": "work", "color": null, "archived": false }
```

Archived categories stay in history but are not offered for new entries. A
category with entries is archived, never deleted.

## entries

```json
{
  "id": "e-20261214-0900-office",
  "category": "office",
  "start": "2026-12-14T09:00+05:30",
  "end": "2026-12-14T13:00+05:30",
  "status": "completed",
  "source": "chat",
  "note": null
}
```

| Field          | Rules                                                                                                   |
| -------------- | ------------------------------------------------------------------------------------------------------- |
| `id`           | `e-YYYYMMDD-HHMM-<category id>` from the local start; add `-2`, `-3` if taken.                          |
| `category`     | A category `id`.                                                                                        |
| `start`, `end` | Local time with offset. `end` is `null` only while running. At most 24 hours long; `end` after `start`. |
| `status`       | `completed`, `running` (end is null), or `auto_closed` (imported estimate from the website).            |
| `source`       | `chat`, `calendar` or `import`.                                                                         |
| `note`         | Free text or null. For calendar entries, the meeting title (or "Meeting").                              |
| `calendar`     | Calendar entries only: `{"key", "uid", "recurrence_id", "user_modified"}`.                              |
| `imported_id`  | Website entries only: the website's id, which prevents double imports.                                  |

An entry that crosses midnight stays as one entry; reports split it between the days.

## goals

```json
{
  "id": "g-social-media-daily-at-most",
  "target_type": "category",
  "target": "social-media",
  "period": "daily",
  "direction": "at_most",
  "minutes": 30,
  "active": true,
  "created_at": "2026-12-01T10:30+05:30"
}
```

`target_type` is `category` or `group`. `period` is `daily`, `weekly` or `monthly`.
`direction` is `at_least` or `at_most`. The limits on `minutes` are 1-1440 for daily
goals, up to 10080 for weekly and up to 44640 for monthly.

## calendar

```json
{
  "last_sync": "2026-12-16T20:00+05:30",
  "tombstones": [
    { "id": "plan-1", "reason": "deleted_by_user", "at": "2026-12-16T20:05+05:30" }
  ]
}
```

A tombstone means "never create this meeting again". It is added when the user
deletes a calendar entry, or says not to log a meeting.

## changes

```json
{
  "seq": 12,
  "at": "2026-12-14T18:00+05:30",
  "action": "add entry",
  "summary": "Added Office Mon 14 Dec 14:00-16:00",
  "ops": [{ "op": "add", "collection": "entries", "item": {} }]
}
```

`ops` steps are `add` (with `item`), `remove` (with `item`), `update` (with `before`
and `after`) and `settings` (with `before` and `after`). Undo applies them in reverse
and removes the record.

## Editing by hand or without code

Follow no-code.md. In short: copy an existing line, keep the offset, keep every
comma and quote, add a `changes` record, then run `validate` as soon as code is
available.
