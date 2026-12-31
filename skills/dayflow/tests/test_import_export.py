"""Website import, CSV export and the reminders .ics."""

import csv
import io
import re
import unittest

import fixtures
from dayflow_lib import csvexport, ics, importer, metrics, reminders
from helpers import IST, fresh, ist


class WebsiteImport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.tz, cls.report = importer.import_export(fixtures.website_export(), None, fixtures.NOW)

    def test_counts(self):
        self.assertEqual(self.report["imported"]["entries"], len(fixtures.scenario_rows()))
        self.assertEqual(self.report["imported"]["groups"], 6)
        self.assertEqual(self.report["imported"]["categories"], 17)
        self.assertEqual(self.report["imported"]["goals"], 4)

    def test_weights_system_group_and_settings(self):
        groups = {g["name"]: g for g in self.data["groups"]}
        self.assertEqual(groups["Learning"]["weight"], 1.0)
        self.assertTrue(groups["Distracted Time"]["is_system"])
        self.assertEqual(groups["Distracted Time"]["id"], "distracted-time")
        self.assertEqual(self.data["settings"]["timezone"], "Asia/Kolkata")
        self.assertEqual(self.data["settings"]["week_starts_on"], "monday")
        self.assertEqual(self.data["created_at"], "2026-12-01T10:00+05:30")
        self.assertEqual(self.data["settings"]["calendar"]["category"], "meetings")

    def test_times_statuses_and_running(self):
        running = [e for e in self.data["entries"] if e["status"] == "running"]
        self.assertEqual(len(running), 1)
        self.assertEqual(running[0]["start"], "2026-12-20T20:10+05:30")
        self.assertEqual(sum(e["status"] == "auto_closed" for e in self.data["entries"]), 1)
        self.assertTrue(any("still running" in w for w in self.report["warnings"]))

    def test_imported_reports_equal_the_hand_computed_figures(self):
        r = metrics.build_report(self.data, IST, fixtures.NOW, "week")
        self.assertEqual(r["totals"]["recordedMinutes"], 4425)
        self.assertEqual([d["productivityScore"] for d in r["byDay"]], [91, 93, 89, None, 91, 85, 88])
        goals = {g["target"]: g["streak"] for g in r["goals"]}
        self.assertEqual(goals["Social Media"], {"current": 3, "longest": 3})

    def test_reimport_adds_nothing(self):
        data, _, report = importer.import_export(fixtures.website_export(), self.data, fixtures.NOW)
        self.assertEqual(report["imported"]["entries"], 0)
        self.assertEqual(len(data["entries"]), len(fixtures.scenario_rows()))

    def test_import_into_existing_file_merges_by_name(self):
        data = fresh()
        data, _, report = importer.import_export(fixtures.website_export(), data, fixtures.NOW)
        self.assertEqual(report["imported"]["categories"], 0)
        self.assertEqual(len(data["entries"]), len(fixtures.scenario_rows()))
        self.assertEqual(data["changes"][-1]["action"], "import website export")


class CsvExport(unittest.TestCase):
    def test_rows_and_columns(self):
        text, count = csvexport.entries_csv(fixtures.data_file(), IST, fixtures.NOW, "2026-12-14", "2026-12-14")
        rows = list(csv.DictReader(io.StringIO(text)))
        # Entries starting on Mon 14th, including the 23:00 sleep; the sleep that began on the
        # 13th is listed on the 13th.
        self.assertEqual(count, 5)
        self.assertEqual(rows[0]["start"], "2026-12-14 09:00")
        self.assertEqual(rows[0]["duration_minutes"], "240")
        self.assertEqual(rows[0]["group"], "Work")
        self.assertEqual(text.splitlines()[0], ",".join(csvexport.COLUMNS))

    def test_formula_injection_neutralised(self):
        data = fresh()
        data["entries"].append({"id": "x", "category": "meetings", "start": "2026-12-14T09:00+05:30",
                                "end": "2026-12-14T10:00+05:30", "status": "completed", "source": "calendar",
                                "note": "=HYPERLINK(\"http://x\")"})
        text, _ = csvexport.entries_csv(data, IST, ist(2026, 12, 15))
        self.assertIn("'=HYPERLINK", text)


class Reminders(unittest.TestCase):
    def setUp(self):
        self.settings = fresh()["settings"]["reminders"]
        self.text, self.made = reminders.build_reminders(self.settings, ist(2026, 12, 14, 22), IST)

    def test_crlf_and_line_length(self):
        self.assertNotIn("\n", self.text.replace("\r\n", ""))
        for line in self.text.split("\r\n"):
            self.assertLessEqual(len(line.encode("utf-8")), 75, line)

    def test_required_properties(self):
        self.assertTrue(self.text.startswith("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:"))
        self.assertEqual(self.text.count("BEGIN:VEVENT"), 2)
        self.assertEqual(len(re.findall(r"\r\nUID:dayflow-", self.text)), 2)
        self.assertEqual(len(re.findall(r"\r\nDTSTAMP:\d{8}T\d{6}Z", self.text)), 2)
        self.assertIn("RRULE:FREQ=DAILY", self.text)
        self.assertIn("RRULE:FREQ=WEEKLY;BYDAY=SU", self.text)
        self.assertEqual(self.text.count("BEGIN:VALARM"), self.text.count("END:VALARM"))

    def test_first_occurrences(self):
        # 22:00 on Mon 14 Dec: the 21:00 daily starts tomorrow, the Sunday review on the 20th.
        self.assertEqual([m["first"] for m in self.made], ["2026-12-15", "2026-12-20"])

    def test_parses_back(self):
        events, problems, _ = ics.read_events(self.text, IST, ist(2026, 12, 14), ist(2026, 12, 31))
        self.assertEqual(problems, [])
        daily = [e for e in events if e["uid"].startswith("dayflow-daily")]
        self.assertEqual(len(daily), 16)
        self.assertEqual(daily[0]["start"].astimezone(IST).strftime("%H:%M"), "21:00")

    def test_folding(self):
        long_line = "DESCRIPTION:" + "é" * 80
        folded = reminders.fold(long_line)
        self.assertTrue(all(len(p.encode("utf-8")) <= 75 for p in folded.split("\r\n")))
        self.assertEqual(ics.unfold(folded)[0], long_line)


if __name__ == "__main__":
    unittest.main()
