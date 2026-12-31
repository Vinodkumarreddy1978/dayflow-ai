"""Recurring reminders as an .ics file the user imports into their calendar.

Times are floating (no time zone), which RFC 5545 defines as "this wall-clock
time wherever you are": a 21:00 reminder stays at 21:00 when the user travels.
The UIDs are fixed, so importing a newer file updates the reminders in
calendars that honour UIDs instead of adding duplicates.
"""

from datetime import datetime, timedelta, timezone

from .errors import DayFlowError
from .store import WEEKDAYS

PRODID = "-//DayFlow//DayFlow skill//EN"
DAILY_UID = "dayflow-daily-log@dayflow.skill"
WEEKLY_UID = "dayflow-weekly-review@dayflow.skill"
DAY_CODES = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]


def escape_text(text):
    return (str(text).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r\n", "\\n").replace("\n", "\\n"))


def fold(line):
    """RFC 5545 3.1: lines of at most 75 octets, continuation lines start with a space."""
    out, current, limit = [], b"", 75
    for char in line:
        encoded = char.encode("utf-8")
        if len(current) + len(encoded) > limit:
            out.append(current)
            current, limit = b"", 74
        current += encoded
    out.append(current)
    return "\r\n ".join(part.decode("utf-8") for part in out)


def _clock(text):
    hour, minute = (int(x) for x in str(text).split(":"))
    return hour, minute


def build_reminders(reminders, now, tz):
    if not reminders.get("daily_enabled") and not reminders.get("weekly_enabled"):
        raise DayFlowError("Both reminders are switched off.",
                           "Turn one on: settings set reminders.daily_enabled true")
    local_now = now.astimezone(tz)
    stamp = now.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:" + PRODID, "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
             "X-WR-CALNAME:DayFlow reminders"]

    def event(uid, start, rrule, summary, description):
        end = start + timedelta(minutes=15)
        return [
            "BEGIN:VEVENT", "UID:" + uid, "DTSTAMP:" + stamp,
            "DTSTART:" + start.strftime("%Y%m%dT%H%M%S"), "DTEND:" + end.strftime("%Y%m%dT%H%M%S"),
            "RRULE:" + rrule, "SUMMARY:" + escape_text(summary), "DESCRIPTION:" + escape_text(description),
            "TRANSP:TRANSPARENT", "SEQUENCE:%d" % int(now.timestamp() // 60),
            "BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:" + escape_text(summary), "TRIGGER:PT0M", "END:VALARM",
            "END:VEVENT",
        ]

    made = []
    if reminders.get("daily_enabled"):
        hour, minute = _clock(reminders.get("daily_time", "21:00"))
        start = datetime(local_now.year, local_now.month, local_now.day, hour, minute)
        if start <= local_now.replace(tzinfo=None):
            start += timedelta(days=1)
        lines += event(DAILY_UID, start, "FREQ=DAILY", "DayFlow: log your day",
                       "Open your AI assistant with your DayFlow file and say: log my day. "
                       "Anything you missed can be added with times, for example: lunch 1-2pm.")
        made.append({"reminder": "daily log", "time": "%02d:%02d" % (hour, minute), "first": start.strftime("%Y-%m-%d")})
    if reminders.get("weekly_enabled"):
        hour, minute = _clock(reminders.get("weekly_time", "18:00"))
        day = str(reminders.get("weekly_day", "sunday")).lower()
        if day not in WEEKDAYS:
            raise DayFlowError("reminders.weekly_day must be a day name.")
        target = WEEKDAYS.index(day)
        start = datetime(local_now.year, local_now.month, local_now.day, hour, minute)
        start += timedelta(days=(target - start.weekday()) % 7)
        if start <= local_now.replace(tzinfo=None):
            start += timedelta(days=7)
        lines += event(WEEKLY_UID, start, "FREQ=WEEKLY;BYDAY=" + DAY_CODES[target], "DayFlow: weekly review",
                       "Open your AI assistant with your DayFlow file and say: show my weekly report.")
        made.append({"reminder": "weekly review", "day": day, "time": "%02d:%02d" % (hour, minute),
                     "first": start.strftime("%Y-%m-%d")})
    lines.append("END:VCALENDAR")
    return "\r\n".join(fold(line) for line in lines) + "\r\n", made
