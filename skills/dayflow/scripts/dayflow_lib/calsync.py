"""Calendar meetings -> DayFlow entries.

Rules (references/calendar-sync.md):
  * One entry per meeting instance, in the calendar category (default
    Meetings), source "calendar", keyed by UID plus the recurrence instance.
  * User changes always win. An entry the user edited is never overwritten; an
    entry the user deleted leaves a tombstone and is never recreated.
  * Declined, cancelled, all-day and free (transparent) events are skipped.
    Tentative and unanswered ones are a question unless settings say otherwise.
  * A meeting that overlaps an entry the user logged is a question; the user's
    entry is kept either way.
  * Only meetings that have already ended are logged.
  * Re-running a sync with the same calendar changes nothing.
"""

import json
import re
from datetime import timedelta

from .entries import entry_interval
from .errors import DayFlowError
from .ics import IcsError, read_events
from .store import Change, by_id, find_category, unique_id
from .tz import format_local, parse_instant

MAX_TITLE = 200
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def clean_title(text):
    text = _CONTROL.sub(" ", str(text or "")).replace("\n", " ").strip()
    return text[:MAX_TITLE] or "Meeting"


def _day_start(value):
    """All-day events arrive as plain dates; read them as local midnight."""
    text = str(value).strip()
    return text + "T00:00" if re.match(r"^\d{4}-\d{2}-\d{2}$", text) else text


def instances_from_json(path_or_list, tz, window_start, window_end):
    """Events fetched through an assistant's calendar connector, normalised.

    Each item: uid, start, end (ISO with offset or Z), title, and optionally
    recurrence_id, status (confirmed|tentative|cancelled), all_day (bool),
    transparency (opaque|transparent), my_response
    (accepted|declined|tentative|needs_action).
    """
    if isinstance(path_or_list, str):
        try:
            with open(path_or_list, "r", encoding="utf-8-sig") as handle:
                items = json.load(handle)
        except (OSError, ValueError) as error:
            raise DayFlowError("Could not read the events file: %s." % error,
                               "It must be a JSON list of events; see references/calendar-sync.md.")
    else:
        items = path_or_list
    if isinstance(items, dict):
        items = items.get("events", [])
    if not isinstance(items, list):
        raise DayFlowError("The events file must hold a JSON list of events.")
    out, problems = [], []
    for item in items:
        try:
            uid = str(item["uid"]).strip()
            start = parse_instant(_day_start(item["start"]), tz)
            end = parse_instant(_day_start(item["end"]), tz)
        except (KeyError, TypeError, ValueError) as error:
            problems.append({"title": str(item.get("title", ""))[:80] if isinstance(item, dict) else "",
                             "reason": "missing or unreadable uid/start/end (%s)" % error})
            continue
        recurrence = item.get("recurrence_id")
        response = str(item.get("my_response") or "").upper().replace("_", "-") or None
        if not (start < window_end and end > window_start):
            continue
        out.append({
            "key": "%s/%s" % (uid, recurrence) if recurrence else uid,
            "uid": uid,
            "recurrence_id": recurrence,
            "start": start,
            "end": end,
            "title": str(item.get("title") or ""),
            "status": str(item.get("status") or "confirmed").upper(),
            "transp": "TRANSPARENT" if str(item.get("transparency", "")).lower() in ("transparent", "free") else "OPAQUE",
            "busy": "",
            "all_day": bool(item.get("all_day")),
            "my_partstat": response,
        })
    return out, problems


def _classify(inst, settings):
    if inst["all_day"]:
        return "skip", "all-day event"
    if inst["status"] == "CANCELLED":
        return "skip", "cancelled"
    if inst["my_partstat"] == "DECLINED":
        return "skip", "you declined it"
    if inst["transp"] == "TRANSPARENT" or inst["busy"] == "FREE":
        return "skip", "marked as free time"
    if inst["end"] <= inst["start"]:
        return "skip", "no duration"
    tentative = (
        inst["status"] == "TENTATIVE"
        or inst["my_partstat"] in ("TENTATIVE", "NEEDS-ACTION")
        or inst["busy"] == "TENTATIVE"
    )
    if tentative:
        mode = settings.get("tentative", "ask")
        if mode == "skip":
            return "skip", "tentative (settings say skip)"
        if mode == "ask":
            return "ask", "tentative or not answered"
    return "take", None


