"""Reports, with the DayFlow app's own definitions.

Every rule here has a counterpart in the app and in references/metrics.md:

  * Local Day grouping in the user's timezone; an entry crossing midnight is
    split between the two days (get_daily_totals, migration 0010).
  * Totals per category and group clamped to the range (get_time_by_category).
  * Productivity score per Local Day, null when nothing was recorded
    (get_productivity_score, goal-rules.ts).
  * Goal progress for the goal's current period (use-goals.ts), and daily
    streaks per migration 0016.
  * Findings, summary and recommendations from src/lib/ai/insights.ts.

A running entry counts up to `now`, as the app counts it up to now().
"""

import math
from datetime import date, timedelta

from .errors import DayFlowError
from .store import created_local_date, week_start_index
from .tz import local_midnight, parse_instant

MIN_MINUTES_FOR_ANALYSIS = 120
MIN_DAYS_FOR_TREND = 4
HEAVY_DAY_MINUTES = 10 * 60
CATEGORY_FACTS_LIMIT = 15
STREAK_MAX_DAYS = 3660
WEEKDAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def js_round(value):
    """Math.round / Postgres round() for the non-negative values used here."""
    return int(math.floor(value + 0.5))


def hm(minutes):
    """The app's `hours()` formatter: 45 -> '45m', 75 -> '1h 15m', 120 -> '2h'."""
    whole = math.floor(minutes / 60)
    rest = js_round(minutes % 60)
    if whole == 0:
        return "%dm" % rest
    if rest == 0:
        return "%dh" % whole
    return "%dh %dm" % (whole, rest)


def percent(value):
    return "%d%%" % js_round(value * 100)


def share_pct(part, whole):
    return round(100.0 * part / whole, 1) if whole else 0.0


def js_weekday(day):
    return (day.weekday() + 1) % 7


def days_in(start, end):
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)


def resolve_range(kind, anchor, week_starts_on):
    """`resolveRange` from the app's use-analytics.ts."""
    if kind in ("day", "daily"):
        return anchor, anchor
    if kind in ("week", "weekly"):
        start = anchor - timedelta(days=(js_weekday(anchor) - week_starts_on + 7) % 7)
        return start, start + timedelta(days=6)
    if kind in ("month", "monthly"):
        start = anchor.replace(day=1)
        following = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
        return start, following - timedelta(days=1)
    raise DayFlowError("Unknown period %r." % kind, "Use day, week, month, all, or --from/--to.")


# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------


class Model:
    def __init__(self, data, tz, now):
        self.data = data
        self.tz = tz
        self.now = now
        self.today = now.astimezone(tz).date()
        self.week_starts_on = week_start_index(data["settings"])
        self.groups = {g["id"]: g for g in data["groups"]}
        self.categories = {c["id"]: c for c in data["categories"]}
        self.weights = {}
        for group in data["groups"]:
            try:
                self.weights[group["id"]] = float(group.get("weight") or 0.0)
            except (TypeError, ValueError):
                self.weights[group["id"]] = 0.0
        self.warnings = []
        self.moments = []
        skipped = 0
        for entry in data["entries"]:
            category = self.categories.get(entry.get("category"))
            group = self.groups.get(category.get("group")) if category else None
            if group is None:
                skipped += 1
                continue
            try:
                start = parse_instant(entry.get("start"))
                end = parse_instant(entry.get("end")) if entry.get("end") else now
            except ValueError:
                skipped += 1
                continue
            if start is None or end <= start:
                continue
            self.moments.append(
                {
                    "id": entry.get("id"),
                    "category_id": category["id"],
                    "group_id": group["id"],
                    "is_distraction": bool(group.get("is_distraction")),
                    "status": entry.get("status") or "completed",
                    "start": start,
                    "end": end,
                }
            )
        if skipped:
            self.warnings.append(
                "%d entries were left out because their category or times are unreadable. "
                "Run `validate` to find them." % skipped
            )

        self._starts = {}
        self.slices = {}
        for index, moment in enumerate(self.moments):
            day = moment["start"].astimezone(tz).date()
            last = moment["end"].astimezone(tz).date()
            while day <= last:
                lo, hi = self.day_start(day), self.day_start(day + timedelta(days=1))
                seconds = (min(moment["end"], hi) - max(moment["start"], lo)).total_seconds()
                if seconds > 0:
                    self.slices.setdefault(day, []).append((index, seconds / 60.0))
                day += timedelta(days=1)

        created = created_local_date(data, tz)
        first_entry = min((m["start"].astimezone(tz).date() for m in self.moments), default=None)
        candidates = [d for d in (created, first_entry) if d is not None]
        self.first_day = min(candidates) if candidates else None

    def day_start(self, day):
        cached = self._starts.get(day)
        if cached is None:
            cached = local_midnight(day, self.tz)
            self._starts[day] = cached
        return cached

    def day_total(self, day):
        return js_round(sum(m for _, m in self.slices.get(day, [])))


