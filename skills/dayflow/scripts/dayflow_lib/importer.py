"""Import the DayFlow website's "Download my data" export (JSON, version 1).

Brings over groups (the website's parent categories) with their productivity
weights, categories, entries (the website's moments), goals and the settings
that still mean something. Re-importing the same export adds nothing twice:
every imported item remembers the website id it came from.
"""

import json
import os

from .errors import DayFlowError
from .store import (
    DISTRACTED_GROUP_ID, DISTRACTED_WEIGHT, WEEKDAYS, Change, default_settings, new_data, slugify, unique_id,
)
from .tz import format_local, parse_instant, resolve_user_timezone

SUPPORTED_EXPORT_VERSIONS = {1}


def read_export(path):
    if not os.path.exists(path):
        raise DayFlowError("There is no file at %s." % path)
    if path.lower().endswith(".csv"):
        raise DayFlowError(
            "That is a single-table CSV export.",
            "On the DayFlow website, open Settings, choose Download my data, and pick JSON.",
        )
    try:
        with open(path, "r", encoding="utf-8-sig") as handle:
            export = json.load(handle)
    except (ValueError, UnicodeDecodeError) as error:
        raise DayFlowError(
            "The export is not valid JSON (%s)." % error,
            "A download that stopped partway is left incomplete on purpose; download it again.",
        )
    if not isinstance(export, dict) or "tables" not in export:
        raise DayFlowError("This is not a DayFlow website export (no \"tables\").")
    return export


