"""One synthetic scenario, as a DayFlow data file and as a website export.

Entirely fake data. Timezone Asia/Kolkata (+05:30), weeks start Monday, file
created Tue 1 Dec 2026 10:00, "now" is Sun 20 Dec 2026 20:30 local.

  1-13 Dec   weekdays Office 09:00-17:00, weekends Family 10:00-14:00,
             Social Media 18:00-18:45 every day.
  Sleep      23:00-06:30 every night from 1 Dec to 15 Dec, then 18 and 19 Dec.
  14-20 Dec  the week under test, listed below; Thu 17 has nothing at all.

Hand-computed figures for that week are in tests/test_metrics.py.
"""

import os
import sys
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

from dayflow_lib import store  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
NOW = datetime(2026, 12, 20, 20, 30, tzinfo=IST).astimezone(timezone.utc)
CREATED = datetime(2026, 12, 1, 10, 0, tzinfo=IST).astimezone(timezone.utc)
TZ_NAME = "Asia/Kolkata"


def _d(day):
    return date(2026, 12, day)


def scenario_rows():
    """(category id, local start, local end or None, status)."""
    rows = []

    def add(cat, day, start, end_day, end, status="completed"):
        rows.append((cat, (day, start), (end_day, end) if end else None, status))

    for day in range(1, 14):
        d = _d(day)
        if d.weekday() < 5:
            add("office", d, "09:00", d, "17:00")
        else:
            add("family", d, "10:00", d, "14:00")
        add("social-media", d, "18:00", d, "18:45")
    for day in list(range(1, 16)) + [18, 19]:
        add("sleep", _d(day), "23:00", _d(day) + timedelta(days=1), "06:30")

    add("office", _d(14), "09:00", _d(14), "13:00")
    add("meetings", _d(14), "14:00", _d(14), "15:30")
    add("social-media", _d(14), "15:30", _d(14), "16:10")
    add("reading", _d(14), "20:00", _d(14), "20:45")

    add("office", _d(15), "09:00", _d(15), "12:30")
    add("social-media", _d(15), "12:30", _d(15), "12:50")
    add("gym", _d(15), "18:00", _d(15), "19:00")
    add("reading", _d(15), "20:00", _d(15), "20:30")

    add("office", _d(16), "09:30", _d(16), "13:00")
    add("meetings", _d(16), "14:00", _d(16), "16:00")
    add("social-media", _d(16), "21:00", _d(16), "22:00")

    add("office", _d(18), "10:00", _d(18), "12:00")
    add("office", _d(18), "13:00", _d(18), "19:00", status="auto_closed")
    add("gaming", _d(18), "20:00", _d(18), "22:00")

    add("family", _d(19), "10:00", _d(19), "13:00")
    add("social-media", _d(19), "14:00", _d(19), "14:25")
    add("gaming", _d(19), "15:00", _d(19), "16:00")

    add("gym", _d(20), "08:00", _d(20), "08:45")
    add("reading", _d(20), "10:00", _d(20), "11:00")
    add("family", _d(20), "12:00", _d(20), "14:00")
    add("social-media", _d(20), "20:10", None, None, status="running")
    return rows


def _instant(day, clock):
    hour, minute = map(int, clock.split(":"))
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=IST)


def _local_text(day, clock):
    return "%sT%s+05:30" % (day.isoformat(), clock)


def data_file():
    """The scenario as a DayFlow data file (dict)."""
    data = store.new_data(TZ_NAME, CREATED, IST)
    entries = []
    for cat, (sday, sclock), end, status in scenario_rows():
        entries.append({
            "id": "e-%s-%s-%s" % (sday.strftime("%Y%m%d"), sclock.replace(":", ""), cat),
            "category": cat,
            "start": _local_text(sday, sclock),
            "end": _local_text(*end) if end else None,
            "status": status,
            "source": "chat",
            "note": None,
        })
    data["entries"] = entries
    data["goals"] = [
        {"id": "g-social-media-daily-at-most", "target_type": "category", "target": "social-media",
         "period": "daily", "direction": "at_most", "minutes": 30, "active": True,
         "created_at": "2026-12-01T10:30+05:30"},
        {"id": "g-learning-daily-at-least", "target_type": "group", "target": "learning",
         "period": "daily", "direction": "at_least", "minutes": 30, "active": True,
         "created_at": "2026-12-01T10:30+05:30"},
        {"id": "g-work-weekly-at-least", "target_type": "group", "target": "work",
         "period": "weekly", "direction": "at_least", "minutes": 1200, "active": True,
         "created_at": "2026-12-01T10:30+05:30"},
        {"id": "g-gaming-daily-at-most", "target_type": "category", "target": "gaming",
         "period": "daily", "direction": "at_most", "minutes": 60, "active": False,
         "created_at": "2026-12-01T10:30+05:30"},
    ]
    return data


def _uuid(n):
    return "00000000-0000-4000-8000-%012d" % n