# ---------------------------------------------------------------------------
# Period facts (get_period_facts)
# ---------------------------------------------------------------------------


def period_facts(model, start, end):
    by_day = []
    group_minutes, group_moments = {}, {}
    category_minutes, category_moments = {}, {}
    distinct = set()
    for day in days_in(start, end):
        day_slices = model.slices.get(day, [])
        total = sum(m for _, m in day_slices)
        distracted = sum(m for i, m in day_slices if model.moments[i]["is_distraction"])
        by_day.append(
            {
                "date": day.isoformat(),
                "minutes": js_round(total),
                "distractedMinutes": js_round(distracted),
                "momentCount": len({i for i, _ in day_slices}),
            }
        )
        for i, minutes in day_slices:
            moment = model.moments[i]
            distinct.add(i)
            gid, cid = moment["group_id"], moment["category_id"]
            group_minutes[gid] = group_minutes.get(gid, 0.0) + minutes
            group_moments.setdefault(gid, set()).add(i)
            category_minutes[cid] = category_minutes.get(cid, 0.0) + minutes
            category_moments.setdefault(cid, set()).add(i)

    recorded = sum(row["minutes"] for row in by_day)
    days_with_data = sum(1 for row in by_day if row["minutes"] > 0)
    by_group = sorted(
        (
            {
                "id": gid,
                "name": str(model.groups[gid].get("name")),
                "isDistraction": bool(model.groups[gid].get("is_distraction")),
                "minutes": js_round(minutes),
                "momentCount": len(group_moments[gid]),
            }
            for gid, minutes in group_minutes.items()
            if minutes > 0
        ),
        key=lambda g: (-g["minutes"], g["name"]),
    )
    by_category = sorted(
        (
            {
                "id": cid,
                "name": str(model.categories[cid].get("name")),
                "parentName": str(model.groups[model.categories[cid]["group"]].get("name")),
                "minutes": js_round(minutes),
                "momentCount": len(category_moments[cid]),
            }
            for cid, minutes in category_minutes.items()
            if minutes > 0
        ),
        key=lambda g: (-g["minutes"], g["name"]),
    )
    lo, hi = model.day_start(start), model.day_start(end + timedelta(days=1))
    auto_closed = sum(
        1 for m in model.moments if m["status"] == "auto_closed" and lo <= m["start"] < hi
    )
    return {
        "period": {"start": start.isoformat(), "end": end.isoformat(), "days": (end - start).days + 1},
        "totals": {
            "recordedMinutes": recorded,
            "distractedMinutes": sum(r["distractedMinutes"] for r in by_day),
            "momentCount": sum(r["momentCount"] for r in by_day),
            "daysWithData": days_with_data,
            "averageMinutesPerDay": js_round(recorded / days_with_data) if days_with_data else 0,
        },
        "byParentCategory": by_group,
        "byCategory": by_category[:CATEGORY_FACTS_LIMIT],
        "byCategoryAll": by_category,
        "byDay": by_day,
        "quality": {"autoClosedCount": auto_closed},
        "distinctEntries": len(distinct),
    }


def productivity_score(model, day):
    """get_productivity_score: None on a day with nothing recorded."""
    day_slices = model.slices.get(day, [])
    if not day_slices:
        return None
    per_group = {}
    for i, minutes in day_slices:
        gid = model.moments[i]["group_id"]
        per_group[gid] = per_group.get(gid, 0.0) + minutes
    raw = positive = 0.0
    for gid, minutes in per_group.items():
        weight = model.weights.get(gid, 0.0)
        raw += minutes * weight
        if weight > 0:
            positive += minutes
    return int(max(0, min(100, js_round(50 + 50 * (raw / max(positive, 1))))))


