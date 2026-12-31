"""Categories, groups, goals and settings."""

import re

from .errors import DayFlowError
from .store import (
    DISTRACTED_GROUP_ID, WEEKDAYS, Change, by_id, find_category, find_group, slugify, unique_id,
)
from .tz import format_local, parse_utc_offset, resolve_user_timezone

COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
GOAL_LIMITS = {"daily": 1440, "weekly": 7 * 1440, "monthly": 31 * 1440}
LOCKED_WEIGHT_MESSAGE = "The weight for Distracted Time is fixed, so that change was not saved."


def _name(text):
    name = str(text or "").strip()
    if not 1 <= len(name) <= 50:
        raise DayFlowError("Names must be 1 to 50 characters.")
    return name


def _unique_name(items, name, exclude=None):
    for item in items:
        if item.get("id") != exclude and str(item.get("name", "")).strip().lower() == name.lower():
            raise DayFlowError("%r already exists." % name, "Pick another name.")


def _color(text):
    if text is None:
        return None
    if not COLOR.match(text):
        raise DayFlowError("Colours look like #2563eb.")
    return text.lower()


def _weight(value):
    try:
        weight = float(value)
    except (TypeError, ValueError):
        raise DayFlowError("A weight is a number from -1 to 1.", "For example 0.8, 0 or -0.5.")
    if not -1 <= weight <= 1:
        raise DayFlowError("A weight is a number from -1 to 1.", "For example 0.8, 0 or -0.5.")
    return round(weight, 2)


# --- Categories -------------------------------------------------------------


def category_add(data, tz, now, name, group, color=None):
    name = _name(name)
    _unique_name(data["categories"], name)
    grp = find_group(data, group)
    item = {
        "id": unique_id(slugify(name), {c["id"] for c in data["categories"]}),
        "name": name, "group": grp["id"], "color": _color(color), "archived": False,
    }
    change = Change(data, "add category", now, tz)
    change.add("categories", item)
    change.note("Added category %s under %s" % (name, grp["name"]))
    change.commit()
    return {"category": item}


def category_update(data, tz, now, ident, name=None, group=None, color=None, archived=None):
    cat = find_category(data, ident)
    changes = {}
    if name is not None:
        changes["name"] = _name(name)
        _unique_name(data["categories"], changes["name"], exclude=cat["id"])
    if group is not None:
        changes["group"] = find_group(data, group)["id"]
    if color is not None:
        changes["color"] = _color(color)
    if archived is not None:
        if archived and cat["id"] == data["settings"]["calendar"].get("category"):
            raise DayFlowError(
                "%s receives calendar meetings." % cat["name"],
                "Point calendar.category at another category first.",
            )
        changes["archived"] = bool(archived)
    if not changes:
        raise DayFlowError("Nothing to change.")
    change = Change(data, "edit category", now, tz)
    change.update("categories", cat["id"], changes)
    change.note("Updated category %s" % cat["name"])
    change.commit()
    return {"category": cat}


def category_delete(data, tz, now, ident):
    cat = find_category(data, ident)
    used = sum(1 for e in data["entries"] if e.get("category") == cat["id"])
    if used:
        raise DayFlowError(
            "%s has %d entries, so deleting it would lose history." % (cat["name"], used),
            "Archive it instead: it disappears from choices but your history stays.",
        )
    if any(g.get("target_type") == "category" and g.get("target") == cat["id"] for g in data["goals"]):
        raise DayFlowError("A goal uses %s." % cat["name"], "Delete that goal first.")
    change = Change(data, "delete category", now, tz)
    change.remove("categories", cat["id"])
    change.note("Deleted category %s" % cat["name"])
    change.commit()
    return {"deleted": cat["id"]}


# --- Groups -----------------------------------------------------------------


