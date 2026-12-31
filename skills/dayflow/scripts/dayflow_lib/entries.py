"""Logging time: add, start, stop, edit, delete, list."""

import re
from datetime import date, datetime, timedelta, timezone

from .errors import DayFlowError, NeedsConfirmation
from .metrics import hm
from .store import Change, by_id, find_category, unique_id
from .tz import format_local, parse_instant

MAX_ENTRY = timedelta(hours=24)
VALID_STATUSES = ("completed", "running", "auto_closed")


def _parse_clock(text):
    """'14:00', '2pm', '2:30 pm', '1400' -> (hour, minute) or None."""
    t = text.strip().lower().replace(".", "")
    match = re.match(r"^(\d{1,2})(?::?(\d{2}))?\s*(am|pm)?$", t)
    if not match:
        return None
    hour, minute, meridiem = int(match.group(1)), int(match.group(2) or 0), match.group(3)
    if meridiem:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if meridiem == "pm" else 0)
    if hour > 23 or minute > 59:
        return None
    return hour, minute


def parse_local_day(text, today):
    word = str(text).strip().lower()
    if word == "today":
        return today
    if word == "yesterday":
        return today - timedelta(days=1)
    try:
        return date.fromisoformat(word)
    except ValueError:
        raise DayFlowError("%r is not a date." % text, "Use YYYY-MM-DD, today or yesterday.")


def parse_when(text, tz, now, base_day=None):
    """User-facing time -> (aware UTC instant, had_explicit_date).

    Accepts 'now', 'HH:MM' (on base_day or today), 'YYYY-MM-DD HH:MM',
    'today 14:00', 'yesterday 2pm', or a full ISO timestamp with offset.
    """
    raw = str(text).strip()
    if raw.lower() == "now":
        return now, True
    today = now.astimezone(tz).date()
    if re.search(r"[+-]\d{2}:?\d{2}$|Z$", raw) and "T" in raw:
        try:
            return parse_instant(raw), True
        except ValueError:
            pass
    parts = raw.replace("T", " ").split(None, 1)
    day, clock_text, explicit = base_day or today, raw, False
    if len(parts) == 2 and (re.match(r"^\d{4}-\d{2}-\d{2}$", parts[0]) or parts[0].lower() in ("today", "yesterday")):
        day, clock_text, explicit = parse_local_day(parts[0], today), parts[1], True
    clock = _parse_clock(clock_text)
    if clock is None:
        raise DayFlowError(
            "%r is not a time I can read." % text,
            "Use 14:00, 2pm, 'yesterday 13:00' or '2026-12-14 09:30'.",
        )
    naive = datetime(day.year, day.month, day.day, clock[0], clock[1])
    return naive.replace(tzinfo=tz).astimezone(timezone.utc), explicit


def entry_interval(entry, now):
    start = parse_instant(entry["start"])
    end = parse_instant(entry["end"]) if entry.get("end") else now
    return start, end


def describe(data, entry, tz, now):
    category = by_id(data, "categories", entry.get("category")) or {}
    start, end = entry_interval(entry, now)
    local_start, local_end = start.astimezone(tz), end.astimezone(tz)
    text = "%s %s-%s%s" % (
        category.get("name", entry.get("category")),
        local_start.strftime("%a %d %b %H:%M"),
        "now (running)" if not entry.get("end") else local_end.strftime("%H:%M"),
        "" if local_start.date() == local_end.date() or not entry.get("end") else " (next day)",
    )
    return text


def entry_view(data, entry, tz, now):
    start, end = entry_interval(entry, now)
    minutes = round((end - start).total_seconds() / 60)
    category = by_id(data, "categories", entry.get("category")) or {}
    view = {
        "id": entry["id"],
        "category": category.get("name", entry.get("category")),
        "start": format_local(start, tz),
        "end": format_local(end, tz) if entry.get("end") else None,
        "minutes": minutes,
        "hm": hm(minutes),
        "status": entry.get("status"),
        "source": entry.get("source"),
        "note": entry.get("note"),
        "summary": describe(data, entry, tz, now),
    }
    if entry.get("calendar"):
        view["calendar"] = {k: entry["calendar"].get(k) for k in ("key", "user_modified")}
    return view


def overlapping(data, start, end, now, exclude_id=None):
    found = []
    for entry in data["entries"]:
        if entry.get("id") == exclude_id:
            continue
        try:
            s, e = entry_interval(entry, now)
        except (ValueError, KeyError, TypeError):
            continue
        if s < end and e > start:
            found.append(entry)
    return found


