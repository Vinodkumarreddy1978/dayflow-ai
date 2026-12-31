"""The user's data file: schema, defaults, load, migrate, save, change log.

This module is the single owner of the file's shape. Everything else reads and
writes through it. The schema is documented field by field in
references/data-format.md; keep the two in step.
"""

import copy
import difflib
import json
import os
import re
import shutil
from datetime import date

from . import VERSION
from .errors import DayFlowError
from .tz import format_local, offset_minutes_of, parse_instant

FORMAT = "dayflow-data"
SCHEMA_VERSION = 1
CHANGE_LOG_LIMIT = 200
DISTRACTED_GROUP_ID = "distracted-time"
DISTRACTED_WEIGHT = -0.8
ABOUT = (
    "DayFlow data file. Edit with care: times are local with their UTC offset, "
    "durations are derived from start and end. Field guide: references/data-format.md "
    "in the DayFlow skill."
)

# Seeded exactly as the DayFlow app seeds a new account (migration 0009).
DEFAULT_GROUPS = [
    ("work", "Work", "#2563eb", 0.8),
    ("learning", "Learning", "#4f46e5", 1.0),
    ("health", "Health", "#16a34a", 0.9),
    ("personal", "Personal", "#0891b2", 0.3),
    ("entertainment", "Entertainment", "#9333ea", 0.0),
    (DISTRACTED_GROUP_ID, "Distracted Time", "#e11d48", DISTRACTED_WEIGHT),
]
DEFAULT_CATEGORIES = [
    ("office", "Office", "work"),
    ("meetings", "Meetings", "work"),
    ("email", "Email", "work"),
    ("reading", "Reading", "learning"),
    ("courses", "Courses", "learning"),
    ("practice", "Practice", "learning"),
    ("gym", "Gym", "health"),
    ("walking", "Walking", "health"),
    ("sleep", "Sleep", "health"),
    ("family", "Family", "personal"),
    ("chores", "Chores", "personal"),
    ("travel", "Travel", "personal"),
    ("movies", "Movies", "entertainment"),
    ("music", "Music", "entertainment"),
    ("gaming", "Gaming", "entertainment"),
    ("social-media", "Social Media", DISTRACTED_GROUP_ID),
    ("random-browsing", "Random Browsing", DISTRACTED_GROUP_ID),
]

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
TOP_LEVEL_ORDER = [
    "format", "schema_version", "written_by", "about", "created_at", "updated_at",
    "settings", "groups", "categories", "goals", "entries", "calendar", "changes",
]
COLLECTIONS = ("entries", "categories", "groups", "goals", "calendar.tombstones")

# from_version -> function(data) returning data at from_version + 1.
# Each function must keep every field it does not understand.
MIGRATIONS = {}


def default_settings(timezone_name):
    return {
        "timezone": timezone_name,
        "utc_offset_fallback": None,
        "week_starts_on": "monday",
        "productivity_enabled": True,
        "reminders": {
            "daily_enabled": True,
            "daily_time": "21:00",
            "weekly_enabled": True,
            "weekly_day": "sunday",
            "weekly_time": "18:00",
        },
        "calendar": {
            "enabled": True,
            "category": "meetings",
            "store_titles": True,
            "my_emails": [],
            "tentative": "ask",
            "lookback_days": 14,
        },
    }


def new_data(timezone_name, now, tz):
    stamp = format_local(now, tz)
    return {
        "format": FORMAT,
        "schema_version": SCHEMA_VERSION,
        "written_by": "dayflow-skill %s" % VERSION,
        "about": ABOUT,
        "created_at": stamp,
        "updated_at": stamp,
        "settings": default_settings(timezone_name),
        "groups": [
            {
                "id": gid,
                "name": name,
                "color": color,
                "weight": weight,
                "is_distraction": gid == DISTRACTED_GROUP_ID,
                "is_system": gid == DISTRACTED_GROUP_ID,
                "archived": False,
            }
            for gid, name, color, weight in DEFAULT_GROUPS
        ],
        "categories": [
            {"id": cid, "name": name, "group": group, "color": None, "archived": False}
            for cid, name, group in DEFAULT_CATEGORIES
        ],
        "goals": [],
        "entries": [],
        "calendar": {"last_sync": None, "tombstones": []},
        "changes": [],
    }


# ---------------------------------------------------------------------------
# Load / migrate / save
# ---------------------------------------------------------------------------


def load(path):
    """Returns (data, notes). Raises DayFlowError with a fix for every failure."""
    if not path:
        raise DayFlowError("No data file given.", "Pass --file path/to/dayflow-data.json.")
    if not os.path.exists(path):
        raise DayFlowError(
            "There is no DayFlow data file at %s." % path,
            "If you are new, run `init`. If you have a file, give its path or upload it.",
        )
    try:
        with open(path, "r", encoding="utf-8-sig") as handle:
            text = handle.read()
    except UnicodeDecodeError:
        raise DayFlowError("%s is not a text file." % path, "Use the dayflow-data.json file.")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise DayFlowError(
            "The data file is not valid JSON: %s at line %d, column %d."
            % (error.msg, error.lineno, error.colno),
            "Fix that line (often a missing comma or quote after a hand edit), or go back to "
            "%s.bak or your last downloaded copy." % os.path.basename(path),
        )
    return check_and_migrate(data)


