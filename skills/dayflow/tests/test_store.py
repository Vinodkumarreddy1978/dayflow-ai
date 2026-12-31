import json
import os
import unittest

from helpers import IST, TempDir, fresh, ist
from dayflow_lib import manage, store
from dayflow_lib.errors import DayFlowError


class Defaults(unittest.TestCase):
    def test_new_file_matches_app_seed(self):
        data = fresh()
        groups = {g["id"]: g for g in data["groups"]}
        self.assertEqual(groups["work"]["weight"], 0.8)
        self.assertEqual(groups["entertainment"]["weight"], 0.0)
        distracted = groups["distracted-time"]
        self.assertTrue(distracted["is_system"] and distracted["is_distraction"])
        self.assertEqual(distracted["weight"], -0.8)
        self.assertEqual(len(data["categories"]), 17)
        self.assertEqual(data["schema_version"], store.SCHEMA_VERSION)
        self.assertEqual(data["settings"]["calendar"]["category"], "meetings")

    def test_distracted_weight_is_locked(self):
        data = fresh()
        with self.assertRaises(DayFlowError) as ctx:
            manage.group_update(data, IST, ist(2026, 12, 2), "Distracted Time", weight=0.5)
        self.assertEqual(ctx.exception.message, manage.LOCKED_WEIGHT_MESSAGE)
        manage.group_update(data, IST, ist(2026, 12, 2), "Work", weight=0.5)
        self.assertEqual(store.find_group(data, "work")["weight"], 0.5)

    def test_distracted_cannot_be_deleted_or_renamed(self):
        data = fresh()
        with self.assertRaises(DayFlowError):
            manage.group_delete(data, IST, ist(2026, 12, 2), "distracted-time")
        with self.assertRaises(DayFlowError):
            manage.group_update(data, IST, ist(2026, 12, 2), "distracted-time", name="Fun")


class FileHandling(unittest.TestCase):
    def test_round_trip_one_entry_per_line_and_backup(self):
        with TempDir() as tmp:
            path = os.path.join(tmp, "d.json")
            data = fresh()
            store.save(path, data, ist(2026, 12, 2), IST)
            store.save(path, data, ist(2026, 12, 3), IST)
            self.assertTrue(os.path.exists(path + ".bak"))
            loaded, notes = store.load(path)
            self.assertEqual(loaded["categories"], data["categories"])
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
            self.assertIn('\n    {"id": "office", "name": "Office"', text)
            self.assertTrue(text.startswith('{\n  "format": "dayflow-data",\n  "schema_version": 1,'))

    def test_unknown_fields_survive(self):
        with TempDir() as tmp:
            path = os.path.join(tmp, "d.json")
            data = fresh()
            data["my_notes"] = {"keep": True}
            data["categories"][0]["emoji"] = "x"
            store.save(path, data, ist(2026, 12, 2), IST)
            loaded, _ = store.load(path)
            self.assertEqual(loaded["my_notes"], {"keep": True})
            self.assertEqual(loaded["categories"][0]["emoji"], "x")

    def test_broken_json_gives_line_and_fix(self):
        with TempDir() as tmp:
            path = os.path.join(tmp, "d.json")
            with open(path, "w") as handle:
                handle.write('{"format": "dayflow-data",\n "schema_version": 1\n "x": 1}')
            with self.assertRaises(DayFlowError) as ctx:
                store.load(path)
            self.assertIn("line 3", ctx.exception.message)
            self.assertIn(".bak", ctx.exception.hint)

    def test_newer_schema_is_refused_untouched(self):
        data = fresh()
        data["schema_version"] = store.SCHEMA_VERSION + 1
        with self.assertRaises(DayFlowError) as ctx:
            store.check_and_migrate(data)
        self.assertIn("newer", ctx.exception.message)

    def test_website_export_is_recognised(self):
        with self.assertRaises(DayFlowError) as ctx:
            store.check_and_migrate({"dayflow_export_version": 1, "tables": {}})
        self.assertIn("import-website", ctx.exception.hint)

    def test_missing_sections_are_added_not_dropped(self):
        data = fresh()
        del data["goals"]
        del data["settings"]["calendar"]["tentative"]
        migrated, _ = store.check_and_migrate(json.loads(json.dumps(data)))
        self.assertEqual(migrated["goals"], [])
        self.assertEqual(migrated["settings"]["calendar"]["tentative"], "ask")


class Migration(unittest.TestCase):
    """Schema 1 is the first release, so these register a pretend schema 2."""

    def test_migration_chain_runs_through_load_without_loss(self):
        def one_to_two(data):
            for entry in data["entries"]:
                entry["tags"] = []
            data["new_section"] = {"added": True}
            return data

        old = fresh()
        saved = store.SCHEMA_VERSION
        store.SCHEMA_VERSION = 2
        store.MIGRATIONS[1] = one_to_two
        old["entries"].append({"id": "e1", "category": "office", "start": "2026-12-02T09:00+05:30",
                               "end": "2026-12-02T10:00+05:30", "status": "completed", "source": "chat",
                               "note": "kept", "legacy": 7})
        try:
            data, notes = store.check_and_migrate(old)
        finally:
            store.SCHEMA_VERSION = saved
            del store.MIGRATIONS[1]
        self.assertEqual(data["schema_version"], 2)
        self.assertEqual(data["new_section"], {"added": True})
        self.assertEqual(data["entries"][0]["legacy"], 7)
        self.assertEqual(data["entries"][0]["note"], "kept")
        self.assertEqual(data["entries"][0]["tags"], [])
        self.assertEqual(data["migrations"], [{"from": 1, "to": 2}])
        self.assertTrue(notes)
        self.assertEqual(len(data["categories"]), 17)

    def test_missing_migration_step_is_an_error(self):
        old = fresh()
        saved = store.SCHEMA_VERSION
        store.SCHEMA_VERSION = 3
        try:
            with self.assertRaises(DayFlowError):
                store.check_and_migrate(old)
        finally:
            store.SCHEMA_VERSION = saved


if __name__ == "__main__":
    unittest.main()