def _check_span(start, end):
    if end <= start:
        raise DayFlowError("The end time must be after the start time.")
    if end - start > MAX_ENTRY:
        raise DayFlowError(
            "That entry would last %s; DayFlow entries can be at most 24 hours." % hm((end - start).total_seconds() / 60),
            "Check the dates, or split it into separate entries.",
        )


def _resolve_end(end_text, start, tz, now):
    end, explicit = parse_when(end_text, tz, now, base_day=start.astimezone(tz).date())
    rolled = False
    if not explicit and end <= start:
        end_next = end + timedelta(days=1)
        if end_next - start <= MAX_ENTRY:
            end, rolled = end_next, True
    return end, rolled


def _overlap_question(data, overlaps, tz, now, flag):
    listing = [describe(data, e, tz, now) for e in overlaps]
    raise NeedsConfirmation(
        "This overlaps %s. Keep both, or change the other entry first?" % "; ".join(listing),
        [
            "Keep both: re-run with %s" % flag,
            "Shorten, move or delete the other entry first (edit/delete), then retry",
            "Cancel",
        ],
        {"overlaps": [e["id"] for e in overlaps]},
    )


def _new_entry_id(data, start, category_id, tz):
    base = "e-%s-%s" % (start.astimezone(tz).strftime("%Y%m%d-%H%M"), category_id)
    return unique_id(base, {e.get("id") for e in data["entries"]})


def add_entry(data, tz, now, category, start_text, end_text, note=None, allow_overlap=False, source="chat"):
    cat = find_category(data, category)
    if cat.get("archived"):
        raise DayFlowError("%s is archived." % cat["name"], "Unarchive it first, or pick another category.")
    start, _ = parse_when(start_text, tz, now)
    end, rolled = _resolve_end(end_text, start, tz, now)
    _check_span(start, end)
    for entry in data["entries"]:
        if entry.get("category") == cat["id"] and entry.get("start") and parse_instant(entry["start"]) == start:
            raise DayFlowError(
                "There is already a %s entry starting then (%s)." % (cat["name"], entry["id"]),
                "Edit that entry instead.",
            )
    overlaps = overlapping(data, start, end, now)
    if overlaps and not allow_overlap:
        _overlap_question(data, overlaps, tz, now, "--allow-overlap")
    entry = {
        "id": _new_entry_id(data, start, cat["id"], tz),
        "category": cat["id"],
        "start": format_local(start, tz),
        "end": format_local(end, tz),
        "status": "completed",
        "source": source,
        "note": note or None,
    }
    change = Change(data, "add entry", now, tz)
    change.add("entries", entry)
    change.note("Added " + describe(data, entry, tz, now))
    change.commit()
    notes = []
    if rolled:
        notes.append("The end time was earlier than the start, so it was read as the next day.")
    if end > now + timedelta(minutes=1):
        notes.append("This entry ends in the future.")
    return {"entry": entry_view(data, entry, tz, now), "notes": notes}


def running_entries(data):
    return [e for e in data["entries"] if not e.get("end")]


def start_entry(data, tz, now, category, at_text=None, note=None, stop_running=False, allow_overlap=False):
    cat = find_category(data, category)
    if cat.get("archived"):
        raise DayFlowError("%s is archived." % cat["name"], "Unarchive it first, or pick another category.")
    start = parse_when(at_text, tz, now)[0] if at_text else now
    if start > now + timedelta(minutes=1):
        raise DayFlowError("A timer cannot start in the future.", "Log it once it has happened.")
    change = Change(data, "start entry", now, tz)
    running = running_entries(data)
    if running and not (stop_running or allow_overlap):
        raise NeedsConfirmation(
            "%s is still running. Stop it at %s and start %s?"
            % (describe(data, running[0], tz, now), start.astimezone(tz).strftime("%H:%M"), cat["name"]),
            ["Yes: re-run with --stop-running", "Run both at once: re-run with --allow-overlap", "Cancel"],
            {"running": [e["id"] for e in running]},
        )
    if stop_running:
        for entry in running:
            if parse_instant(entry["start"]) >= start:
                raise DayFlowError("%s started after %s." % (entry["id"], format_local(start, tz)))
            _check_span(parse_instant(entry["start"]), start)
            change.update("entries", entry["id"], {"end": format_local(start, tz), "status": "completed"})
            change.note("Stopped " + describe(data, entry, tz, now))
    closed = [e for e in overlapping(data, start, start + timedelta(seconds=1), now) if e.get("end")]
    if closed and not allow_overlap:
        _overlap_question(data, closed, tz, now, "--allow-overlap")
    entry = {
        "id": _new_entry_id(data, start, cat["id"], tz),
        "category": cat["id"],
        "start": format_local(start, tz),
        "end": None,
        "status": "running",
        "source": "chat",
        "note": note or None,
    }
    change.add("entries", entry)
    change.note("Started %s at %s" % (cat["name"], start.astimezone(tz).strftime("%H:%M")))
    change.commit()
    return {"entry": entry_view(data, entry, tz, now)}


