"""A report as plain text (any chat) or as an SVG chart (no plotting library needed)."""

from datetime import date
from xml.sax.saxutils import escape

BAR = "\u2588"


def _bar(value, maximum, width=24):
    if maximum <= 0:
        return ""
    return BAR * max(1 if value > 0 else 0, int(round(width * value / maximum)))


def _day_label(iso):
    return date.fromisoformat(iso).strftime("%a %d %b")


def text_report(report):
    p, t = report["period"], report["totals"]
    title = {"day": "Daily", "week": "Weekly", "month": "Monthly", "all": "All-time", "custom": "Custom"}.get(p["type"], "")
    lines = [
        "DayFlow %s report: %s to %s (%s)" % (title.lower(), _day_label(p["start"]), _day_label(p["end"]), p["timezone"]),
        "",
        "Recorded %s over %d of %d days (%s per recorded day), %d entries."
        % (t["recordedHm"], t["daysWithData"], p["days"], t["averageHm"], t["momentCount"]),
        "Distracted time: %s (%s%% of recorded time)." % (t["distractedHm"], t["distractedSharePct"]),
    ]
    c = report.get("comparison")
    if c and c.get("changePct") is not None:
        lines.append("Previous period (%s to %s): %s (%+.1f%%)." % (c["previousStart"], c["previousEnd"], c["previousHm"], c["changePct"]))
    if p.get("cutAtToday"):
        lines.append("The period is still in progress; figures run to %s." % report["asOf"])
    if report["byGroup"]:
        lines += ["", "By group:"]
        top = max(g["minutes"] for g in report["byGroup"])
        for g in report["byGroup"]:
            lines.append("  %-18s %8s %5.1f%%  %s" % (g["name"][:18], g["hm"], g["sharePct"], _bar(g["minutes"], top)))
    if report["topCategories"]:
        lines += ["", "Top categories:"]
        for cat in report["topCategories"]:
            lines.append("  %-18s %8s %5.1f%%  (%d %s)" % (cat["name"][:18], cat["hm"], cat["sharePct"], cat["momentCount"],
                                                           "entry" if cat["momentCount"] == 1 else "entries"))
    if len(report["byDay"]) > 1:
        lines += ["", "By day:"]
        top = max((d["minutes"] for d in report["byDay"]), default=0)
        for d in report["byDay"]:
            score = "" if d["productivityScore"] is None else "  score %d" % d["productivityScore"]
            lines.append("  %-11s %8s  %s%s" % (_day_label(d["date"]), d["hm"], _bar(d["minutes"], top, 20), score))
    prod = report["productivity"]
    if prod["enabled"] and prod["daysScored"]:
        lines += ["", "Productivity score: average %.1f over %d scored days." % (prod["averageDailyScore"], prod["daysScored"])]
    if report["goals"]:
        lines += ["", "Goals:"]
        for g in report["goals"]:
            cp = g["currentPeriod"]
            verb = "at least" if g["direction"] == "at_least" else "at most"
            streak = "" if g["streak"] is None else "; streak %d (best %d)" % (g["streak"]["current"], g["streak"]["longest"])
            lines.append("  %s %s %s %s: %s so far (%s to %s), %s%s" % (
                g["target"], g["period"], verb, g["targetHm"], cp["achievedHm"], cp["start"], cp["end"],
                "met" if cp["met"] else "not met", streak))
    if report["insights"]:
        lines += ["", "Findings:"]
        for i in report["insights"]:
            lines.append("  - %s. %s" % (i["title"], i["detail"]))
    if report["appRecommendations"]:
        lines += ["", "Suggestions:"]
        for r in report["appRecommendations"]:
            lines.append("  - " + r)
    for w in report["warnings"]:
        lines.append("Note: " + w)
    return "\n".join(lines) + "\n"


def svg_chart(report):
    """Two panels: time by group (horizontal bars) and time by day (columns)."""
    groups = report["byGroup"][:10]
    days = report["byDay"] if len(report["byDay"]) <= 62 else report["byDay"][-62:]
    width, row, top_pad = 720, 26, 56
    group_height = top_pad + row * max(1, len(groups)) + 20
    day_height = 220
    height = group_height + day_height + 40
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" '
        'font-family="Segoe UI, Helvetica, Arial, sans-serif" font-size="12">' % (width, height, width, height),
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        '<text x="16" y="24" font-size="16" font-weight="600" fill="#0f172a">%s</text>' % escape(
            "DayFlow: %s to %s - %s recorded" % (report["period"]["start"], report["period"]["end"], report["totals"]["recordedHm"])),
        '<text x="16" y="44" fill="#475569">Time by group</text>',
    ]
    top = max((g["minutes"] for g in groups), default=0) or 1
    for i, g in enumerate(groups):
        y = top_pad + i * row
        length = int(420 * g["minutes"] / top)
        out.append('<text x="16" y="%d" fill="#0f172a">%s</text>' % (y + 15, escape(g["name"][:22])))
        out.append('<rect x="180" y="%d" width="%d" height="18" rx="3" fill="%s"/>' % (y + 2, max(length, 1), escape(g.get("color") or "#64748b")))
        out.append('<text x="%d" y="%d" fill="#334155">%s (%s%%)</text>' % (186 + length, y + 15, escape(g["hm"]), g["sharePct"]))
    base = group_height + day_height
    out.append('<text x="16" y="%d" fill="#475569">Time by day (distracted part in red)</text>' % (group_height + 10))
    peak = max((d["minutes"] for d in days), default=0) or 1
    slot = (width - 60) / max(1, len(days))
    for i, d in enumerate(days):
        x = 40 + i * slot
        h = int((day_height - 50) * d["minutes"] / peak)
        dh = int((day_height - 50) * d["distractedMinutes"] / peak)
        out.append('<rect x="%.1f" y="%d" width="%.1f" height="%d" fill="#2563eb"><title>%s %s</title></rect>' % (
            x, base - h, max(slot - 4, 1), h, escape(d["date"]), escape(d["hm"])))
        if dh:
            out.append('<rect x="%.1f" y="%d" width="%.1f" height="%d" fill="#e11d48"/>' % (x, base - dh, max(slot - 4, 1), dh))
        if len(days) <= 14 or i % max(1, len(days) // 10) == 0:
            out.append('<text x="%.1f" y="%d" font-size="10" fill="#475569">%s</text>' % (x, base + 14, escape(d["date"][5:])))
    out.append("</svg>")
    return "\n".join(out) + "\n"