def group_add(data, tz, now, name, weight=0.0, color=None, distraction=False):
    name = _name(name)
    _unique_name(data["groups"], name)
    item = {
        "id": unique_id(slugify(name), {g["id"] for g in data["groups"]}),
        "name": name, "color": _color(color) or "#64748b", "weight": _weight(weight),
        "is_distraction": bool(distraction), "is_system": False, "archived": False,
    }
    change = Change(data, "add group", now, tz)
    change.add("groups", item)
    change.note("Added group %s" % name)
    change.commit()
    return {"group": item}


def group_update(data, tz, now, ident, name=None, weight=None, color=None, distraction=None, archived=None):
    grp = find_group(data, ident)
    if grp.get("is_system"):
        if weight is not None and _weight(weight) != grp.get("weight"):
            raise DayFlowError(LOCKED_WEIGHT_MESSAGE, "Distracted Time always weighs -0.8, as in the DayFlow app.")
        if name is not None or distraction is not None or archived is not None:
            raise DayFlowError("Distracted Time is a system group and cannot be renamed, archived or changed.")
    changes = {}
    if name is not None:
        changes["name"] = _name(name)
        _unique_name(data["groups"], changes["name"], exclude=grp["id"])
    if weight is not None:
        changes["weight"] = _weight(weight)
    if color is not None:
        changes["color"] = _color(color)
    if distraction is not None:
        changes["is_distraction"] = bool(distraction)
    if archived is not None:
        changes["archived"] = bool(archived)
    if not changes:
        raise DayFlowError("Nothing to change.")
    change = Change(data, "edit group", now, tz)
    change.update("groups", grp["id"], changes)
    change.note("Updated group %s" % grp["name"])
    change.commit()
    return {"group": grp}


def group_delete(data, tz, now, ident):
    grp = find_group(data, ident)
    if grp.get("is_system") or grp["id"] == DISTRACTED_GROUP_ID:
        raise DayFlowError("Distracted Time is a system group and cannot be deleted.")
    if any(c.get("group") == grp["id"] for c in data["categories"]):
        raise DayFlowError("%s still has categories." % grp["name"], "Move or delete them first, or archive the group.")
    change = Change(data, "delete group", now, tz)
    change.remove("groups", grp["id"])
    change.note("Deleted group %s" % grp["name"])
    change.commit()
    return {"deleted": grp["id"]}


# --- Goals ------------------------------------------------------------------


def _target(data, text):
    try:
        cat = find_category(data, text)
        return "category", cat["id"], cat["name"]
    except DayFlowError:
        pass
    try:
        grp = find_group(data, text)
        return "group", grp["id"], grp["name"]
    except DayFlowError:
        raise DayFlowError(
            "No category or group called %r." % text,
            "Goals target a category (e.g. Social Media) or a group (e.g. Work).",
        )


def _minutes(value, period):
    try:
        minutes = int(value)
    except (TypeError, ValueError):
        raise DayFlowError("Goal minutes must be a whole number.")
    limit = GOAL_LIMITS[period]
    if not 1 <= minutes <= limit:
        raise DayFlowError("A %s goal must be between 1 and %d minutes." % (period, limit))
    return minutes


def goal_add(data, tz, now, target, period, direction, minutes):
    if period not in GOAL_LIMITS:
        raise DayFlowError("Period must be daily, weekly or monthly.")
    if direction not in ("at_least", "at_most"):
        raise DayFlowError("Direction must be at_least or at_most.")
    target_type, target_id, target_name = _target(data, target)
    for goal in data["goals"]:
        if (goal.get("target_type"), goal.get("target"), goal.get("period"), goal.get("direction")) == (
            target_type, target_id, period, direction
        ):
            raise DayFlowError("You already have that goal (%s)." % goal["id"], "Edit it instead.")
    item = {
        "id": unique_id("g-%s-%s-%s" % (target_id, period, direction.replace("_", "-")), {g["id"] for g in data["goals"]}),
        "target_type": target_type, "target": target_id, "period": period, "direction": direction,
        "minutes": _minutes(minutes, period), "active": True, "created_at": format_local(now, tz),
    }
    change = Change(data, "add goal", now, tz)
    change.add("goals", item)
    change.note("Added goal: %s %s %s %d minutes" % (target_name, period, direction.replace("_", " "), item["minutes"]))
    change.commit()
    return {"goal": item}