def hour_of_day(model, start, end):
    from datetime import timezone as _tz

    lo, hi = model.day_start(start), model.day_start(end + timedelta(days=1))
    buckets = [0.0] * 24
    for moment in model.moments:
        t, e = max(moment["start"], lo), min(moment["end"], hi)
        while t < e:
            local = t.astimezone(model.tz)
            boundary = (local.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)).astimezone(_tz.utc)
            if boundary <= t:
                boundary = t + timedelta(hours=1)
            nxt = min(boundary, e)
            buckets[local.hour] += (nxt - t).total_seconds() / 60.0
            t = nxt
    total = sum(buckets)
    return [
        {
            "hour": h,
            "label": "%02d:00-%02d:00" % (h, (h + 1) % 24),
            "minutes": js_round(m),
            "sharePct": share_pct(m, total),
        }
        for h, m in enumerate(buckets)
    ]


# ---------------------------------------------------------------------------
# Goals and streaks
# ---------------------------------------------------------------------------


def goal_minutes_on(model, goal, day):
    total = 0.0
    for i, minutes in model.slices.get(day, []):
        moment = model.moments[i]
        if goal["target_type"] == "category" and moment["category_id"] == goal["target"]:
            total += minutes
        elif goal["target_type"] == "group" and moment["group_id"] == goal["target"]:
            total += minutes
    return total


def is_goal_met(achieved, target, direction):
    return achieved >= target if direction == "at_least" else achieved <= target


def is_streak_day(achieved, moment_count, target, direction):
    if direction == "at_least":
        return achieved >= target
    return moment_count > 0 and achieved <= target


def streak(model, goal):
    """public.get_streak as rewritten in migration 0016."""
    target, direction = int(goal["minutes"]), goal["direction"]
    today = model.today
    first = model.first_day or today
    first = max(first, today - timedelta(days=STREAK_MAX_DAYS))
    if first > today:
        return {"current": 0, "longest": 0}
    current = longest = running = 0
    broken = False
    day = today
    while day >= first:
        achieved = js_round(goal_minutes_on(model, goal, day))
        count = len({i for i, _ in model.slices.get(day, [])})
        if is_streak_day(achieved, count, target, direction):
            running += 1
            longest = max(longest, running)
            if not broken:
                current = running
        elif day == today and not (direction == "at_most" and achieved > target):
            pass
        else:
            running = 0
            broken = True
        day -= timedelta(days=1)
    return {"current": current, "longest": longest}


def goal_target_name(model, goal):
    lookup = model.categories if goal["target_type"] == "category" else model.groups
    target = lookup.get(goal["target"])
    return str(target.get("name")) if target else None


def goal_status(model, goal, anchor, start=None, end=None):
    target = int(goal["minutes"])
    p_start, p_end = resolve_range(goal["period"], anchor, model.week_starts_on)
    achieved = js_round(sum(goal_minutes_on(model, goal, d) for d in days_in(p_start, p_end)))
    result = {
        "id": goal.get("id"),
        "target": goal_target_name(model, goal),
        "targetType": goal["target_type"],
        "period": goal["period"],
        "direction": goal["direction"],
        "targetMinutes": target,
        "targetHm": hm(target),
        "active": bool(goal.get("active", True)),
        "currentPeriod": {
            "start": p_start.isoformat(),
            "end": p_end.isoformat(),
            "inProgress": p_end >= model.today,
            "achievedMinutes": achieved,
            "achievedHm": hm(achieved),
            "progressPct": round(min(1.0, achieved / target) * 100, 1) if target > 0 else 0,
            "met": is_goal_met(achieved, target, goal["direction"]),
        },
        "streak": streak(model, goal) if goal["period"] == "daily" else None,
    }
    if result["target"] is None:
        model.warnings.append("Goal %s points at a missing category or group." % goal.get("id"))
    if goal["period"] == "daily" and start is not None:
        evaluated = met = links = 0
        daily = []
        for day in days_in(start, min(end, model.today)):
            minutes = js_round(goal_minutes_on(model, goal, day))
            count = len({i for i, _ in model.slices.get(day, [])})
            is_met = is_goal_met(minutes, target, goal["direction"])
            is_link = is_streak_day(minutes, count, target, goal["direction"])
            evaluated += 1
            met += is_met
            links += is_link
            daily.append(
                {"date": day.isoformat(), "minutes": minutes, "recordedAnything": count > 0,
                 "met": is_met, "countsForStreak": is_link}
            )
        result["inSelectedPeriod"] = {"daysEvaluated": evaluated, "daysMet": met, "daysMetWithRecords": links}
        if evaluated <= 31:
            result["inSelectedPeriod"]["days"] = daily
    return result


