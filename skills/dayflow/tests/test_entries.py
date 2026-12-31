import unittest

from helpers import IST, fresh, ist
from dayflow_lib import entries, manage, store
from dayflow_lib.errors import DayFlowError, NeedsConfirmation
from dayflow_lib.tz import resolve_user_timezone

NOW = ist(2026, 12, 14, 18)


class Logging(unittest.TestCase):
    def setUp(self):
        self.data = fresh()

    def add(self, cat, start, end, **kw):
        return entries.add_entry(self.data, IST, NOW, cat, start, end, **kw)

    def test_add_with_plain_times_uses_today_in_user_zone(self):
        result = self.add("Office", "14:00", "16:00", note="worked on the report")
        entry = self.data["entries"][0]
        self.assertEqual((entry["start"], entry["end"]), ("2026-12-14T14:00+05:30", "2026-12-14T16:00+05:30"))
        self.assertEqual(result["entry"]["minutes"], 120)
        self.assertEqual(entry["id"], "e-20261214-1400-office")

    def test_yesterday_and_12_hour_times(self):
        self.add("family", "yesterday 1pm", "2pm")
        self.assertEqual(self.data["entries"][0]["start"], "2026-12-13T13:00+05:30")
        self.assertEqual(self.data["entries"][0]["end"], "2026-12-13T14:00+05:30")

    def test_end_before_start_rolls_to_next_day(self):
        result = self.add("sleep", "2026-12-12 23:00", "06:30")
        self.assertEqual(self.data["entries"][0]["end"], "2026-12-13T06:30+05:30")
        self.assertTrue(result["notes"])

    def test_longer_than_24h_is_refused(self):
        with self.assertRaises(DayFlowError):
            self.add("office", "2026-12-12 09:00", "2026-12-13 10:00")

    def test_overlap_asks_then_allows(self):
        self.add("office", "09:00", "12:00")
        with self.assertRaises(NeedsConfirmation) as ctx:
            self.add("meetings", "11:00", "12:30")
        self.assertIn("Office", ctx.exception.question)
        self.assertEqual(ctx.exception.details["overlaps"], ["e-20261214-0900-office"])
        self.add("meetings", "11:00", "12:30", allow_overlap=True)
        self.assertEqual(len(self.data["entries"]), 2)

    def test_touching_entries_do_not_overlap(self):
        self.add("office", "09:00", "12:00")
        self.add("meetings", "12:00", "13:00")

    def test_unknown_category_suggests(self):
        with self.assertRaises(DayFlowError) as ctx:
            self.add("Ofice", "09:00", "10:00")
        self.assertIn("Office", ctx.exception.hint)

    def test_start_stop(self):
        entries.start_entry(self.data, IST, ist(2026, 12, 14, 10), "practice")
        self.assertEqual(self.data["entries"][0]["status"], "running")
        with self.assertRaises(NeedsConfirmation):
            entries.start_entry(self.data, IST, ist(2026, 12, 14, 11), "email")
        entries.start_entry(self.data, IST, ist(2026, 12, 14, 11), "email", stop_running=True)
        practice = store.by_id(self.data, "entries", "e-20261214-1000-practice")
        self.assertEqual(practice["end"], "2026-12-14T11:00+05:30")
        entries.stop_entry(self.data, IST, ist(2026, 12, 14, 11, 30))
        self.assertEqual(entries.running_entries(self.data), [])

    def test_stop_after_24_hours_asks_for_the_real_end(self):
        entries.start_entry(self.data, IST, ist(2026, 12, 13, 10), "practice")
        with self.assertRaises(DayFlowError) as ctx:
            entries.stop_entry(self.data, IST, ist(2026, 12, 14, 12))
        self.assertIn("--at", ctx.exception.hint)

    def test_edit_and_delete(self):
        self.add("office", "09:00", "10:00")
        entries.edit_entry(self.data, IST, NOW, "e-20261214-0900-office", end_text="11:15", category="Meetings")
        entry = self.data["entries"][0]
        self.assertEqual((entry["end"], entry["category"]), ("2026-12-14T11:15+05:30", "meetings"))
        entries.delete_entry(self.data, IST, NOW, entry["id"])
        self.assertEqual(self.data["entries"], [])


