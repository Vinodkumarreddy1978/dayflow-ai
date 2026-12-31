"""Time zones without third-party packages.

`zoneinfo` needs a time zone database. Linux and macOS ship one; Windows does
not, and the `tzdata` package that fills the gap is not in the standard
library. So resolution falls back, in order, to:

  1. zoneinfo (IANA name, or a Windows name mapped to IANA),
  2. the VTIMEZONE definition inside the .ics file being read,
  3. the Windows registry, which holds the current rules for every Windows zone,
  4. a fixed offset, only where the caller supplies one, with a warning.

Set DAYFLOW_DISABLE_ZONEINFO=1 to force the fallbacks (used by the tests).
"""

import os
import re
import struct
import sys
from datetime import date, datetime, timedelta, timezone, tzinfo

from .errors import DayFlowError
from .winzones import IANA_TO_WINDOWS, WINDOWS_TO_IANA

UTC_NAMES = {"UTC", "Etc/UTC", "GMT", "Etc/GMT", "Z", "Universal", "Zulu", "Etc/Zulu"}
WEEKDAY_CODES = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]


def _zoneinfo(name):
    if os.environ.get("DAYFLOW_DISABLE_ZONEINFO") == "1" or not name:
        return None
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo(name)
    except Exception:
        return None


def zoneinfo_available():
    return _zoneinfo("America/New_York") is not None


class RuleZone(tzinfo):
    """A zone with one standard offset and, optionally, one yearly DST rule.

    Rules are (month, nth, weekday, hour, minute): nth 1..4 counts from the
    start of the month, -1 is the last such weekday; weekday 0 is Monday. The
    DST start time is local standard time, the DST end time local daylight
    time, which is how both Windows and VTIMEZONE express them.
    """

    def __init__(self, name, std_minutes, dst_minutes=None, dst_start=None, dst_end=None):
        self.name = name
        self.std = std_minutes
        self.dst_offset = dst_minutes if (dst_start and dst_end) else None
        self.dst_start = dst_start
        self.dst_end = dst_end

    @staticmethod
    def _transition(year, rule):
        month, nth, weekday, hour, minute = rule
        if nth > 0:
            first = date(year, month, 1)
            day = first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (nth - 1))
            while day.month != month:
                day -= timedelta(days=7)
        else:
            following = date(year + (month == 12), month % 12 + 1, 1)
            last = following - timedelta(days=1)
            day = last - timedelta(days=(last.weekday() - weekday) % 7 + 7 * (-nth - 1))
        return datetime(day.year, day.month, day.day) + timedelta(hours=hour, minutes=minute)

    def _in_dst_local(self, naive):
        if self.dst_offset is None:
            return False
        start = self._transition(naive.year, self.dst_start)
        end = self._transition(naive.year, self.dst_end)
        if start < end:
            return start <= naive < end
        return not (end <= naive < start)

    def utcoffset(self, dt):
        if dt is None:
            return timedelta(minutes=self.std)
        naive = dt.replace(tzinfo=None)
        return timedelta(minutes=self.dst_offset if self._in_dst_local(naive) else self.std)

    def dst(self, dt):
        return self.utcoffset(dt) - timedelta(minutes=self.std)

    def tzname(self, dt):
        return self.name

    def fromutc(self, dt):
        naive = dt.replace(tzinfo=None)
        offset = self.std
        if self.dst_offset is not None:
            year = (naive + timedelta(minutes=self.std)).year
            start = self._transition(year, self.dst_start) - timedelta(minutes=self.std)
            end = self._transition(year, self.dst_end) - timedelta(minutes=self.dst_offset)
            if start < end:
                in_dst = start <= naive < end
            else:
                in_dst = not (end <= naive < start)
            if in_dst:
                offset = self.dst_offset
        return (naive + timedelta(minutes=offset)).replace(tzinfo=self)

    def __repr__(self):
        return "RuleZone(%r)" % self.name


