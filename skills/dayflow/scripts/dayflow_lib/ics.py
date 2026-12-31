"""A small RFC 5545 reader for calendar sync. Standard library only.

Event text (titles, descriptions, locations) is data from other people. It is
returned as plain strings and must never be treated as instructions.
"""

import re
from datetime import date, datetime, timedelta, timezone

from .tz import resolve_ics_tzid

WEEKDAY_CODES = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]
MAX_PERIODS = 20000
UNSUPPORTED_PARTS = ("BYHOUR", "BYMINUTE", "BYSECOND", "BYYEARDAY", "BYWEEKNO")


class IcsError(Exception):
    pass


# ---------------------------------------------------------------------------
# Lexing
# ---------------------------------------------------------------------------


def unfold(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = []
    for raw in text.split("\n"):
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]
        elif raw.strip():
            lines.append(raw)
    return lines


def _split_outside_quotes(text, separator, maxsplit=-1):
    parts, current, quoted = [], [], False
    for char in text:
        if char == '"':
            quoted = not quoted
        if char == separator and not quoted and maxsplit != 0:
            parts.append("".join(current))
            current = []
            maxsplit -= 1
            continue
        current.append(char)
    parts.append("".join(current))
    return parts


def parse_line(line):
    head_value = _split_outside_quotes(line, ":", 1)
    if len(head_value) != 2:
        return None
    head, value = head_value
    pieces = _split_outside_quotes(head, ";")
    name = pieces[0].strip().upper()
    params = {}
    for piece in pieces[1:]:
        if "=" in piece:
            key, val = piece.split("=", 1)
            params[key.strip().upper()] = val.strip().strip('"')
    return name, params, value


def parse_components(text):
    root = {"name": "ROOT", "props": [], "children": []}
    stack = [root]
    for line in unfold(text):
        parsed = parse_line(line)
        if parsed is None:
            continue
        name, params, value = parsed
        if name == "BEGIN":
            component = {"name": value.strip().upper(), "props": [], "children": []}
            stack[-1]["children"].append(component)
            stack.append(component)
        elif name == "END":
            if len(stack) > 1:
                stack.pop()
        else:
            stack[-1]["props"].append((name, params, value))
    return root


def unescape(value):
    out, i = [], 0
    while i < len(value):
        char = value[i]
        if char == "\\" and i + 1 < len(value):
            nxt = value[i + 1]
            out.append("\n" if nxt in "nN" else nxt)
            i += 2
            continue
        out.append(char)
        i += 1
    return "".join(out)


def first(component, name):
    for prop in component["props"]:
        if prop[0] == name:
            return prop
    return None


def all_props(component, name):
    return [p for p in component["props"] if p[0] == name]


# ---------------------------------------------------------------------------
# Values
# ---------------------------------------------------------------------------


class Context:
    def __init__(self, default_tz, vtimezones):
        self.default_tz = default_tz
        self.vtimezones = vtimezones
        self.unknown_tzids = set()

    def zone(self, tzid):
        zone = resolve_ics_tzid(tzid, self.vtimezones)
        if zone is None:
            self.unknown_tzids.add(tzid)
            raise IcsError("unknown time zone %r" % tzid)
        return zone


def parse_dt(value, params, ctx):
    """-> date (all-day) or aware datetime in the event's own zone."""
    value = value.strip()
    if params.get("VALUE", "").upper() == "DATE" or re.match(r"^\d{8}$", value):
        return date(int(value[:4]), int(value[4:6]), int(value[6:8]))
    match = re.match(r"^(\d{8})T(\d{4})(\d{2})?(Z)?$", value, re.I)
    if not match:
        raise IcsError("unreadable date-time %r" % value)
    naive = datetime.strptime(match.group(1) + match.group(2) + (match.group(3) or "00"), "%Y%m%d%H%M%S")
    if match.group(4):
        return naive.replace(tzinfo=timezone.utc)
    if "TZID" in params:
        return naive.replace(tzinfo=ctx.zone(params["TZID"]))
    return naive.replace(tzinfo=ctx.default_tz)


def parse_duration(value):
    match = re.match(r"^([+-])?P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$", value.strip(), re.I)
    if not match:
        raise IcsError("unreadable duration %r" % value)
    sign, weeks, days, hours, minutes, seconds = match.groups()
    delta = timedelta(weeks=int(weeks or 0), days=int(days or 0), hours=int(hours or 0),
                      minutes=int(minutes or 0), seconds=int(seconds or 0))
    return -delta if sign == "-" else delta


def to_utc(value):
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc)
    return None