def check_and_migrate(data):
    notes = []
    if not isinstance(data, dict):
        raise DayFlowError("This file is not a DayFlow data file.", "Run `init` to create one.")
    if "dayflow_export_version" in data:
        raise DayFlowError(
            "This is a download from the DayFlow website, not a DayFlow data file.",
            "Bring it in with `import-website --export <that file>`.",
        )
    if data.get("format") != FORMAT:
        raise DayFlowError(
            "This file is not a DayFlow data file (no \"format\": \"dayflow-data\").",
            "Check you picked the right file, or run `init` to start a new one.",
        )
    version = data.get("schema_version")
    if not isinstance(version, int) or version < 1:
        raise DayFlowError(
            "The data file has no valid schema_version.",
            "Restore it from the .bak file or your last downloaded copy.",
        )
    if version > SCHEMA_VERSION:
        raise DayFlowError(
            "This data file was written by a newer DayFlow skill (schema %d; this skill "
            "understands up to %d)." % (version, SCHEMA_VERSION),
            "Update the skill to the latest version. Your file has not been changed.",
        )
    while data["schema_version"] < SCHEMA_VERSION:
        current = data["schema_version"]
        step = MIGRATIONS.get(current)
        if step is None:
            raise DayFlowError(
                "No upgrade path from schema %d." % current,
                "Update the skill to the latest version.",
            )
        data = step(data)
        data["schema_version"] = current + 1
        data.setdefault("migrations", []).append({"from": current, "to": current + 1})
        notes.append("Upgraded the data file from schema %d to %d." % (current, current + 1))

    settings = data.setdefault("settings", {})
    defaults = default_settings(settings.get("timezone") or "UTC")
    for key, value in defaults.items():
        if key not in settings:
            settings[key] = copy.deepcopy(value)
        elif isinstance(value, dict) and isinstance(settings[key], dict):
            for sub, subvalue in value.items():
                settings[key].setdefault(sub, copy.deepcopy(subvalue))
    for key in ("groups", "categories", "goals", "entries", "changes"):
        if not isinstance(data.get(key), list):
            if key in data:
                raise DayFlowError(
                    "The %r section of the data file should be a list." % key,
                    "Restore it from the .bak file or your last downloaded copy.",
                )
            data[key] = []
    calendar = data.setdefault("calendar", {})
    calendar.setdefault("last_sync", None)
    calendar.setdefault("tombstones", [])
    return data, notes


def _format(value, indent):
    pad = "  " * indent
    if isinstance(value, dict) and value:
        lines = [
            "%s  %s: %s" % (pad, json.dumps(k, ensure_ascii=False), _format(v, indent + 1))
            for k, v in value.items()
        ]
        return "{\n" + ",\n".join(lines) + "\n" + pad + "}"
    if isinstance(value, list) and value and all(isinstance(v, dict) for v in value):
        lines = [pad + "  " + json.dumps(v, ensure_ascii=False) for v in value]
        return "[\n" + ",\n".join(lines) + "\n" + pad + "]"
    return json.dumps(value, ensure_ascii=False)


def dumps(data):
    """One key per line at the top, one entry per line in every list."""
    ordered = {k: data[k] for k in TOP_LEVEL_ORDER if k in data}
    ordered.update({k: v for k, v in data.items() if k not in ordered})
    return _format(ordered, 0) + "\n"


def save(path, data, now, tz):
    data["written_by"] = "dayflow-skill %s" % VERSION
    data["updated_at"] = format_local(now, tz)
    data["entries"].sort(key=lambda e: (entry_start_key(e), str(e.get("id"))))
    text = dumps(data)
    json.loads(text)
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    if os.path.exists(path):
        shutil.copyfile(path, path + ".bak")
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    os.replace(temp, path)


def entry_start_key(entry):
    try:
        return parse_instant(entry.get("start")).timestamp()
    except (ValueError, TypeError):
        return 0.0


def latest_offset_minutes(data):
    for entry in sorted(data.get("entries", []), key=entry_start_key, reverse=True):
        offset = offset_minutes_of(entry.get("start"))
        if offset is not None:
            return offset
    return offset_minutes_of(data.get("created_at"))


# ---------------------------------------------------------------------------
# Lookups
# ---------------------------------------------------------------------------


def slugify(text):
    slug = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")
    return slug[:40] or "item"


def unique_id(base, existing):
    candidate = base
    n = 2
    while candidate in existing:
        candidate = "%s-%d" % (base, n)
        n += 1
    return candidate


def get_list(data, collection):
    if collection == "calendar.tombstones":
        return data.setdefault("calendar", {}).setdefault("tombstones", [])
    return data.setdefault(collection, [])


def by_id(data, collection, item_id):
    for item in get_list(data, collection):
        if item.get("id") == item_id:
            return item
    return None