def import_export(export, data, now, tz_override=None):
    """Merges the export into `data` (or a new file when data is None).

    Returns (data, tz, report).
    """
    warnings = []
    version = export.get("dayflow_export_version")
    if version not in SUPPORTED_EXPORT_VERSIONS:
        warnings.append("Export version %r is not one this skill was built for (1); importing it as version 1." % version)
    tables = export.get("tables") or {}

    def rows(name):
        value = tables.get(name)
        if value is None:
            warnings.append("The export has no %r table." % name)
            return []
        return value

    settings_rows = rows("settings")
    site = settings_rows[0] if settings_rows else {}
    tz_name = tz_override or site.get("timezone") or "UTC"
    tz = resolve_user_timezone(tz_name)
    fresh = data is None
    if fresh:
        profile = (rows("profiles") or [{}])[0]
        created = parse_instant(profile.get("created_at") or (export.get("account") or {}).get("created_at")) or now
        data = new_data(tz_name, created, tz)
        data["groups"], data["categories"] = [], []
        settings = default_settings(tz_name)
        week = site.get("week_starts_on")
        if isinstance(week, int) and 0 <= week <= 6:
            settings["week_starts_on"] = WEEKDAYS[(week - 1) % 7]
        settings["productivity_enabled"] = bool(site.get("productivity_enabled", True))
        if site.get("daily_review_time"):
            settings["reminders"]["daily_time"] = str(site["daily_review_time"])[:5]
        if "notify_weekly_review" in site:
            settings["reminders"]["weekly_enabled"] = bool(site["notify_weekly_review"])
        data["settings"] = settings

    weights = site.get("productivity_weights") or {}
    if isinstance(weights, str):
        try:
            weights = json.loads(weights)
        except ValueError:
            weights = {}

    change = Change(data, "import website export", now, tz)
    counts = {"groups": 0, "categories": 0, "entries": 0, "goals": 0, "already_present": 0}

    group_map = {}
    known = {g.get("imported_id"): g for g in data["groups"] if g.get("imported_id")}
    by_name = {str(g.get("name", "")).lower(): g for g in data["groups"]}
    for row in rows("parent_categories"):
        pid = str(row.get("id"))
        match = known.get(pid) or by_name.get(str(row.get("name", "")).lower())
        if match is None and row.get("is_system"):
            match = next((g for g in data["groups"] if g.get("is_system")), None)
        if match is not None:
            group_map[pid] = match["id"]
            counts["already_present"] += 1
            continue
        system = bool(row.get("is_system"))
        gid = DISTRACTED_GROUP_ID if system else unique_id(slugify(row.get("name")), {g["id"] for g in data["groups"]})
        try:
            weight = float(weights.get(pid, 0.0))
        except (TypeError, ValueError):
            weight = 0.0
        item = change.add("groups", {
            "id": gid, "name": str(row.get("name")), "color": row.get("color") or "#64748b",
            "weight": DISTRACTED_WEIGHT if system else round(max(-1.0, min(1.0, weight)), 2),
            "is_distraction": bool(row.get("is_distraction")), "is_system": system,
            "archived": False, "imported_id": pid,
        })
        group_map[pid] = item["id"]
        counts["groups"] += 1
    if not any(g.get("is_system") for g in data["groups"]):
        change.add("groups", {"id": DISTRACTED_GROUP_ID, "name": "Distracted Time", "color": "#e11d48",
                              "weight": DISTRACTED_WEIGHT, "is_distraction": True, "is_system": True, "archived": False})
        warnings.append("The export had no Distracted Time group, so one was added.")

    category_map = {}
    known = {c.get("imported_id"): c for c in data["categories"] if c.get("imported_id")}
    by_name = {str(c.get("name", "")).lower(): c for c in data["categories"]}
    for row in rows("categories"):
        cid = str(row.get("id"))
        match = known.get(cid) or by_name.get(str(row.get("name", "")).lower())
        if match is not None:
            category_map[cid] = match["id"]
            counts["already_present"] += 1
            continue
        group = group_map.get(str(row.get("parent_category_id")))
        if group is None:
            warnings.append("Category %r had no group in the export; it was put in a new 'Imported' group." % row.get("name"))
            group = _imported_group(data, change)
        item = change.add("categories", {
            "id": unique_id(slugify(row.get("name")), {c["id"] for c in data["categories"]}),
            "name": str(row.get("name")), "group": group, "color": row.get("color"),
            "archived": bool(row.get("is_archived")), "imported_id": cid,
        })
        category_map[cid] = item["id"]
        counts["categories"] += 1

    seen_entries = {e.get("imported_id") for e in data["entries"] if e.get("imported_id")}
    taken = {e.get("id") for e in data["entries"]}
    running = 0
    unreadable = []
    for row in rows("moments"):
        mid = str(row.get("id"))
        if mid in seen_entries:
            counts["already_present"] += 1
            continue
        category = category_map.get(str(row.get("category_id")))
        try:
            start = parse_instant(row.get("start_at"))
            end = parse_instant(row.get("end_at"))
        except ValueError:
            start = None
        if category is None or start is None:
            unreadable.append(mid)
            continue
        status = row.get("status") or ("completed" if end else "pending")
        if end is None:
            running += 1
        local = start.astimezone(tz)
        entry = {
            "id": unique_id("e-%s-%s" % (local.strftime("%Y%m%d-%H%M"), category), taken),
            "category": category,
            "start": format_local(start, tz),
            "end": format_local(end, tz) if end else None,
            "status": "running" if end is None else ("auto_closed" if status == "auto_closed" else "completed"),
            "source": "import",
            "note": row.get("note"),
            "imported_id": mid,
        }
        taken.add(entry["id"])
        change.add("entries", entry)
        counts["entries"] += 1
    if unreadable:
        warnings.append("%d entries could not be read (missing category or start) and were not imported: %s"
                        % (len(unreadable), ", ".join(unreadable[:10])))
    if running:
        warnings.append("%d entries were still running on the website; they are running here too. Stop them "
                        "with the time they really ended." % running)

    seen_goals = {g.get("imported_id") for g in data["goals"] if g.get("imported_id")}
    for row in rows("goals"):
        gid = str(row.get("id"))
        if gid in seen_goals:
            counts["already_present"] += 1
            continue
        if row.get("target_type") == "category":
            target_type, target = "category", category_map.get(str(row.get("target_id")))
        else:
            target_type, target = "group", group_map.get(str(row.get("target_id")))
        if target is None:
            warnings.append("A goal pointed at a category that is not in the export and was not imported.")
            continue
        change.add("goals", {
            "id": unique_id("g-%s-%s-%s" % (target, row.get("period"), str(row.get("direction", "at_least")).replace("_", "-")),
                            {g["id"] for g in data["goals"]}),
            "target_type": target_type, "target": target, "period": row.get("period"),
            "direction": row.get("direction") or "at_least", "minutes": int(row.get("target_minutes") or 1),
            "active": bool(row.get("is_active", True)), "created_at": row.get("created_at"), "imported_id": gid,
        })
        counts["goals"] += 1

    if not data["settings"]["calendar"].get("category") or not any(
        c["id"] == data["settings"]["calendar"]["category"] for c in data["categories"]
    ):
        meetings = next((c for c in data["categories"] if c["name"].lower() == "meetings"), None)
        data["settings"]["calendar"]["category"] = meetings["id"] if meetings else None
        if meetings is None:
            warnings.append("No Meetings category was found; choose one before syncing a calendar.")

    change.note("Imported from the DayFlow website: %d entries, %d categories, %d groups, %d goals"
                % (counts["entries"], counts["categories"], counts["groups"], counts["goals"]))
    if not fresh:
        change.commit()
    skipped_tables = [t for t in ("ai_reports", "ai_usage", "push_subscriptions", "feature_flags") if tables.get(t)]
    if skipped_tables:
        warnings.append("Not imported (they belong to the website only): %s." % ", ".join(skipped_tables))
    return data, tz, {"imported": counts, "warnings": warnings, "newFile": fresh}


def _imported_group(data, change):
    for group in data["groups"]:
        if group["id"] == "imported":
            return "imported"
    change.add("groups", {"id": "imported", "name": "Imported", "color": "#64748b", "weight": 0.0,
                          "is_distraction": False, "is_system": False, "archived": False})
    return "imported"