# ---------------------------------------------------------------------------
# Findings (src/lib/ai/insights.ts)
# ---------------------------------------------------------------------------


def _ev(label, value):
    return {"label": label, "value": value}


def insight_data_quality(f):
    auto, count = f["quality"]["autoClosedCount"], f["totals"]["momentCount"]
    if auto == 0 or count == 0 or auto / count < 0.15:
        return None
    return {
        "id": "data-quality", "kind": "warning",
        "title": "%d activities were closed automatically" % auto,
        "detail": "That is %s of this period's entries, recorded as estimates rather than measurements. "
        "Correcting the ones you remember will sharpen everything above." % percent(auto / count),
        "evidence": [_ev("Estimated entries", str(auto)), _ev("Total entries", str(count))],
    }


def insight_dominant(f):
    recorded = f["totals"]["recordedMinutes"]
    if recorded < MIN_MINUTES_FOR_ANALYSIS or not f["byParentCategory"]:
        return None
    top = f["byParentCategory"][0]
    if top["minutes"] <= 0 or top["minutes"] / recorded < 0.2:
        return None
    return {
        "id": "dominant-category", "kind": "observation",
        "title": "%s took the largest share" % top["name"],
        "detail": "%s of your %s recorded, across %d %s." % (
            hm(top["minutes"]), hm(recorded), top["momentCount"],
            "activity" if top["momentCount"] == 1 else "activities"),
        "evidence": [_ev(top["name"], hm(top["minutes"])),
                     _ev("Share of recorded time", percent(top["minutes"] / recorded))],
    }


def insight_distraction(f):
    t = f["totals"]
    if t["recordedMinutes"] < MIN_MINUTES_FOR_ANALYSIS or t["distractedMinutes"] <= 0:
        return None
    share = t["distractedMinutes"] / t["recordedMinutes"]
    per_day = t["distractedMinutes"] / t["daysWithData"] if t["daysWithData"] > 0 else 0
    high = share >= 0.25
    return {
        "id": "distraction-share", "kind": "warning" if high else "observation",
        "title": ("Distraction was %s of your recorded time" if high else "Distraction stayed at %s") % percent(share),
        "detail": ("That is about %s on an average recorded day. Worth knowing where it went, rather than "
                   "resolving to do better." % hm(per_day)) if high
        else "About %s on an average recorded day." % hm(per_day),
        "evidence": [_ev("Distracted", hm(t["distractedMinutes"])), _ev("Recorded", hm(t["recordedMinutes"]))],
    }


def insight_sustained_load(f):
    if len(f["byDay"]) < MIN_DAYS_FOR_TREND:
        return None
    longest = current = 0
    for day in f["byDay"]:
        current = current + 1 if day["minutes"] >= HEAVY_DAY_MINUTES else 0
        longest = max(longest, current)
    if longest < 3:
        return None
    return {
        "id": "sustained-load", "kind": "warning",
        "title": "%d heavy days in a row" % longest,
        "detail": "Ten hours or more recorded on %d consecutive days. If that was a deadline, fine. If it is "
        "becoming normal, it is worth noticing now rather than later." % longest,
        "evidence": [_ev("Consecutive heavy days", str(longest))],
    }