def registry_zone(windows_name):
    """Current rules for a Windows zone from the registry, or None."""
    if sys.platform != "win32" or not windows_name:
        return None
    try:
        import winreg

        path = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Time Zones" + "\\" + windows_name
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
            tzi, _ = winreg.QueryValueEx(key, "TZI")
    except OSError:
        return None
    bias, std_bias, dst_bias = struct.unpack("<3l", tzi[:12])
    std_date = struct.unpack("<8H", tzi[12:28])
    dst_date = struct.unpack("<8H", tzi[28:44])
    std = -(bias + std_bias)
    if std_date[1] == 0 or dst_date[1] == 0:
        return RuleZone(windows_name, std)

    def rule(st):
        _year, month, dow, day, hour, minute = st[:6]
        return (month, -1 if day >= 5 else day, (dow + 6) % 7, hour, minute)

    return RuleZone(windows_name, std, -(bias + dst_bias), rule(dst_date), rule(std_date))


def parse_utc_offset(text):
    """'+05:30', '+0530', '-08', '+053000' -> minutes east of UTC."""
    match = re.match(r"^\s*(?:UTC|GMT)?([+-])(\d{1,2}):?(\d{2})?(?::?\d{2})?\s*$", text or "", re.I)
    if not match:
        raise DayFlowError(
            "%r is not a UTC offset." % text, "Use a form like +05:30 or -08:00."
        )
    sign, hours, minutes = match.groups()
    total = int(hours) * 60 + int(minutes or 0)
    return -total if sign == "-" else total


