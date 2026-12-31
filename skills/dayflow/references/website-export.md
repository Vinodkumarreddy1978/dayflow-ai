# The DayFlow website's data download

The website (Settings, then "Download my data") offers one JSON file for the whole
account, `dayflow-export-YYYY-MM-DD.json`, or a CSV of a single table. Only the
JSON can be imported, because a single CSV table lacks the categories and settings.

```json
{
  "dayflow_export_version": 1,
  "exported_at": "2026-12-20T15:00:00.000Z",
  "account": {"id", "email", "created_at", "last_sign_in_at", "email_confirmed_at"},
  "tables": {"profiles": [], "settings": [], "parent_categories": [], "categories": [], "moments": [],
             "goals": [], "ai_reports": [], "ai_usage": [], "push_subscriptions": [], "feature_flags": []}
}
```

Every table holds its raw rows, with timestamps in UTC (`2026-12-14T03:30:00+00:00`).
A download that broke partway is deliberately invalid JSON.

## How it maps

| Website                                                                                                                 | DayFlow file                                                               |
| ----------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------- |
| `parent_categories` (+ `settings.productivity_weights[id]`)                                                             | `groups` with `weight`; `is_system` becomes Distracted Time, fixed at -0.8 |
| `categories` (`parent_category_id`, `is_archived`)                                                                      | `categories` (`group`, `archived`)                                         |
| `moments` (`start_at`, `end_at` UTC; `status` pending/completed/auto_closed; `note`)                                    | `entries` in local time; pending becomes `running`                         |
| `goals` (`target_type` category/parent_category, `target_id`, `period`, `direction`, `target_minutes`, `is_active`)     | `goals` (`target_type` category/group, `target`, `minutes`, `active`)      |
| `settings.timezone`, `week_starts_on` (0 = Sunday), `productivity_enabled`, `daily_review_time`, `notify_weekly_review` | `settings`                                                                 |
| `profiles.created_at`                                                                                                   | `created_at` (the streak lower bound)                                      |
| `moments.duration_minutes`                                                                                              | not stored; always end minus start                                         |

The other tables (AI reports and usage, push subscriptions, feature flags) belong
to the website and are not imported; the import says so. Each imported item keeps
the website id in `imported_id`, so importing again adds nothing twice. Entries
whose category is missing are listed in the warnings, never dropped silently.