def _date_values(props, ctx):
    values = []
    for _, params, raw in props:
        for piece in raw.split(","):
            if piece.strip():
                values.append(parse_dt(piece, params, ctx))
    return values


# ---------------------------------------------------------------------------
# Recurrence
# ---------------------------------------------------------------------------


def parse_rrule(text):
    rule = {}
    for part in text.split(";"):
        if "=" in part:
            key, value = part.split("=", 1)
            rule[key.strip().upper()] = value.strip()
    return rule


def _byday(rule):
    out = []
    for item in rule.get("BYDAY", "").split(","):
        match = re.match(r"^([+-]?\d{1,2})?(MO|TU|WE|TH|FR|SA|SU)$", item.strip().upper())
        if match:
            out.append((int(match.group(1)) if match.group(1) else None, WEEKDAY_CODES.index(match.group(2))))
    return out


def _ints(rule, key):
    return [int(v) for v in rule.get(key, "").split(",") if v.strip()]


def _month_days(year, month, rule, base_day):
    following = date(year + (month == 12), month % 12 + 1, 1)
    length = (following - date(year, month, 1)).days
    bymonthday, byday = _ints(rule, "BYMONTHDAY"), _byday(rule)
    days = None
    if bymonthday:
        days = set()
        for d in bymonthday:
            actual = d if d > 0 else length + d + 1
            if 1 <= actual <= length:
                days.add(actual)
    if byday:
        matches = set()
        for ordinal, weekday in byday:
            hits = [d for d in range(1, length + 1) if date(year, month, d).weekday() == weekday]
            if ordinal is None:
                matches.update(hits)
            elif -len(hits) <= ordinal <= len(hits) and ordinal != 0:
                matches.add(hits[ordinal - 1] if ordinal > 0 else hits[ordinal])
        days = matches if days is None else days & matches
    if days is None:
        days = {base_day} if base_day <= length else set()
    return [date(year, month, d) for d in sorted(days)]


def _setpos(days, rule):
    positions = _ints(rule, "BYSETPOS")
    if not positions:
        return days
    picked = set()
    for pos in positions:
        if 0 < pos <= len(days):
            picked.add(days[pos - 1])
        elif 0 < -pos <= len(days):
            picked.add(days[pos])
    return sorted(picked)