def stop_entry(data, tz, now, at_text=None, entry_id=None):
    running = running_entries(data)
    if entry_id:
        running = [e for e in running if e["id"] == entry_id]
    if not running:
        raise DayFlowError("Nothing is running.", "Use `add` to log an activity with a start and end.")
    if len(running) > 1:
        raise NeedsConfirmation(
            "More than one activity is running: %s. Which one should stop?"
            % "; ".join(describe(data, e, tz, now) for e in running),
            ["Re-run with --id <one of the ids>"],
            {"running": [e["id"] for e in running]},
        )
    entry = running[0]
    start = parse_instant(entry["start"])
    end = parse_when(at_text, tz, now, base_day=start.astimezone(tz).date())[0] if at_text else now
    if end <= start and at_text:
        end += timedelta(days=1)
    if end > now + timedelta(minutes=1):
        raise DayFlowError("The stop time is in the future.", "Stop it now, or once it has ended.")
    if end - start > MAX_ENTRY:
        raise DayFlowError(
            "%s has been running for %s, over the 24 hour limit." % (describe(data, entry, tz, now), hm((end - start).total_seconds() / 60)),
            "Ask when it really ended and pass that with --at (for example --at '2026-12-14 18:00').",
        )
    _check_span(start, end)
    change = Change(data, "stop entry", now, tz)
    change.update("entries", entry["id"], {"end": format_local(end, tz), "status": "completed"})
    change.note("Stopped " + describe(data, entry, tz, now))
    change.commit()
    return {"entry": entry_view(data, entry, tz, now)}


def edit_entry(data, tz, now, entry_id, start_text=None, end_text=None, category=None, note=None,
               allow_overlap=False, clear_note=False):
    entry = by_id(data, "entries", entry_id)
    if entry is None:
        raise DayFlowError("There is no entry %r." % entry_id, "Use `list` to find the entry id.")
    start, end = entry_interval(entry, now)
    changes = {}
    if start_text:
        start = parse_when(start_text, tz, now, base_day=start.astimezone(tz).date())[0]
        changes["start"] = format_local(start, tz)
    if end_text:
        end, _ = _resolve_end(end_text, start, tz, now)
        changes["end"] = format_local(end, tz)
        changes["status"] = "completed"
    if category:
        cat = find_category(data, category)
        changes["category"] = cat["id"]
    if note is not None:
        changes["note"] = note
    if clear_note:
        changes["note"] = None
    if not changes:
        raise DayFlowError("Nothing to change.", "Pass --start, --end, --category or --note.")
    if entry.get("end") or end_text:
        _check_span(start, end)
    if "start" in changes or "end" in changes:
        overlaps = overlapping(data, start, end, now, exclude_id=entry_id)
        if overlaps and not allow_overlap:
            _overlap_question(data, overlaps, tz, now, "--allow-overlap")
    if entry.get("source") == "calendar":
        calendar = dict(entry.get("calendar") or {})
        calendar["user_modified"] = True
        changes["calendar"] = calendar
    change = Change(data, "edit entry", now, tz)
    before = describe(data, entry, tz, now)
    change.update("entries", entry_id, changes)
    change.note("Changed %s to %s" % (before, describe(data, entry, tz, now)))
    change.commit()
    return {"entry": entry_view(data, entry, tz, now)}


def delete_entry(data, tz, now, entry_id):
    entry = by_id(data, "entries", entry_id)
    if entry is None:
        raise DayFlowError("There is no entry %r." % entry_id, "Use `list` to find the entry id.")
    change = Change(data, "delete entry", now, tz)
    change.note("Deleted " + describe(data, entry, tz, now))
    change.remove("entries", entry_id)
    key = (entry.get("calendar") or {}).get("key")
    if entry.get("source") == "calendar" and key:
        change.add("calendar.tombstones", {
            "id": key, "reason": "deleted_by_user", "at": format_local(now, tz),
        })
    change.commit()
    return {"deleted": entry_id, "summary": change.summary[0]}