class Undo(unittest.TestCase):
    def test_undo_reverses_each_change_in_order(self):
        data = fresh()
        entries.add_entry(data, IST, NOW, "office", "09:00", "10:00")
        entries.edit_entry(data, IST, NOW, "e-20261214-0900-office", end_text="12:00")
        manage.goal_add(data, IST, NOW, "Social Media", "daily", "at_most", 30)
        entries.delete_entry(data, IST, NOW, "e-20261214-0900-office")
        self.assertEqual(data["entries"], [])

        self.assertIn("Deleted", store.undo(data)["summary"])
        self.assertEqual(data["entries"][0]["end"], "2026-12-14T12:00+05:30")
        store.undo(data)
        self.assertEqual(data["goals"], [])
        store.undo(data)
        self.assertEqual(data["entries"][0]["end"], "2026-12-14T10:00+05:30")
        store.undo(data)
        self.assertEqual(data["entries"], [])
        with self.assertRaises(DayFlowError):
            store.undo(data)

    def test_undo_settings(self):
        data = fresh()
        manage.settings_set(data, IST, NOW, "week_starts_on", "sunday")
        store.undo(data)
        self.assertEqual(data["settings"]["week_starts_on"], "monday")

    def test_undo_refuses_when_hand_edit_removed_the_item(self):
        data = fresh()
        entries.add_entry(data, IST, NOW, "office", "09:00", "10:00")
        data["entries"].clear()
        with self.assertRaises(DayFlowError):
            store.undo(data)
        self.assertEqual(len(data["changes"]), 1)

    def test_change_log_is_capped(self):
        data = fresh()
        for n in range(store.CHANGE_LOG_LIMIT + 5):
            manage.settings_set(data, IST, NOW, "calendar.lookback_days", str(n % 300 + 1))
        self.assertEqual(len(data["changes"]), store.CHANGE_LOG_LIMIT)


class Timezones(unittest.TestCase):
    def test_dst_offsets_recorded_per_entry(self):
        ny = resolve_user_timezone("America/New_York")
        data = store.new_data("America/New_York", ist(2026, 3, 1), ny)
        now = ist(2026, 3, 10, 12)
        entries.add_entry(data, ny, now, "office", "2026-03-06 09:00", "10:00")
        entries.add_entry(data, ny, now, "office", "2026-03-09 09:00", "10:00")
        self.assertEqual(data["entries"][0]["start"], "2026-03-06T09:00-05:00")
        self.assertEqual(data["entries"][1]["start"], "2026-03-09T09:00-04:00")

    def test_validate_finds_hand_edit_mistakes(self):
        data = fresh()
        data["entries"].append({"id": "x", "category": "nope", "start": "2026-12-14 09:00", "end": None,
                                "status": "completed", "source": "chat"})
        problems = entries.validate(data, IST, NOW)["problems"]
        self.assertTrue(any("missing category" in p for p in problems))
        self.assertTrue(any("UTC offset" in p for p in problems))


class Goals(unittest.TestCase):
    def test_goal_rules(self):
        data = fresh()
        manage.goal_add(data, IST, NOW, "Work", "weekly", "at_least", 1800)
        self.assertEqual(data["goals"][0]["target_type"], "group")
        with self.assertRaises(DayFlowError):
            manage.goal_add(data, IST, NOW, "Work", "weekly", "at_least", 100)
        with self.assertRaises(DayFlowError):
            manage.goal_add(data, IST, NOW, "Gym", "daily", "at_least", 2000)

    def test_category_with_history_is_archived_not_deleted(self):
        data = fresh()
        entries.add_entry(data, IST, NOW, "gaming", "09:00", "10:00")
        with self.assertRaises(DayFlowError) as ctx:
            manage.category_delete(data, IST, NOW, "gaming")
        self.assertIn("Archive", ctx.exception.hint)


if __name__ == "__main__":
    unittest.main()