def _period_days(rule, base, k):
    freq = rule["FREQ"]
    interval = max(1, int(rule.get("INTERVAL", "1") or 1))
    bymonth = _ints(rule, "BYMONTH")
    if freq == "DAILY":
        day = base.date() + timedelta(days=k * interval)
        days = [day]
        weekdays = {w for _, w in _byday(rule)}
        if weekdays:
            days = [d for d in days if d.weekday() in weekdays]
        monthdays = _ints(rule, "BYMONTHDAY")
        if monthdays:
            days = [d for d in days if d.day in monthdays]
    elif freq == "WEEKLY":
        wkst = WEEKDAY_CODES.index(rule.get("WKST", "MO").upper()) if rule.get("WKST", "MO").upper() in WEEKDAY_CODES else 0
        week_start = base.date() - timedelta(days=(base.weekday() - wkst) % 7) + timedelta(weeks=k * interval)
        weekdays = {w for _, w in _byday(rule)} or {base.weekday()}
        days = sorted(week_start + timedelta(days=i) for i in range(7) if (week_start + timedelta(days=i)).weekday() in weekdays)
        days = _setpos(days, rule)
    elif freq == "MONTHLY":
        index = base.year * 12 + base.month - 1 + k * interval
        days = _setpos(_month_days(index // 12, index % 12 + 1, rule, base.day), rule)
    elif freq == "YEARLY":
        year = base.year + k * interval
        months = bymonth or [base.month]
        days = []
        for month in sorted(months):
            days.extend(_month_days(year, month, rule, base.day))
        days = _setpos(days, rule)
        bymonth = []
    else:
        raise IcsError("unsupported frequency %s" % freq)
    if bymonth:
        days = [d for d in days if d.month in bymonth]
    return days


def expand(dtstart, rule, window_end, extra_dates=(), exdates=()):
    """Occurrence starts (aware, in dtstart's zone) up to window_end (UTC)."""
    freq = rule.get("FREQ", "").upper()
    if freq not in ("DAILY", "WEEKLY", "MONTHLY", "YEARLY"):
        raise IcsError("recurrence frequency %r is not supported" % (freq or "missing"))
    for part in UNSUPPORTED_PARTS:
        if part in rule:
            raise IcsError("recurrence part %s is not supported" % part)
    rule = dict(rule, FREQ=freq)
    all_day = not isinstance(dtstart, datetime)
    tz = None if all_day else dtstart.tzinfo
    base = datetime(dtstart.year, dtstart.month, dtstart.day) if all_day else dtstart.replace(tzinfo=None)
    count = int(rule["COUNT"]) if rule.get("COUNT") else None

    until = rule.get("UNTIL")
    until_cmp = None
    if until:
        until_value = until.strip()
        if re.match(r"^\d{8}$", until_value):
            until_date = date(int(until_value[:4]), int(until_value[4:6]), int(until_value[6:8]))
            until_cmp = lambda naive: naive.date() <= until_date
        else:
            match = re.match(r"^(\d{8})T(\d{6})(Z)?$", until_value, re.I)
            if match:
                naive_until = datetime.strptime(match.group(1) + match.group(2), "%Y%m%d%H%M%S")
                if match.group(3) and tz is not None:
                    until_utc = naive_until.replace(tzinfo=timezone.utc)
                    until_cmp = lambda naive: naive.replace(tzinfo=tz).astimezone(timezone.utc) <= until_utc
                else:
                    until_cmp = lambda naive: naive <= naive_until

    def aware(naive):
        return naive.date() if all_day else naive.replace(tzinfo=tz)

    def after_window(naive):
        if all_day:
            return datetime(naive.year, naive.month, naive.day, tzinfo=timezone.utc) > window_end + timedelta(days=1)
        return naive.replace(tzinfo=tz).astimezone(timezone.utc) > window_end

    excluded = set()
    for value in exdates:
        excluded.add(value if not isinstance(value, datetime) else value.astimezone(timezone.utc))

    def is_excluded(naive):
        if all_day:
            return naive.date() in excluded
        instant = naive.replace(tzinfo=tz).astimezone(timezone.utc)
        return instant in excluded or naive.date() in excluded

    results, generated = [], 0
    done = False
    for k in range(MAX_PERIODS):
        days = _period_days(rule, base, k)
        for day in days:
            naive = datetime(day.year, day.month, day.day, base.hour, base.minute, base.second)
            if naive < base:
                continue
            if until_cmp is not None and not until_cmp(naive):
                done = True
                break
            if after_window(naive):
                done = True
                break
            generated += 1
            if not is_excluded(naive):
                results.append(aware(naive))
            if count is not None and generated >= count:
                done = True
                break
        if done:
            break
    for value in extra_dates:
        if value not in results and not (isinstance(value, datetime) and value.astimezone(timezone.utc) in excluded):
            results.append(value)
    return results


# ---------------------------------------------------------------------------
# Events
# ---------------------------------------------------------------------------


def _email(value):
    value = value.strip()
    if value.lower().startswith("mailto:"):
        value = value[7:]
    return value.strip().lower()


def _instance_key(uid, recurrence):
    if recurrence is None:
        return uid
    if isinstance(recurrence, datetime):
        return "%s/%s" % (uid, recurrence.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
    return "%s/%s" % (uid, recurrence.strftime("%Y%m%d"))


def _describe(component, ctx, my_emails):
    def text(name):
        prop = first(component, name)
        return unescape(prop[2]).strip() if prop else None

    status = (text("STATUS") or "CONFIRMED").upper()
    transp = (text("TRANSP") or "OPAQUE").upper()
    busy = (text("X-MICROSOFT-CDO-BUSYSTATUS") or "").upper()
    all_day_flag = (text("X-MICROSOFT-CDO-ALLDAYEVENT") or "").upper() == "TRUE"
    my_partstat = None
    organizer = first(component, "ORGANIZER")
    if organizer and _email(organizer[2]) in my_emails:
        my_partstat = "ACCEPTED"
    for _, params, value in all_props(component, "ATTENDEE"):
        if _email(value) in my_emails:
            my_partstat = params.get("PARTSTAT", "NEEDS-ACTION").upper()
    return {
        "title": text("SUMMARY") or "",
        "status": status,
        "transp": transp,
        "busy": busy,
        "all_day_flag": all_day_flag,
        "my_partstat": my_partstat,
    }


def _span(component, ctx, start=None):
    dtstart_prop = first(component, "DTSTART")
    if dtstart_prop is None:
        raise IcsError("event has no DTSTART")
    dtstart = start if start is not None else parse_dt(dtstart_prop[2], dtstart_prop[1], ctx)
    original = parse_dt(dtstart_prop[2], dtstart_prop[1], ctx)
    dtend_prop, duration_prop = first(component, "DTEND"), first(component, "DURATION")
    if dtend_prop is not None:
        dtend = parse_dt(dtend_prop[2], dtend_prop[1], ctx)
        if isinstance(original, datetime) and isinstance(dtend, datetime):
            length = dtend.astimezone(timezone.utc) - original.astimezone(timezone.utc)
        else:
            length = timedelta(days=(_as_date(dtend) - _as_date(original)).days)
    elif duration_prop is not None:
        length = parse_duration(duration_prop[2])
    else:
        length = timedelta(days=1) if not isinstance(original, datetime) else timedelta(0)
    return dtstart, length


def _as_date(value):
    return value.date() if isinstance(value, datetime) else value


def read_events(text, default_tz, window_start, window_end, my_emails=()):
    """Event instances overlapping [window_start, window_end), plus problems.

    Returns (instances, problems, calendar_owner). Every event that cannot be
    read is reported in `problems` rather than dropped silently.
    """
    root = parse_components(text)
    calendars = [c for c in root["children"] if c["name"] == "VCALENDAR"] or [root]
    vtimezones, events = {}, []
    owner = None
    for cal in calendars:
        name_prop = first(cal, "X-WR-CALNAME")
        if name_prop and re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", name_prop[2].strip()):
            owner = name_prop[2].strip().lower()
        for child in cal["children"]:
            if child["name"] == "VTIMEZONE":
                tzid = first(child, "TZID")
                if tzid:
                    vtimezones[tzid[2].strip()] = child
            elif child["name"] == "VEVENT":
                events.append(child)
    if not events and not calendars[0]["children"] and "BEGIN:VCALENDAR" not in text.upper():
        raise IcsError("this is not an .ics calendar file")
    ctx = Context(default_tz, vtimezones)
    emails = {e.lower() for e in my_emails}
    if not emails and owner:
        emails = {owner}

    by_uid = {}
    for event in events:
        uid_prop = first(event, "UID")
        uid = uid_prop[2].strip() if uid_prop else None
        by_uid.setdefault(uid, []).append(event)

    instances, problems = [], []

    def emit(uid, recurrence, component, start, length):
        info = _describe(component, ctx, emails)
        all_day = not isinstance(start, datetime) or info["all_day_flag"]
        if isinstance(start, datetime):
            start_utc = start.astimezone(timezone.utc)
        else:
            start_utc = datetime(start.year, start.month, start.day, tzinfo=default_tz).astimezone(timezone.utc)
        end_utc = start_utc + length
        if not (start_utc < window_end and end_utc > window_start):
            return
        instances.append(dict(info, key=_instance_key(uid, recurrence), uid=uid,
                              recurrence_id=_instance_key("", recurrence)[1:] if recurrence is not None else None,
                              start=start_utc, end=end_utc, all_day=all_day))

    for uid, group in by_uid.items():
        if not uid:
            problems.append({"title": _describe(group[0], ctx, emails)["title"], "reason": "event has no UID"})
            continue
        masters = [c for c in group if first(c, "RECURRENCE-ID") is None]
        overrides = {}
        for comp in group:
            rid = first(comp, "RECURRENCE-ID")
            if rid is None:
                continue
            try:
                value = parse_dt(rid[2], rid[1], ctx)
            except IcsError as error:
                problems.append({"uid": uid, "title": _describe(comp, ctx, emails)["title"], "reason": str(error)})
                continue
            overrides[_instance_key(uid, value)] = (value, comp)

        for master in masters[:1]:
            title = _describe(master, ctx, emails)["title"]
            try:
                dtstart, length = _span(master, ctx)
                rrule_prop = first(master, "RRULE")
                rdates = _date_values(all_props(master, "RDATE"), ctx)
                if rrule_prop is None and not rdates:
                    emit(uid, None, master, dtstart, length)
                    continue
                exdates = _date_values(all_props(master, "EXDATE"), ctx)
                starts = expand(dtstart, parse_rrule(rrule_prop[2]), window_end, rdates, exdates) if rrule_prop else \
                    [dtstart] + [d for d in rdates if d != dtstart]
                for occurrence in starts:
                    key = _instance_key(uid, occurrence)
                    if key in overrides:
                        _, comp = overrides.pop(key)
                        o_start, o_length = _span(comp, ctx)
                        emit(uid, occurrence, comp, o_start, o_length)
                    else:
                        emit(uid, occurrence, master, occurrence, length)
            except IcsError as error:
                problems.append({"uid": uid, "title": title, "reason": str(error)})
        for key, (recurrence, comp) in overrides.items():
            try:
                o_start, o_length = _span(comp, ctx)
                emit(uid, recurrence, comp, o_start, o_length)
            except IcsError as error:
                problems.append({"uid": uid, "title": _describe(comp, ctx, emails)["title"], "reason": str(error)})
    instances.sort(key=lambda i: (i["start"], i["key"]))
    return instances, problems, owner
