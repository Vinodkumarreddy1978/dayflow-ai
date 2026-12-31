#!/usr/bin/env python3
"""DayFlow: time tracking in a single file, run by your AI assistant.

Standard library only (Python 3.9+). Every command prints JSON:
  {"ok": true, ...}                                  success
  {"ok": false, "error": ..., "hint": ...}           exit 2, fixable problem
  {"ok": false, "needsConfirmation": true, ...}      exit 3, ask the user, then re-run

Run `python dayflow.py --help` or see references/commands.md.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dayflow_lib import VERSION  # noqa: E402
from dayflow_lib import calsync, csvexport, entries, importer, manage, metrics, reminders, render, store  # noqa: E402
from dayflow_lib.errors import DayFlowError, NeedsConfirmation  # noqa: E402
from dayflow_lib.tz import (  # noqa: E402
    parse_instant, parse_utc_offset, registry_zone, resolve_user_timezone, zoneinfo_available,
)
from dayflow_lib.winzones import WINDOWS_TO_IANA  # noqa: E402

DEFAULT_FILE = "dayflow-data.json"


def _now(args):
    if getattr(args, "now", None):
        try:
            return parse_instant(args.now)
        except ValueError:
            raise DayFlowError("--now must be an ISO time with offset, e.g. 2026-12-20T20:30+05:30.")
    return datetime.now(timezone.utc)


def _open(args):
    data, notes = store.load(args.file)
    warnings = []
    fallback = data["settings"].get("utc_offset_fallback")
    offset = parse_utc_offset(fallback) if fallback else store.latest_offset_minutes(data)
    tz = resolve_user_timezone(data["settings"].get("timezone"), offset, warnings)
    return data, tz, notes + warnings


def _detect_timezone():
    name = os.environ.get("TZ")
    if name and "/" in name:
        return name, "TZ environment variable"
    if sys.platform == "win32":
        try:
            import winreg

            path = r"SYSTEM\CurrentControlSet\Control\TimeZoneInformation"
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
                windows_name = winreg.QueryValueEx(key, "TimeZoneKeyName")[0]
            if windows_name in WINDOWS_TO_IANA:
                return WINDOWS_TO_IANA[windows_name], "Windows setting %r" % windows_name
        except OSError:
            pass
    try:
        link = os.path.realpath("/etc/localtime")
        if "zoneinfo/" in link:
            return link.split("zoneinfo/", 1)[1], "/etc/localtime"
    except OSError:
        pass
    return None, None


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


def cmd_version(args):
    return {"version": VERSION, "schemaVersion": store.SCHEMA_VERSION, "python": sys.version.split()[0],
            "zoneinfoData": zoneinfo_available(),
            "windowsRegistryZones": sys.platform == "win32" and registry_zone("India Standard Time") is not None}


def cmd_detect_timezone(args):
    name, source = _detect_timezone()
    return {"timezone": name, "source": source,
            "note": "Only a guess from this computer. In a web chat this is the server's zone, not the user's. "
                    "Confirm with the user before using it."}


def cmd_init(args):
    if os.path.exists(args.file):
        raise DayFlowError("%s already exists, so nothing was created." % args.file,
                           "Use that file, or give --file a new name.")
    fallback = manage._offset(args.utc_offset) if args.utc_offset else None
    warnings = []
    tz = resolve_user_timezone(args.timezone, parse_utc_offset(fallback) if fallback else None, warnings)
    now = _now(args)
    data = store.new_data(args.timezone, now, tz)
    data["settings"]["week_starts_on"] = manage._weekday(args.week_start)
    data["settings"]["utc_offset_fallback"] = fallback
    store.save(args.file, data, now, tz)
    return {"created": os.path.abspath(args.file), "timezone": args.timezone,
            "groups": [g["name"] for g in data["groups"]], "categories": len(data["categories"]),
            "notes": warnings}, True


def cmd_info(args):
    data, tz, notes = _open(args)
    now = _now(args)
    running = [entries.entry_view(data, e, tz, now) for e in entries.running_entries(data)]
    return {"file": os.path.abspath(args.file), "schemaVersion": data["schema_version"],
            "writtenBy": data.get("written_by"), "skillVersion": VERSION, "createdAt": data.get("created_at"),
            "timezone": data["settings"].get("timezone"), "weekStartsOn": data["settings"].get("week_starts_on"),
            "counts": {k: len(data[k]) for k in ("entries", "categories", "groups", "goals", "changes")},
            "running": running, "lastCalendarSync": data["calendar"].get("last_sync"),
            "lastChange": (data["changes"][-1]["summary"] if data["changes"] else None), "notes": notes}


def cmd_validate(args):
    data, tz, notes = _open(args)
    result = entries.validate(data, tz, _now(args))
    result["notes"] = notes
    return result


def _mutating(func):
    def run(args):
        data, tz, notes = _open(args)
        now = _now(args)
        result = func(args, data, tz, now)
        store.save(args.file, data, now, tz)
        if notes:
            result.setdefault("notes", []).extend(notes)
        return result, True
    return run


@_mutating
def cmd_add(args, data, tz, now):
    return entries.add_entry(data, tz, now, args.category, args.start, args.end, args.note, args.allow_overlap)


@_mutating
def cmd_start(args, data, tz, now):
    return entries.start_entry(data, tz, now, args.category, args.at, args.note, args.stop_running, args.allow_overlap)


@_mutating
def cmd_stop(args, data, tz, now):
    return entries.stop_entry(data, tz, now, args.at, args.id)


@_mutating
def cmd_edit(args, data, tz, now):
    return entries.edit_entry(data, tz, now, args.id, args.start, args.end, args.category, args.note,
                              args.allow_overlap, args.clear_note)


@_mutating
def cmd_delete(args, data, tz, now):
    return entries.delete_entry(data, tz, now, args.id)


@_mutating
def cmd_undo(args, data, tz, now):
    record = store.undo(data)
    return {"undone": record["summary"], "at": record["at"],
            "next": data["changes"][-1]["summary"] if data["changes"] else None}


def cmd_list(args):
    data, tz, notes = _open(args)
    result = entries.list_entries(data, tz, _now(args), args.date_from, args.date_to, args.category)
    result["notes"] = notes
    return result


def cmd_history(args):
    data, _, _ = _open(args)
    return {"changes": [{"seq": c.get("seq"), "at": c.get("at"), "summary": c.get("summary")}
                        for c in data["changes"][-args.limit:]][::-1]}


def cmd_report(args):
    data, tz, notes = _open(args)
    report = metrics.build_report(data, tz, _now(args), args.period, args.date, args.date_from, args.date_to, args.top)
    report["warnings"] = notes + report["warnings"]
    report["computedBy"] = "dayflow script %s" % VERSION
    if args.chart:
        with open(args.chart, "w", encoding="utf-8") as handle:
            handle.write(render.svg_chart(report))
        report["chart"] = os.path.abspath(args.chart)
    if args.format == "text":
        return render.text_report(report)
    return report


def cmd_category(args):
    if args.action == "list":
        data, _, _ = _open(args)
        return {"groups": [dict(g, categories=[c for c in data["categories"] if c.get("group") == g["id"]])
                           for g in data["groups"]]}
    return _mutating(_category_change)(args)


def _category_change(args, data, tz, now):
    if args.action == "add":
        return manage.category_add(data, tz, now, args.name, args.group, args.color)
    if args.action == "delete":
        return manage.category_delete(data, tz, now, args.id)
    archived = {"archive": True, "unarchive": False}.get(args.action)
    return manage.category_update(data, tz, now, args.id, args.name if args.action == "rename" else None,
                                  args.group if args.action == "move" else None, args.color, archived)


def cmd_group(args):
    if args.action == "list":
        data, _, _ = _open(args)
        return {"groups": data["groups"]}
    return _mutating(_group_change)(args)


def _group_change(args, data, tz, now):
    if args.action == "add":
        return manage.group_add(data, tz, now, args.name, args.weight or 0.0, args.color, args.distraction)
    if args.action == "delete":
        return manage.group_delete(data, tz, now, args.id)
    archived = {"archive": True, "unarchive": False}.get(args.action)
    return manage.group_update(data, tz, now, args.id, args.name if args.action == "rename" else None,
                               args.weight if args.action == "weight" else None, args.color, None, archived)


def cmd_goal(args):
    if args.action == "list":
        data, tz, _ = _open(args)
        now = _now(args)
        model = metrics.Model(data, tz, now)
        return {"goals": [metrics.goal_status(model, g, model.today) for g in data["goals"]]}
    return _mutating(_goal_change)(args)


def _goal_change(args, data, tz, now):
    if args.action == "add":
        if not (args.target and args.period and args.direction and args.minutes):
            raise DayFlowError("goal add needs --target, --period, --direction and --minutes.")
        return manage.goal_add(data, tz, now, args.target, args.period, args.direction, args.minutes)
    if args.action == "delete":
        return manage.goal_delete(data, tz, now, args.id)
    active = None if args.active is None else manage._bool(args.active)
    return manage.goal_update(data, tz, now, args.id, args.minutes, active)


def cmd_settings(args):
    if args.action == "show":
        data, _, _ = _open(args)
        return {"settings": data["settings"]}
    if not args.key or args.value is None:
        raise DayFlowError("settings set needs a key and a value.", "Example: settings set week_starts_on sunday")
    return _mutating(lambda a, d, t, n: manage.settings_set(d, t, n, a.key, a.value))(args)


def cmd_calendar(args):
    data, tz, notes = _open(args)
    now = _now(args)
    if not data["settings"]["calendar"].get("enabled", True):
        raise DayFlowError("Calendar sync is switched off.", "settings set calendar.enabled true")
    ics_text = None
    if args.ics:
        try:
            with open(args.ics, "r", encoding="utf-8-sig", errors="replace") as handle:
                ics_text = handle.read()
        except OSError as error:
            raise DayFlowError("Could not open %s: %s." % (args.ics, error.strerror))
    elif not args.events:
        raise DayFlowError("Give a calendar: --ics <file.ics> or --events <events.json>.")
    lo = parse_instant(args.date_from + "T00:00", tz) if args.date_from else None
    hi = parse_instant(args.date_to + "T23:59", tz) if args.date_to else None
    result, changed = calsync.sync(data, tz, now, ics_text=ics_text, events=args.events, window_from=lo,
                                   window_to=hi, accept=args.accept or (), reject=args.reject or (), dry_run=args.dry_run)
    if not args.dry_run:
        store.save(args.file, data, now, tz)
    result["notes"] = result.get("notes", []) + notes
    return result, not args.dry_run


def cmd_reminders(args):
    data, tz, notes = _open(args)
    now = _now(args)
    overrides = {}
    if args.daily_time:
        overrides["daily_time"] = manage._clock(args.daily_time)
    if args.weekly_day:
        overrides["weekly_day"] = manage._weekday(args.weekly_day)
    if args.weekly_time:
        overrides["weekly_time"] = manage._clock(args.weekly_time)
    if args.no_daily:
        overrides["daily_enabled"] = False
    if args.no_weekly:
        overrides["weekly_enabled"] = False
    if overrides:
        change = store.Change(data, "reminder settings", now, tz)
        change.settings(lambda s: s["reminders"].update(overrides))
        change.note("Updated reminder settings")
        change.commit()
    text, made = reminders.build_reminders(data["settings"]["reminders"], now, tz)
    with open(args.out, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    store.save(args.file, data, now, tz)
    return {"file": os.path.abspath(args.out), "reminders": made, "notes": notes}, True


def cmd_import_website(args):
    export = importer.read_export(args.export)
    now = _now(args)
    existing = None
    if os.path.exists(args.file):
        existing, _ = store.load(args.file)
    data, tz, report = importer.import_export(export, existing, now, args.timezone)
    store.save(args.file, data, now, tz)
    report["file"] = os.path.abspath(args.file)
    return report, True


def cmd_export_csv(args):
    data, tz, notes = _open(args)
    text, count = csvexport.entries_csv(data, tz, _now(args), args.date_from, args.date_to)
    with open(args.out, "w", encoding="utf-8-sig", newline="") as handle:
        handle.write(text)
    return {"file": os.path.abspath(args.out), "rows": count, "notes": notes}


# ---------------------------------------------------------------------------


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--file", default=os.environ.get("DAYFLOW_FILE", DEFAULT_FILE),
                        help="Data file (default: $DAYFLOW_FILE or ./dayflow-data.json)")
    common.add_argument("--now", help="Treat this ISO time as now (for testing or replaying).")

    parser = argparse.ArgumentParser(prog="dayflow", description="DayFlow time tracking in one file.")
    sub = parser.add_subparsers(dest="command")

    def command(name, func, help_text):
        p = sub.add_parser(name, parents=[common], help=help_text)
        p.set_defaults(func=func)
        return p

    command("version", cmd_version, "Show the skill version.")
    command("detect-timezone", cmd_detect_timezone, "Guess this computer's time zone.")
    p = command("init", cmd_init, "Create a new data file with the default categories.")
    p.add_argument("--timezone", required=True, help="IANA zone, e.g. Asia/Kolkata or America/New_York")
    p.add_argument("--week-start", default="monday")
    p.add_argument("--utc-offset", help="Only if this Python has no time zone data, e.g. +05:30.")
    command("info", cmd_info, "Summary of the data file.")
    command("validate", cmd_validate, "Check the file after a hand edit.")

    p = command("add", cmd_add, "Log a finished activity.")
    p.add_argument("--category", required=True)
    p.add_argument("--start", required=True)
    p.add_argument("--end", required=True)
    p.add_argument("--note")
    p.add_argument("--allow-overlap", action="store_true")

    p = command("start", cmd_start, "Start a running activity.")
    p.add_argument("--category", required=True)
    p.add_argument("--at")
    p.add_argument("--note")
    p.add_argument("--stop-running", action="store_true")
    p.add_argument("--allow-overlap", action="store_true")

    p = command("stop", cmd_stop, "Stop the running activity.")
    p.add_argument("--at")
    p.add_argument("--id")

    p = command("edit", cmd_edit, "Change an entry.")
    p.add_argument("--id", required=True)
    p.add_argument("--start")
    p.add_argument("--end")
    p.add_argument("--category")
    p.add_argument("--note")
    p.add_argument("--clear-note", action="store_true")
    p.add_argument("--allow-overlap", action="store_true")

    p = command("delete", cmd_delete, "Delete an entry.")
    p.add_argument("--id", required=True)
    command("undo", cmd_undo, "Undo the most recent change.")

    p = command("list", cmd_list, "List entries for a day or range.")
    p.add_argument("--from", dest="date_from")
    p.add_argument("--to", dest="date_to")
    p.add_argument("--category")
    p = command("history", cmd_history, "Recent changes.")
    p.add_argument("--limit", type=int, default=10)

    p = command("report", cmd_report, "Daily, weekly, monthly, all-time or custom report.")
    p.add_argument("--period", choices=["day", "week", "month", "all"], default="week")
    p.add_argument("--date", help="A day inside the period (default today).")
    p.add_argument("--from", dest="date_from")
    p.add_argument("--to", dest="date_to")
    p.add_argument("--top", type=int, default=10)
    p.add_argument("--format", choices=["json", "text"], default="json")
    p.add_argument("--chart", help="Also write an SVG chart to this path.")

    p = command("category", cmd_category, "Manage categories.")
    p.add_argument("action", choices=["list", "add", "rename", "move", "archive", "unarchive", "delete"])
    p.add_argument("--id")
    p.add_argument("--name")
    p.add_argument("--group")
    p.add_argument("--color")

    p = command("group", cmd_group, "Manage groups and productivity weights.")
    p.add_argument("action", choices=["list", "add", "rename", "weight", "archive", "unarchive", "delete"])
    p.add_argument("--id")
    p.add_argument("--name")
    p.add_argument("--weight", type=float)
    p.add_argument("--color")
    p.add_argument("--distraction", action="store_true")

    p = command("goal", cmd_goal, "Manage goals.")
    p.add_argument("action", choices=["list", "add", "edit", "delete"])
    p.add_argument("--id")
    p.add_argument("--target")
    p.add_argument("--period", choices=["daily", "weekly", "monthly"])
    p.add_argument("--direction", choices=["at_least", "at_most"])
    p.add_argument("--minutes", type=int)
    p.add_argument("--active")

    p = command("settings", cmd_settings, "Show or change settings.")
    p.add_argument("action", choices=["show", "set"])
    p.add_argument("key", nargs="?")
    p.add_argument("value", nargs="?")

    p = command("calendar", cmd_calendar, "Sync meetings from a calendar.")
    p.add_argument("action", choices=["sync"])
    p.add_argument("--ics")
    p.add_argument("--events")
    p.add_argument("--from", dest="date_from")
    p.add_argument("--to", dest="date_to")
    p.add_argument("--accept", action="append")
    p.add_argument("--reject", action="append")
    p.add_argument("--dry-run", action="store_true")

    p = command("reminders", cmd_reminders, "Write a reminders .ics file.")
    p.add_argument("--out", default="dayflow-reminders.ics")
    p.add_argument("--daily-time")
    p.add_argument("--weekly-day")
    p.add_argument("--weekly-time")
    p.add_argument("--no-daily", action="store_true")
    p.add_argument("--no-weekly", action="store_true")

    p = command("import-website", cmd_import_website, "Import the DayFlow website's data download.")
    p.add_argument("--export", required=True)
    p.add_argument("--timezone")

    p = command("export-csv", cmd_export_csv, "Write entries to a CSV file.")
    p.add_argument("--out", default="dayflow-entries.csv")
    p.add_argument("--from", dest="date_from")
    p.add_argument("--to", dest="date_to")
    return parser


def _emit(payload, stream=None):
    stream = stream or sys.stdout
    stream.write(json.dumps(payload, indent=2, ensure_ascii=False, default=str) + "\n")


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 0
    try:
        outcome = args.func(args)
    except NeedsConfirmation as ask:
        _emit({"ok": False, "needsConfirmation": True, "question": ask.question, "options": ask.options,
               "details": ask.details, "saved": False})
        return 3
    except DayFlowError as error:
        _emit({"ok": False, "error": error.message, "hint": error.hint, "saved": False})
        return 2
    except Exception as error:
        if os.environ.get("DAYFLOW_DEBUG") == "1":
            raise
        _emit({"ok": False, "error": "Unexpected problem: %s: %s" % (type(error).__name__, error),
               "hint": "Your data file was not changed. Report this with the command you ran (set DAYFLOW_DEBUG=1 for details).",
               "saved": False})
        return 1
    saved = False
    if isinstance(outcome, tuple):
        outcome, saved = outcome
    if isinstance(outcome, str):
        sys.stdout.write(outcome)
        return 0
    payload = {"ok": True, "command": args.command, "version": VERSION}
    if saved:
        payload["saved"] = os.path.abspath(args.file)
        payload["remember"] = ("The data file changed. In a web chat, give the user the updated file to download "
                               "before the conversation ends.")
    payload.update(outcome if isinstance(outcome, dict) else {"result": outcome})
    _emit(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