def list_entries(data, tz, now, from_text=None, to_text=None, category=None, limit=200):
    today = now.astimezone(tz).date()
    start_day = parse_local_day(from_text, today) if from_text else today
    end_day = parse_local_day(to_text, today) if to_text else start_day
    if end_day < start_day:
        raise DayFlowError("--from is after --to.")
    lo = datetime(start_day.year, start_day.month, start_day.day, tzinfo=tz).astimezone(timezone.utc)
    end_next = end_day + timedelta(days=1)
    hi = datetime(end_next.year, end_next.month, end_next.day, tzinfo=tz).astimezone(timezone.utc)
    wanted = find_category(data, category)["id"] if category else None
    rows = []
    for entry in data["entries"]:
        try:
            s, e = entry_interval(entry, now)
        except (ValueError, KeyError, TypeError):
            continue
        if s < hi and e > lo and (wanted is None or entry.get("category") == wanted):
            rows.append(entry_view(data, entry, tz, now))
    rows.sort(key=lambda r: r["start"])
    return {"from": start_day.isoformat(), "to": end_day.isoformat(), "count": len(rows), "entries": rows[:limit],
            "truncated": len(rows) > limit}


def validate(data, tz, now):
    """Checks a file, typically after a hand edit. Returns a list of problems."""
    problems = []
    categories = {c.get("id") for c in data["categories"]}
    groups = {g.get("id") for g in data["groups"]}
    for kind in ("entries", "categories", "groups", "goals"):
        seen = set()
        for item in data[kind]:
            item_id = item.get("id")
            if not item_id:
                problems.append("A %s item has no id: %s" % (kind[:-1], item))
            elif item_id in seen:
                problems.append("Duplicate %s id %r." % (kind[:-1], item_id))
            seen.add(item_id)
    for c in data["categories"]:
        if c.get("group") not in groups:
            problems.append("Category %r points at missing group %r." % (c.get("id"), c.get("group")))
    system = [g for g in data["groups"] if g.get("is_system")]
    if len(system) != 1:
        problems.append("There should be exactly one system Distracted Time group; found %d." % len(system))
    for g in system:
        if g.get("weight") != -0.8:
            problems.append("Distracted Time's weight is fixed at -0.8 but the file says %r." % g.get("weight"))
    for g in data["groups"]:
        try:
            if not -1 <= float(g.get("weight", 0)) <= 1:
                problems.append("Group %r weight must be between -1 and 1." % g.get("id"))
        except (TypeError, ValueError):
            problems.append("Group %r weight is not a number." % g.get("id"))
    intervals = []
    for entry in data["entries"]:
        eid = entry.get("id")
        if entry.get("category") not in categories:
            problems.append("Entry %r points at missing category %r." % (eid, entry.get("category")))
        try:
            s = parse_instant(entry.get("start"))
            e = parse_instant(entry.get("end")) if entry.get("end") else None
        except ValueError as error:
            problems.append("Entry %r: %s (times need a UTC offset, e.g. 2026-12-14T09:00+05:30)." % (eid, error))
            continue
        if s is None:
            problems.append("Entry %r has no start." % eid)
            continue
        if e is not None and e <= s:
            problems.append("Entry %r ends before it starts." % eid)
        if e is not None and e - s > MAX_ENTRY:
            problems.append("Entry %r is longer than 24 hours." % eid)
        if (e is None) != (entry.get("status") == "running"):
            problems.append("Entry %r: status should be 'running' exactly when end is null." % eid)
        if entry.get("status") not in VALID_STATUSES:
            problems.append("Entry %r has unknown status %r." % (eid, entry.get("status")))
        intervals.append((s, e or now, eid))
    intervals.sort()
    overlaps = []
    for (s1, e1, a), (s2, e2, b) in zip(intervals, intervals[1:]):
        if s2 < e1:
            overlaps.append([a, b])
    for goal in data["goals"]:
        pool = categories if goal.get("target_type") == "category" else groups
        if goal.get("target") not in pool:
            problems.append("Goal %r points at missing %s %r." % (goal.get("id"), goal.get("target_type"), goal.get("target")))
        if goal.get("direction") not in ("at_least", "at_most") or goal.get("period") not in ("daily", "weekly", "monthly"):
            problems.append("Goal %r has an invalid period or direction." % goal.get("id"))
    return {"ok": not problems, "problems": problems, "overlappingPairs": overlaps}