def insight_fragmentation(f):
    candidates = [
        dict(c, averageMinutes=c["minutes"] / c["momentCount"])
        for c in f["byCategory"] if c["momentCount"] >= 6 and c["minutes"] >= 60
    ]
    candidates = sorted((c for c in candidates if c["averageMinutes"] <= 20), key=lambda c: -c["momentCount"])
    if not candidates:
        return None
    worst = candidates[0]
    average = hm(js_round(worst["averageMinutes"]))
    return {
        "id": "fragmentation", "kind": "habit",
        "title": "%s came in %d short bursts" % (worst["name"], worst["momentCount"]),
        "detail": "Averaging %s each. Whether that is a problem depends on the work - but it is not the same as "
        "%s of uninterrupted time, and a chart cannot tell you that." % (average, hm(worst["minutes"])),
        "evidence": [_ev("Entries", str(worst["momentCount"])), _ev("Average length", average),
                     _ev("Total", hm(worst["minutes"]))],
    }


def insight_consistency(f):
    days = f["period"]["days"]
    if days < MIN_DAYS_FOR_TREND:
        return None
    with_data = f["totals"]["daysWithData"]
    coverage = with_data / days
    evidence = [_ev("Days recorded", "%d/%d" % (with_data, days))]
    if coverage >= 0.85:
        return {
            "id": "consistency", "kind": "achievement",
            "title": "You recorded %d of %d days" % (with_data, days),
            "detail": "Consistent enough that the numbers above are worth trusting. Most of the value in "
            "tracking comes from exactly this.",
            "evidence": evidence,
        }
    if coverage < 0.5:
        return {
            "id": "consistency", "kind": "observation",
            "title": "Only %d of %d days have records" % (with_data, days),
            "detail": "Everything else here describes those days only. The gaps are not counted as empty - "
            "they are simply unknown.",
            "evidence": evidence,
        }
    return None


def insight_trend(f):
    previous, recorded = f["comparison"]["previousPeriodMinutes"], f["totals"]["recordedMinutes"]
    if previous < MIN_MINUTES_FOR_ANALYSIS or recorded < MIN_MINUTES_FOR_ANALYSIS:
        return None
    change = (recorded - previous) / previous
    evidence = [_ev("This period", hm(recorded)), _ev("Previous", hm(previous))]
    if abs(change) < 0.15:
        return {
            "id": "trend", "kind": "observation", "title": "Roughly the same as last period",
            "detail": "%s against %s. Steady, which is usually the point." % (hm(recorded), hm(previous)),
            "evidence": evidence,
        }
    return {
        "id": "trend", "kind": "observation",
        "title": ("You recorded %s more than last period" if change > 0 else "You recorded %s less than last period")
        % percent(abs(change)),
        "detail": "%s against %s. This can mean your time changed, or only that your tracking did."
        % (hm(recorded), hm(previous)),
        "evidence": evidence,
    }


def insight_neglected(f):
    # Mirrors the app, where byParentCategory never holds a zero row, so this
    # never fires. groupsWithNoTime in the report carries that fact instead.
    if f["period"]["days"] < 7:
        return None
    empty = [g for g in f["byParentCategory"] if g["minutes"] == 0 and not g["isDistraction"]]
    if not empty or len(empty) > 3:
        return None
    return {
        "id": "neglected", "kind": "observation",
        "title": "Nothing recorded under %s" % ", ".join(g["name"] for g in empty),
        "detail": "Either it did not happen, or it happened and was not recorded. Both are worth knowing, "
        "and only you can say which.",
        "evidence": [_ev(g["name"], "0m") for g in empty],
    }


INSIGHT_PROVIDERS = [
    insight_data_quality, insight_dominant, insight_distraction, insight_sustained_load,
    insight_fragmentation, insight_consistency, insight_trend, insight_neglected,
]


def derive_insights(facts):
    found = []
    for provider in INSIGHT_PROVIDERS:
        try:
            insight = provider(facts)
        except Exception:
            insight = None
        if insight:
            found.append(insight)
    return found


def deterministic_summary(facts, insights):
    t = facts["totals"]
    if t["recordedMinutes"] == 0:
        return ("Nothing was recorded between %s and %s. No conclusions to draw, which is itself a fine outcome "
                "for a week you were not trying to measure." % (facts["period"]["start"], facts["period"]["end"]))
    parts = ["You recorded %s across %d %s, in %d %s." % (
        hm(t["recordedMinutes"]), t["daysWithData"], "day" if t["daysWithData"] == 1 else "days",
        t["momentCount"], "entry" if t["momentCount"] == 1 else "entries")]
    top = [g for g in facts["byParentCategory"] if g["minutes"] > 0][:3]
    if top:
        parts.append("Most of it went to %s." % ", ".join("%s (%s)" % (g["name"], hm(g["minutes"])) for g in top))
    warnings = [i for i in insights if i["kind"] == "warning"]
    if warnings:
        parts.append(". ".join(i["title"] for i in warnings) + ".")
    return " ".join(parts)