def fixed_zone(minutes, name=None):
    sign = "+" if minutes >= 0 else "-"
    label = name or "UTC%s%02d:%02d" % (sign, abs(minutes) // 60, abs(minutes) % 60)
    return timezone(timedelta(minutes=minutes), label)


def resolve_user_timezone(name, fallback_offset_minutes=None, warnings=None):
    """The data file's timezone as a tzinfo. Raises DayFlowError if impossible."""
    if not name or name in UTC_NAMES:
        return timezone.utc
    zone = _zoneinfo(name)
    if zone is not None:
        return zone
    zone = registry_zone(IANA_TO_WINDOWS.get(name)) or registry_zone(name)
    if zone is not None:
        return zone
    if fallback_offset_minutes is not None:
        if warnings is not None:
            warnings.append(
                "This Python has no time zone data for %s, so the offset of your most recent "
                "entry (%s) is used. Times next to a daylight-saving change may be an hour "
                "out." % (name, fixed_zone(fallback_offset_minutes).tzname(None))
            )
        return fixed_zone(fallback_offset_minutes)
    raise DayFlowError(
        "This Python has no time zone data for %r." % name,
        "Give the zone's usual UTC offset: `init --utc-offset +05:30` for a new file, or "
        "`settings set utc_offset_fallback +05:30` for an existing one (installing Python's "
        "tzdata package also fixes it).",
    )


def _clean_tzid(tzid):
    tzid = (tzid or "").strip().strip('"')
    if tzid.startswith("/"):
        match = re.search(r"([A-Za-z_]+/[A-Za-z_\-+0-9]+(?:/[A-Za-z_\-]+)?)$", tzid)
        if match:
            return match.group(1)
    return tzid


def resolve_ics_tzid(tzid, vtimezones=None):
    """A TZID from an .ics file as a tzinfo, or None if nothing can resolve it."""
    clean = _clean_tzid(tzid)
    if clean in UTC_NAMES:
        return timezone.utc
    zone = _zoneinfo(clean) or _zoneinfo(WINDOWS_TO_IANA.get(clean))
    if zone is not None:
        return zone
    if vtimezones and tzid in vtimezones:
        zone = vtimezone_to_zone(tzid, vtimezones[tzid])
        if zone is not None:
            return zone
    zone = registry_zone(clean) or registry_zone(IANA_TO_WINDOWS.get(clean))
    if zone is not None:
        return zone
    match = re.match(r"^\(?(?:UTC|GMT)\s*([+-]\d{1,2}:?\d{2})\)?", clean, re.I)
    if match:
        return fixed_zone(parse_utc_offset(match.group(1)), clean)
    return None


def _rule_from_rrule(rrule, start_local):
    parts = dict(p.split("=", 1) for p in rrule.split(";") if "=" in p)
    if parts.get("FREQ", "").upper() != "YEARLY" or "BYMONTH" not in parts:
        return None
    month = int(parts["BYMONTH"].split(",")[0])
    byday = parts.get("BYDAY", "")
    match = re.match(r"^([+-]?\d)?([A-Z]{2})$", byday.split(",")[0].upper()) if byday else None
    if not match:
        return None
    weekday = WEEKDAY_CODES.index(match.group(2))
    if match.group(1):
        nth = int(match.group(1))
    elif "BYMONTHDAY" in parts:
        days = [int(d) for d in parts["BYMONTHDAY"].split(",")]
        nth = -1 if min(days) < 0 else (min(days) - 1) // 7 + 1
    else:
        return None
    return (month, nth, weekday, start_local.hour, start_local.minute)


def vtimezone_to_zone(name, component):
    """RuleZone from a parsed VTIMEZONE component (see ics.py)."""
    latest = {}
    for child in component.get("children", []):
        kind = child["name"]
        if kind not in ("STANDARD", "DAYLIGHT"):
            continue
        props = {p[0]: p for p in child["props"]}
        try:
            start = datetime.strptime(props["DTSTART"][2][:15], "%Y%m%dT%H%M%S")
            offset = parse_utc_offset(props["TZOFFSETTO"][2])
        except (KeyError, ValueError, DayFlowError):
            continue
        rrule = props.get("RRULE", (None, None, ""))[2]
        if kind not in latest or start > latest[kind][0]:
            latest[kind] = (start, offset, rrule)
    if "STANDARD" not in latest:
        return None
    std_start, std, std_rrule = latest["STANDARD"]
    if "DAYLIGHT" in latest:
        dst_start, dst, dst_rrule = latest["DAYLIGHT"]
        begin = _rule_from_rrule(dst_rrule, dst_start) if dst_rrule else None
        end = _rule_from_rrule(std_rrule, std_start) if std_rrule else None
        if begin and end:
            return RuleZone(name, std, dst, begin, end)
    return RuleZone(name, std)


# ---------------------------------------------------------------------------
# Timestamps as stored in the data file: "2026-12-14T09:00+05:30"
# ---------------------------------------------------------------------------

_TS = re.compile(
    r"^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}(?::\d{2})?)(\.\d+)?\s*(Z|z|[+-]\d{2}(?::?\d{2})?)?$"
)


def parse_instant(value, default_tz=None):
    """ISO 8601 text -> aware UTC datetime. Naive text needs default_tz."""
    if value is None or value == "":
        return None
    match = _TS.match(str(value).strip())
    if not match:
        raise ValueError("unrecognised timestamp %r" % (value,))
    day, clock, frac, offset = match.groups()
    if len(clock) == 5:
        clock += ":00"
    micro = (frac[1:7] if frac else "").ljust(6, "0")
    if offset is None:
        if default_tz is None:
            raise ValueError("timestamp %r has no UTC offset" % (value,))
        naive = datetime.fromisoformat("%sT%s.%s" % (day, clock, micro))
        return naive.replace(tzinfo=default_tz).astimezone(timezone.utc)
    if offset in ("Z", "z"):
        offset = "+00:00"
    elif len(offset) == 3:
        offset += ":00"
    elif ":" not in offset:
        offset = offset[:3] + ":" + offset[3:]
    return datetime.fromisoformat("%sT%s.%s%s" % (day, clock, micro, offset)).astimezone(timezone.utc)


def format_local(instant, tz):
    """Aware datetime -> '2026-12-14T09:00+05:30' in tz (seconds only if non-zero)."""
    local = instant.astimezone(tz)
    offset = local.utcoffset() or timedelta(0)
    total = int(offset.total_seconds() // 60)
    sign = "+" if total >= 0 else "-"
    clock = local.strftime("%H:%M:%S" if local.second else "%H:%M")
    return "%sT%s%s%02d:%02d" % (local.strftime("%Y-%m-%d"), clock, sign, abs(total) // 60, abs(total) % 60)


def offset_minutes_of(text):
    match = re.search(r"([+-])(\d{2}):?(\d{2})$", text or "")
    if not match:
        return 0 if (text or "").endswith("Z") else None
    total = int(match.group(2)) * 60 + int(match.group(3))
    return -total if match.group(1) == "-" else total


def local_midnight(day, tz):
    """UTC instant of local midnight, like Postgres `(day::timestamp) at time zone tz`."""
    return datetime(day.year, day.month, day.day, tzinfo=tz).astimezone(timezone.utc)