def website_export():
    """The same scenario in the website's "Download my data" format, version 1."""
    user = _uuid(1)
    stamp = CREATED.isoformat()
    group_ids = {gid: _uuid(100 + i) for i, (gid, *_rest) in enumerate(store.DEFAULT_GROUPS)}
    parents = [
        {"id": group_ids[gid], "user_id": user, "name": name, "color": color, "icon": None,
         "is_system": gid == store.DISTRACTED_GROUP_ID, "is_distraction": gid == store.DISTRACTED_GROUP_ID,
         "sort_order": i + 1, "created_at": stamp, "updated_at": stamp}
        for i, (gid, name, color, _w) in enumerate(store.DEFAULT_GROUPS)
    ]
    cat_ids = {cid: _uuid(200 + i) for i, (cid, _n, _g) in enumerate(store.DEFAULT_CATEGORIES)}
    categories = [
        {"id": cat_ids[cid], "user_id": user, "parent_category_id": group_ids[group], "name": name,
         "color": None, "icon": None, "is_archived": False, "sort_order": i + 1,
         "created_at": stamp, "updated_at": stamp}
        for i, (cid, name, group) in enumerate(store.DEFAULT_CATEGORIES)
    ]
    moments = []
    for n, (cat, (sday, sclock), end, status) in enumerate(scenario_rows()):
        start = _instant(sday, sclock).astimezone(timezone.utc)
        finish = _instant(*end).astimezone(timezone.utc) if end else None
        moments.append({
            "id": _uuid(1000 + n), "user_id": user, "category_id": cat_ids[cat],
            "start_at": start.isoformat(), "end_at": finish.isoformat() if finish else None,
            "duration_minutes": int((finish - start).total_seconds() // 60) if finish else None,
            "status": "pending" if finish is None else status, "source": "manual", "note": None,
            "last_reminder_at": None, "warned_at": None, "created_at": start.isoformat(),
            "updated_at": (finish or start).isoformat(),
        })
    weights = {group_ids[gid]: w for gid, _n, _c, w in store.DEFAULT_GROUPS}

    def goal(n, target_type, target_id, period, direction, minutes, active=True):
        return {"id": _uuid(300 + n), "user_id": user, "target_type": target_type, "target_id": target_id,
                "period": period, "direction": direction, "target_minutes": minutes, "is_active": active,
                "created_at": "2026-12-01T05:00:00+00:00", "updated_at": "2026-12-01T05:00:00+00:00"}

    settings = {
        "user_id": user, "queue_limit": 2, "reminders_enabled": True, "reminder_interval_minutes": 60,
        "long_activity_warning_minutes": 180, "auto_close_enabled": True, "auto_close_minutes": 360,
        "quiet_hours_enabled": False, "quiet_hours_start": "22:00:00", "quiet_hours_end": "07:00:00",
        "overlap_limit": 3, "overlap_warn_enabled": True, "gap_warn_hours": 4, "timezone": TZ_NAME,
        "timezone_source": "device", "week_starts_on": 1, "time_format": "24h", "date_format": "dmy",
        "waking_start": "07:00:00", "waking_end": "23:00:00", "default_range": "daily",
        "default_grouping": "parent_category", "show_distraction_default": True,
        "include_estimated_default": True, "chart_style": "donut", "productivity_enabled": True,
        "productivity_weights": weights, "push_enabled": False, "notify_queue_reminders": True,
        "notify_long_activity": True, "notify_auto_close": True, "notify_goal_reminders": False,
        "goal_reminder_time": "20:00:00", "notify_daily_review": False, "daily_review_time": "21:00:00",
        "notify_weekly_review": True, "notify_achievements": True, "ai_consent": False,
        "ai_daily_reports": False, "ai_weekly_reports": True, "ai_monthly_reports": True,
        "ai_recommendations": True, "theme": "system", "accent_color": "#4f46e5", "compact_mode": False,
        "dashboard_order": ["queue", "quick_add", "today", "glance", "goals", "streaks", "insight", "week"],
        "created_at": stamp, "updated_at": stamp,
    }
    return {
        "dayflow_export_version": 1,
        "exported_at": NOW.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        "account": {"id": user, "email": "sample.user@example.com", "created_at": stamp,
                    "last_sign_in_at": stamp, "email_confirmed_at": stamp},
        "tables": {
            "profiles": [{"id": user, "display_name": "Sample User", "subscription_tier": "free",
                          "onboarded_at": stamp, "created_at": stamp, "updated_at": stamp}],
            "settings": [settings],
            "parent_categories": parents,
            "categories": categories,
            "moments": moments,
            "goals": [
                goal(1, "category", cat_ids["social-media"], "daily", "at_most", 30),
                goal(2, "parent_category", group_ids["learning"], "daily", "at_least", 30),
                goal(3, "parent_category", group_ids["work"], "weekly", "at_least", 1200),
                goal(4, "category", cat_ids["gaming"], "daily", "at_most", 60, active=False),
            ],
            "ai_reports": [], "ai_usage": [], "push_subscriptions": [], "feature_flags": [],
        },
    }