def deterministic_recommendations(insights):
    ids = {i["id"] for i in insights}
    out = []
    if "data-quality" in ids:
        out.append("Review the entries marked as estimates and correct the ones you remember - it takes a minute "
                   "and makes every chart honest.")
    if "fragmentation" in ids:
        out.append("Try one deliberately protected block for the work that came in bursts, and compare how it feels.")
    if "sustained-load" in ids:
        out.append("Plan one genuinely lighter day this week rather than waiting for one to happen.")
    if any(i["id"] == "distraction-share" and i["kind"] == "warning" for i in insights):
        out.append("Pick the single largest distraction category and set an at-most goal on it. One target you "
                   "watch beats a resolution you forget.")
    if any(i["id"] == "consistency" and i["kind"] == "observation" for i in insights):
        out.append("Recording just the start of an activity is enough - DayFlow will ask you to stop it later.")
    return out[:5]


# ---------------------------------------------------------------------------
# The report
# ---------------------------------------------------------------------------


def parse_day(text, flag, today):
    word = str(text).strip().lower()
    if word == "today":
        return today
    if word == "yesterday":
        return today - timedelta(days=1)
    try:
        return date.fromisoformat(word)
    except ValueError:
        raise DayFlowError("%s must be a date like 2026-12-14 (or today/yesterday), got %r." % (flag, text))