def goal_update(data, tz, now, goal_id, minutes=None, active=None):
    goal = by_id(data, "goals", goal_id)
    if goal is None:
        raise DayFlowError("There is no goal %r." % goal_id, "Use `goal list` to see ids.")
    changes = {}
    if minutes is not None:
        changes["minutes"] = _minutes(minutes, goal["period"])
    if active is not None:
        changes["active"] = bool(active)
    if not changes:
        raise DayFlowError("Nothing to change.")
    change = Change(data, "edit goal", now, tz)
    change.update("goals", goal_id, changes)
    change.note("Updated goal %s" % goal_id)
    change.commit()
    return {"goal": goal}


def goal_delete(data, tz, now, goal_id):
    if by_id(data, "goals", goal_id) is None:
        raise DayFlowError("There is no goal %r." % goal_id, "Use `goal list` to see ids.")
    change = Change(data, "delete goal", now, tz)
    change.remove("goals", goal_id)
    change.note("Removed goal %s. Your recorded time is untouched." % goal_id)
    change.commit()
    return {"deleted": goal_id}


# --- Settings ---------------------------------------------------------------


def _bool(value):
    text = str(value).strip().lower()
    if text in ("true", "yes", "on", "1"):
        return True
    if text in ("false", "no", "off", "0"):
        return False
    raise DayFlowError("%r is not true or false." % value)


def _clock(value):
    match = re.match(r"^(\d{1,2}):(\d{2})$", str(value).strip())
    if not match or int(match.group(1)) > 23 or int(match.group(2)) > 59:
        raise DayFlowError("Times look like 21:00.")
    return "%02d:%s" % (int(match.group(1)), match.group(2))


def _weekday(value):
    name = str(value).strip().lower()
    if name not in WEEKDAYS:
        raise DayFlowError("Use a day name such as monday or sunday.")
    return name


def _timezone(value):
    resolve_user_timezone(value)
    return value


def _offset(value):
    if str(value).strip().lower() in ("", "none", "null"):
        return None
    parse_utc_offset(value)
    return str(value).strip()


def _calendar_category(data):
    def check(value):
        return find_category(data, value)["id"]
    return check


def _emails(value):
    return [e.strip().lower() for e in str(value).split(",") if e.strip()]


def _tentative(value):
    if value not in ("ask", "include", "skip"):
        raise DayFlowError("calendar.tentative is ask, include or skip.")
    return value


def _lookback(value):
    try:
        days = int(value)
    except ValueError:
        raise DayFlowError("calendar.lookback_days is a whole number of days.")
    if not 1 <= days <= 366:
        raise DayFlowError("calendar.lookback_days must be 1 to 366.")
    return days


def settings_set(data, tz, now, key, value):
    parsers = {
        "timezone": _timezone,
        "utc_offset_fallback": _offset,
        "week_starts_on": _weekday,
        "productivity_enabled": _bool,
        "reminders.daily_enabled": _bool,
        "reminders.daily_time": _clock,
        "reminders.weekly_enabled": _bool,
        "reminders.weekly_day": _weekday,
        "reminders.weekly_time": _clock,
        "calendar.enabled": _bool,
        "calendar.category": _calendar_category(data),
        "calendar.store_titles": _bool,
        "calendar.my_emails": _emails,
        "calendar.tentative": _tentative,
        "calendar.lookback_days": _lookback,
    }
    if key not in parsers:
        raise DayFlowError("Unknown setting %r." % key, "Known settings: %s." % ", ".join(sorted(parsers)))
    parsed = parsers[key](value)

    def mutate(settings):
        if "." in key:
            section, sub = key.split(".", 1)
            settings.setdefault(section, {})[sub] = parsed
        else:
            settings[key] = parsed

    change = Change(data, "change setting", now, tz)
    change.settings(mutate)
    change.note("Set %s to %s" % (key, parsed))
    change.commit()
    return {"setting": key, "value": parsed}