def _find(items, text, kind):
    wanted = str(text).strip().lower()
    for item in items:
        if str(item.get("id", "")).lower() == wanted:
            return item
    matches = [i for i in items if str(i.get("name", "")).strip().lower() == wanted]
    if len(matches) == 1:
        return matches[0]
    names = [str(i.get("name")) for i in items if not i.get("archived")]
    close = difflib.get_close_matches(str(text), names, n=3, cutoff=0.5)
    hint = ("Did you mean: %s?" % ", ".join(close)) if close else (
        "Existing %ss: %s." % (kind, ", ".join(names))
    )
    raise DayFlowError("There is no %s called %r." % (kind, text), hint)


def find_category(data, text):
    return _find(data["categories"], text, "category")


def find_group(data, text):
    return _find(data["groups"], text, "group")


def week_start_index(settings):
    """settings.week_starts_on as the app's integer, 0 = Sunday."""
    value = settings.get("week_starts_on", "monday")
    if isinstance(value, int) and 0 <= value <= 6:
        return value
    name = str(value).strip().lower()
    if name in WEEKDAYS:
        return (WEEKDAYS.index(name) + 1) % 7
    return 1


def created_local_date(data, tz):
    try:
        instant = parse_instant(data.get("created_at"))
    except ValueError:
        instant = None
    return instant.astimezone(tz).date() if instant else None


# ---------------------------------------------------------------------------
# Change log and undo
# ---------------------------------------------------------------------------


class Change:
    """Records every mutation so `undo` can reverse it exactly."""

    def __init__(self, data, action, now, tz):
        self.data = data
        self.action = action
        self.now = now
        self.tz = tz
        self.ops = []
        self.summary = []

    def add(self, collection, item):
        get_list(self.data, collection).append(item)
        self.ops.append({"op": "add", "collection": collection, "item": copy.deepcopy(item)})
        return item

    def remove(self, collection, item_id):
        items = get_list(self.data, collection)
        for index, item in enumerate(items):
            if item.get("id") == item_id:
                del items[index]
                self.ops.append({"op": "remove", "collection": collection, "item": copy.deepcopy(item)})
                return item
        raise DayFlowError("Nothing with id %r to remove." % item_id)

    def update(self, collection, item_id, changes):
        item = by_id(self.data, collection, item_id)
        if item is None:
            raise DayFlowError("Nothing with id %r to change." % item_id)
        before = copy.deepcopy(item)
        for key, value in changes.items():
            item[key] = value
        if before != item:
            self.ops.append(
                {"op": "update", "collection": collection, "before": before, "after": copy.deepcopy(item)}
            )
        return item

    def settings(self, mutate):
        before = copy.deepcopy(self.data["settings"])
        mutate(self.data["settings"])
        if before != self.data["settings"]:
            self.ops.append({"op": "settings", "before": before, "after": copy.deepcopy(self.data["settings"])})

    def note(self, text):
        self.summary.append(text)

    def commit(self):
        if not self.ops:
            return None
        changes = self.data["changes"]
        seq = (changes[-1].get("seq", 0) + 1) if changes else 1
        record = {
            "seq": seq,
            "at": format_local(self.now, self.tz),
            "action": self.action,
            "summary": "; ".join(self.summary) or self.action,
            "ops": self.ops,
        }
        changes.append(record)
        if len(changes) > CHANGE_LOG_LIMIT:
            del changes[: len(changes) - CHANGE_LOG_LIMIT]
        return record


def undo(data):
    """Reverses the most recent change. Repeatable; there is no redo."""
    if not data["changes"]:
        raise DayFlowError("There is nothing to undo.", "The change log is empty.")
    record = data["changes"][-1]
    trial = copy.deepcopy(data)
    for op in reversed(record.get("ops", [])):
        kind = op.get("op")
        if kind == "settings":
            trial["settings"] = copy.deepcopy(op["before"])
            continue
        items = get_list(trial, op.get("collection"))
        if kind == "add":
            target = op["item"].get("id")
            index = next((i for i, it in enumerate(items) if it.get("id") == target), None)
            if index is None:
                raise DayFlowError(
                    "Cannot undo %r: the item it added (%s) is no longer there." % (record["action"], target),
                    "It was probably edited by hand. Nothing was changed.",
                )
            del items[index]
        elif kind == "remove":
            items.append(copy.deepcopy(op["item"]))
        elif kind == "update":
            target = op["after"].get("id")
            index = next((i for i, it in enumerate(items) if it.get("id") == target), None)
            if index is None:
                raise DayFlowError(
                    "Cannot undo %r: the item it changed (%s) is no longer there." % (record["action"], target),
                    "It was probably edited by hand. Nothing was changed.",
                )
            items[index] = copy.deepcopy(op["before"])
        else:
            raise DayFlowError("The change log has an unknown step %r." % kind)
    trial["changes"].pop()
    data.clear()
    data.update(trial)
    return record


def today_local(now, tz):
    return now.astimezone(tz).date()


def iso(day):
    return day.isoformat() if isinstance(day, date) else day
