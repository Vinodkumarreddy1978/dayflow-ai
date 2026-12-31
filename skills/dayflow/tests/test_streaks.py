"""Streak rules from migration 0016, one rule per test."""

import unittest

from helpers import IST, fresh, ist
from dayflow_lib import metrics


def with_entries(rows, created=(2026, 12, 1)):
    data = fresh(ist(*created, 9))
    for n, (cat, start, end) in enumerate(rows):
        data["entries"].append({"id": "e%d" % n, "category": cat, "start": start, "end": end,
                                "status": "completed" if end else "running", "source": "chat", "note": None})
    return data


def streak_of(data, now, target="social-media", direction="at_most", minutes=30, target_type="category"):
    goal = {"id": "g", "target_type": target_type, "target": target, "period": "daily",
            "direction": direction, "minutes": minutes, "active": True}
    return metrics.streak(metrics.Model(data, IST, now), goal)


def day(d, start, end):
    return ("2026-12-%02dT%s+05:30" % (d, start), "2026-12-%02dT%s+05:30" % (d, end))


class AtMost(unittest.TestCase):
    def test_day_without_any_record_breaks_the_streak(self):
        rows = [("office",) + day(2, "09:00", "10:00"), ("office",) + day(4, "09:00", "10:00")]
        self.assertEqual(streak_of(with_entries(rows), ist(2026, 12, 4, 20)), {"current": 1, "longest": 1})

    def test_zero_minutes_of_the_target_counts_when_something_was_recorded(self):
        rows = [("office",) + day(d, "09:00", "10:00") for d in (1, 2, 3, 4)]
        self.assertEqual(streak_of(with_entries(rows), ist(2026, 12, 4, 20)), {"current": 4, "longest": 4})

    def test_streak_cannot_predate_file_creation(self):
        rows = [("office",) + day(4, "09:00", "10:00")]
        result = streak_of(with_entries(rows, created=(2026, 12, 4)), ist(2026, 12, 4, 20))
        self.assertEqual(result, {"current": 1, "longest": 1})

    def test_backfilled_entries_before_creation_count(self):
        rows = [("office",) + day(d, "09:00", "10:00") for d in (1, 2, 3)]
        result = streak_of(with_entries(rows, created=(2026, 12, 3)), ist(2026, 12, 3, 20))
        self.assertEqual(result, {"current": 3, "longest": 3})

    def test_today_without_records_does_not_break(self):
        rows = [("office",) + day(d, "09:00", "10:00") for d in (1, 2, 3)]
        self.assertEqual(streak_of(with_entries(rows), ist(2026, 12, 4, 0, 5)), {"current": 3, "longest": 3})

    def test_today_already_over_target_breaks(self):
        rows = [("office",) + day(d, "09:00", "10:00") for d in (1, 2, 3)]
        rows.append(("social-media",) + day(4, "09:00", "10:00"))
        self.assertEqual(streak_of(with_entries(rows), ist(2026, 12, 4, 12)), {"current": 0, "longest": 3})


class AtLeast(unittest.TestCase):
    def test_today_not_yet_reached_does_not_break(self):
        rows = [("reading",) + day(d, "20:00", "20:40") for d in (1, 2, 3)]
        result = streak_of(with_entries(rows), ist(2026, 12, 4, 12), "learning", "at_least", 30, "group")
        self.assertEqual(result, {"current": 3, "longest": 3})

    def test_missed_day_breaks(self):
        rows = [("reading",) + day(d, "20:00", "20:40") for d in (1, 3, 4)]
        result = streak_of(with_entries(rows), ist(2026, 12, 4, 22), "learning", "at_least", 30, "group")
        self.assertEqual(result, {"current": 2, "longest": 2})

    def test_minutes_split_at_midnight(self):
        # 23:30-00:30 gives 30 minutes to each day.
        rows = [("reading", "2026-12-01T23:30+05:30", "2026-12-02T00:30+05:30")]
        result = streak_of(with_entries(rows), ist(2026, 12, 2, 23), "learning", "at_least", 30, "group")
        self.assertEqual(result, {"current": 2, "longest": 2})


if __name__ == "__main__":
    unittest.main()