def sync(data, tz, now, ics_text=None, events=None, window_from=None, window_to=None,
         accept=(), reject=(), dry_run=False):
    settings = data["settings"].get("calendar", {})
    category = by_id(data, "categories", settings.get("category"))
    if category is None or category.get("archived"):
        raise DayFlowError(
            "The calendar category %r does not exist or is archived." % settings.get("category"),
            "Choose one: settings set calendar.category Meetings",
        )

    # Always the full look-back window, not "since the last sync": a meeting the
    # user has not answered about yet must still be there when they answer.
    lookback = timedelta(days=int(settings.get("lookback_days", 14) or 14))
    start = window_from or now - lookback
    end = min(window_to or now, now)

    if ics_text is not None:
        try:
            instances, problems, owner = read_events(ics_text, tz, start, end, settings.get("my_emails") or [])
        except IcsError as error:
            raise DayFlowError("Could not read the calendar file: %s." % error,
                               "Export it again as .ics (see README: calendar sync).")
    else:
        instances, problems = instances_from_json(events, tz, start, end)
        owner = None

    accept, reject = set(accept), set(reject)
    tombstones = {t.get("id") for t in data["calendar"]["tombstones"]}
    by_key = {}
    for entry in data["entries"]:
        key = (entry.get("calendar") or {}).get("key")
        if entry.get("source") == "calendar" and key:
            by_key[key] = entry

    result = {"window": {"from": format_local(start, tz), "to": format_local(end, tz)},
              "added": [], "updated": [], "removed": [], "unchanged": 0, "skipped": [],
              "questions": [], "problems": problems, "identity": sorted(settings.get("my_emails") or []) or ([owner] if owner else [])}
    change = Change(data, "calendar sync", now, tz)
    title_mode = settings.get("store_titles", True)

    def label(inst):
        local = inst["start"].astimezone(tz)
        return "%s, %s %s-%s" % (clean_title(inst["title"]) if title_mode else "Meeting",
                                 local.strftime("%a %d %b"), local.strftime("%H:%M"),
                                 inst["end"].astimezone(tz).strftime("%H:%M"))

    seen = set()
    for inst in instances:
        key = inst["key"]
        seen.add(key)
        existing = by_key.get(key)
        verdict, reason = _classify(inst, settings)

        if key in reject:
            if key not in tombstones:
                change.add("calendar.tombstones", {"id": key, "reason": "rejected_by_user", "at": format_local(now, tz)})
                tombstones.add(key)
            result["skipped"].append({"key": key, "meeting": label(inst), "reason": "you chose not to log it"})
            continue
        if key in tombstones:
            result["skipped"].append({"key": key, "meeting": label(inst), "reason": "you deleted it before"})
            continue
        if existing is not None and (existing.get("calendar") or {}).get("user_modified"):
            result["skipped"].append({"key": key, "meeting": label(inst), "reason": "you edited this entry; your version is kept"})
            continue
        if verdict == "skip":
            if existing is not None:
                change.remove("entries", existing["id"])
                result["removed"].append({"key": key, "meeting": label(inst), "reason": reason})
            else:
                result["skipped"].append({"key": key, "meeting": label(inst), "reason": reason})
            continue
        if inst["end"] > now:
            result["skipped"].append({"key": key, "meeting": label(inst), "reason": "not finished yet"})
            continue
        if verdict == "ask" and key not in accept and existing is None:
            result["questions"].append({"key": key, "meeting": label(inst), "question": "This meeting is %s. Log it?" % reason,
                                        "options": ["--accept %s" % key, "--reject %s" % key]})
            continue

        title = clean_title(inst["title"]) if title_mode else "Meeting"
        fields = {"start": format_local(inst["start"], tz), "end": format_local(inst["end"], tz)}
        if existing is not None:
            same = parse_instant(existing["start"]) == inst["start"] and parse_instant(existing["end"]) == inst["end"] \
                and existing.get("note") == title
            if same:
                result["unchanged"] += 1
                continue
            calendar = dict(existing.get("calendar") or {})
            change.update("entries", existing["id"], dict(fields, note=title, calendar=calendar))
            result["updated"].append({"key": key, "meeting": label(inst)})
            continue

        clashes = []
        for entry in data["entries"]:
            if entry.get("source") == "calendar" and not (entry.get("calendar") or {}).get("user_modified"):
                continue
            try:
                s, e = entry_interval(entry, now)
            except (ValueError, KeyError, TypeError):
                continue
            if s < inst["end"] and e > inst["start"]:
                clashes.append(entry["id"])
        if clashes and key not in accept:
            result["questions"].append({
                "key": key, "meeting": label(inst),
                "question": "This meeting overlaps something you logged (%s). Your entry stays. Log the meeting as well?"
                % ", ".join(clashes),
                "options": ["--accept %s" % key, "--reject %s" % key],
                "overlaps": clashes,
            })
            continue

        local = inst["start"].astimezone(tz)
        entry = dict(
            id=unique_id("e-%s-%s" % (local.strftime("%Y%m%d-%H%M"), category["id"]), {e.get("id") for e in data["entries"]}),
            category=category["id"], status="completed", source="calendar", note=title,
            calendar={"key": key, "uid": inst["uid"], "recurrence_id": inst["recurrence_id"], "user_modified": False},
            **fields,
        )
        change.add("entries", entry)
        by_key[key] = entry
        result["added"].append({"key": key, "meeting": label(inst), "id": entry["id"]})

    for key in sorted((accept | reject) - seen):
        result["problems"].append({
            "key": key,
            "reason": "no meeting with this key in the sync window; widen it with --from",
        })

    change.note("Calendar sync: %d added, %d updated, %d removed" % (
        len(result["added"]), len(result["updated"]), len(result["removed"])))
    if dry_run:
        result["dryRun"] = True
        return result, False
    record = change.commit()
    data["calendar"]["last_sync"] = format_local(now, tz)
    if owner and not settings.get("my_emails"):
        result["notes"] = ["Treated %s as you (from the calendar file) when checking declines." % owner]
    return result, record is not None