def build_report(data, tz, now, period="week", anchor_text=None, from_text=None, to_text=None, top=10):
    model = Model(data, tz, now)
    today = model.today
    anchor = parse_day(anchor_text, "--date", today) if anchor_text else today

    if from_text or to_text:
        end = parse_day(to_text, "--to", today) if to_text else today
        start = parse_day(from_text, "--from", today) if from_text else resolve_range("week", end, model.week_starts_on)[0]
        period_type = "custom"
    elif period == "all":
        start = model.first_day or today
        end = today
        period_type = "all"
    else:
        start, end = resolve_range(period, anchor, model.week_starts_on)
        period_type = {"daily": "day", "weekly": "week", "monthly": "month"}.get(period, period)

    if start > end:
        raise DayFlowError("The start date %s is after the end date %s." % (start, end))
    if start > today:
        raise DayFlowError("That period (%s to %s) has not started yet." % (start, end))
    requested_end = end
    end = min(end, today)
    days = (end - start).days + 1

    facts = period_facts(model, start, end)

    comparison = None
    if period_type != "all":
        prev_end = start - timedelta(days=1)
        prev_start = start - timedelta(days=days)
        previous = sum(model.day_total(d) for d in days_in(prev_start, prev_end))
        current = facts["totals"]["recordedMinutes"]
        comparison = {
            "previousStart": prev_start.isoformat(),
            "previousEnd": prev_end.isoformat(),
            "previousPeriodMinutes": previous,
            "previousHm": hm(previous),
            "changePct": round(100.0 * (current - previous) / previous, 1) if previous else None,
        }
    facts["comparison"] = {"previousPeriodMinutes": comparison["previousPeriodMinutes"] if comparison else 0}
    insights = derive_insights(facts)
    totals = facts["totals"]
    recorded = totals["recordedMinutes"]

    by_day = []
    for row in facts["byDay"]:
        day = date.fromisoformat(row["date"])
        by_day.append(dict(row, weekday=WEEKDAY_NAMES[day.weekday()], hm=hm(row["minutes"]),
                           productivityScore=productivity_score(model, day)))

    weekday_rows = {}
    for row in by_day:
        key = js_weekday(date.fromisoformat(row["date"]))
        bucket = weekday_rows.setdefault(key, {"minutes": 0, "distractedMinutes": 0, "daysInPeriod": 0, "daysWithData": 0})
        bucket["minutes"] += row["minutes"]
        bucket["distractedMinutes"] += row["distractedMinutes"]
        bucket["daysInPeriod"] += 1
        bucket["daysWithData"] += row["minutes"] > 0
    by_weekday = []
    for key in [(model.week_starts_on + i) % 7 for i in range(7)]:
        if key in weekday_rows:
            b = weekday_rows[key]
            average = js_round(b["minutes"] / b["daysWithData"]) if b["daysWithData"] else 0
            by_weekday.append({"weekday": WEEKDAY_NAMES[(key - 1) % 7], "minutes": b["minutes"], "hm": hm(b["minutes"]),
                               "distractedMinutes": b["distractedMinutes"], "daysInPeriod": b["daysInPeriod"],
                               "daysWithData": b["daysWithData"], "averagePerRecordedDay": average,
                               "averageHm": hm(average)})

    shown, rest = facts["byCategoryAll"][: max(1, top)], facts["byCategoryAll"][max(1, top):]
    used = {g["id"] for g in facts["byParentCategory"]}
    scored = [r for r in by_day if r["productivityScore"] is not None]
    goal_anchor = anchor if period_type in ("day", "week", "month") else end
    goals = [goal_status(model, g, goal_anchor, start, end) for g in data["goals"] if g.get("active", True)]

    return {
        "period": {"type": period_type, "start": start.isoformat(), "end": end.isoformat(), "days": days,
                   "requestedEnd": requested_end.isoformat(), "cutAtToday": requested_end > end,
                   "timezone": data["settings"].get("timezone"),
                   "weekStartsOn": WEEKDAY_NAMES[(model.week_starts_on - 1) % 7]},
        "asOf": now.astimezone(tz).strftime("%Y-%m-%d %H:%M"),
        "warnings": model.warnings,
        "totals": {
            "recordedMinutes": recorded, "recordedHm": hm(recorded),
            "distractedMinutes": totals["distractedMinutes"], "distractedHm": hm(totals["distractedMinutes"]),
            "distractedSharePct": share_pct(totals["distractedMinutes"], recorded),
            "daysWithData": totals["daysWithData"],
            "averageMinutesPerRecordedDay": totals["averageMinutesPerDay"],
            "averageHm": hm(totals["averageMinutesPerDay"]),
            "momentCount": totals["momentCount"], "distinctEntries": facts["distinctEntries"],
            "autoClosedEntries": facts["quality"]["autoClosedCount"],
            "runningEntries": sum(1 for e in data["entries"] if not e.get("end")),
        },
        "comparison": comparison,
        "byGroup": [
            {"id": g["id"], "name": g["name"], "isDistraction": g["isDistraction"], "minutes": g["minutes"],
             "hm": hm(g["minutes"]), "sharePct": share_pct(g["minutes"], recorded), "momentCount": g["momentCount"],
             "productivityWeight": model.weights.get(g["id"], 0.0),
             "color": model.groups[g["id"]].get("color")}
            for g in facts["byParentCategory"]
        ],
        "groupsWithNoTime": sorted(str(g.get("name")) for g in data["groups"]
                                   if g["id"] not in used and not g.get("archived")),
        "topCategories": [
            {"id": c["id"], "name": c["name"], "group": c["parentName"], "minutes": c["minutes"], "hm": hm(c["minutes"]),
             "sharePct": share_pct(c["minutes"], recorded), "momentCount": c["momentCount"],
             "averageMinutesPerEntry": js_round(c["minutes"] / c["momentCount"]) if c["momentCount"] else 0}
            for c in shown
        ],
        "otherCategories": {"count": len(rest), "minutes": sum(c["minutes"] for c in rest),
                            "hm": hm(sum(c["minutes"] for c in rest))},
        "productivity": {
            "enabled": bool(data["settings"].get("productivity_enabled", True)),
            "daysScored": len(scored),
            "averageDailyScore": round(sum(r["productivityScore"] for r in scored) / len(scored), 1) if scored else None,
            "highestDay": max(scored, key=lambda r: r["productivityScore"])["date"] if scored else None,
            "lowestDay": min(scored, key=lambda r: r["productivityScore"])["date"] if scored else None,
        },
        "goals": goals,
        "byDay": by_day,
        "byWeekday": by_weekday,
        "byHourOfDay": hour_of_day(model, start, end),
        "insights": insights,
        "appSummary": deterministic_summary(facts, insights),
        "appRecommendations": deterministic_recommendations(insights),
    }
