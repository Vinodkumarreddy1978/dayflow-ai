"""The script as an assistant runs it: JSON out, friendly errors, no tracebacks."""

import json
import os
import unittest

import fixtures
from dayflow_lib import VERSION, store
from helpers import IST, TempDir, run_cli

NOW = "2026-12-14T18:00+05:30"


class Cli(unittest.TestCase):
    def test_version_matches_version_file(self):
        code, out, _ = run_cli("version")
        self.assertEqual(code, 0)
        self.assertEqual(out["version"], VERSION)
        with open(os.path.join(os.path.dirname(__file__), "..", "VERSION"), encoding="utf-8") as handle:
            self.assertEqual(handle.read().strip(), VERSION)

    def test_missing_file_is_friendly(self):
        with TempDir() as tmp:
            code, out, err = run_cli("report", "--file", os.path.join(tmp, "none.json"))
        self.assertEqual(code, 2)
        self.assertFalse(out["ok"])
        self.assertIn("init", out["hint"])
        self.assertNotIn("Traceback", err)

    def test_full_flow(self):
        with TempDir() as tmp:
            f = os.path.join(tmp, "dayflow-data.json")
            self.assertEqual(run_cli("init", "--file", f, "--timezone", "Asia/Kolkata", "--now", NOW)[0], 0)
            self.assertEqual(run_cli("init", "--file", f, "--timezone", "Asia/Kolkata")[0], 2)
            code, out, _ = run_cli("add", "--file", f, "--now", NOW, "--category", "Office", "--start", "14:00",
                                   "--end", "16:00", "--note", "report")
            self.assertEqual(code, 0, out)
            self.assertIn("remember", out)
            code, out, _ = run_cli("add", "--file", f, "--now", NOW, "--category", "Meetings", "--start", "15:00", "--end", "15:30")
            self.assertEqual(code, 3)
            self.assertTrue(out["needsConfirmation"])
            code, out, _ = run_cli("report", "--file", f, "--now", NOW, "--period", "day", "--format", "text")
            self.assertEqual(code, 0)
            self.assertIn("Recorded 2h over 1 of 1 days", out)
            code, out, _ = run_cli("undo", "--file", f, "--now", NOW)
            self.assertIn("Office", out["undone"])
            code, out, _ = run_cli("info", "--file", f)
            self.assertEqual(out["counts"]["entries"], 0)
            code, out, _ = run_cli("group", "weight", "--file", f, "--id", "Distracted Time", "--weight", "0.5")
            self.assertEqual(code, 2)
            self.assertIn("fixed", out["error"])
            chart = os.path.join(tmp, "c.svg")
            code, out, _ = run_cli("report", "--file", f, "--now", NOW, "--chart", chart)
            with open(chart, encoding="utf-8") as handle:
                self.assertTrue(handle.read().startswith("<svg"))
            code, out, _ = run_cli("reminders", "--file", f, "--now", NOW, "--out", os.path.join(tmp, "r.ics"),
                                   "--daily-time", "20:30")
            self.assertEqual(out["reminders"][0]["time"], "20:30")
            code, out, _ = run_cli("export-csv", "--file", f, "--out", os.path.join(tmp, "e.csv"))
            self.assertEqual(code, 0)

    def test_import_website_then_report(self):
        with TempDir() as tmp:
            export = os.path.join(tmp, "dayflow-export-2026-12-20.json")
            with open(export, "w", encoding="utf-8") as handle:
                json.dump(fixtures.website_export(), handle)
            f = os.path.join(tmp, "dayflow-data.json")
            code, out, _ = run_cli("import-website", "--file", f, "--export", export, "--now", "2026-12-20T20:30+05:30")
            self.assertEqual(code, 0, out)
            code, out, _ = run_cli("report", "--file", f, "--now", "2026-12-20T20:30+05:30")
            self.assertEqual(out["totals"]["recordedMinutes"], 4425)
            code, out, _ = run_cli("report", "--file", export)
            self.assertEqual(code, 2)
            self.assertIn("import-website", out["hint"])

    def test_corrupt_file_is_explained(self):
        with TempDir() as tmp:
            f = os.path.join(tmp, "d.json")
            data = store.new_data("Asia/Kolkata", fixtures.NOW, IST)
            text = store.dumps(data).replace('"groups": [', '"groups": [,', 1)
            with open(f, "w", encoding="utf-8") as handle:
                handle.write(text)
            code, out, err = run_cli("info", "--file", f)
        self.assertEqual(code, 2)
        self.assertIn("line", out["error"])
        self.assertNotIn("Traceback", err)

    def test_works_without_zone_data(self):
        with TempDir() as tmp:
            f = os.path.join(tmp, "d.json")
            env = {"DAYFLOW_DISABLE_ZONEINFO": "1"}
            code, out, _ = run_cli("init", "--file", f, "--timezone", "Asia/Kolkata", "--now", NOW, env=env)
            if code == 2:  # not Windows: no registry either; the hint must explain the fix
                self.assertIn("utc_offset_fallback", out["hint"])
                return
            code, out, _ = run_cli("add", "--file", f, "--now", NOW, "--category", "gym", "--start", "07:00",
                                   "--end", "08:00", env=env)
            self.assertEqual(out["entry"]["start"], "2026-12-14T07:00+05:30")


if __name__ == "__main__":
    unittest.main()
