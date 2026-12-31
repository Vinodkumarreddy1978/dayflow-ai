"""Entries as CSV for spreadsheets."""

import csv
import io

from .entries import entry_interval, parse_local_day
from .store import by_id

COLUMNS = ["id", "date", "start", "end", "duration_minutes", "category", "group", "is_distraction",
           "status", "source", "note"]
# Notes can come from calendar titles written by other people, so a value that a
# spreadsheet would run as a formula is prefixed with an apostrophe.
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def _safe(value):
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(FORMULA_START) else text


def entries_csv(data, tz, now, from_text=None, to_text=None):
    today = now.astimezone(tz).date()
    lo = parse_local_day(from_text, today) if from_text else None
    hi = parse_local_day(to_text, today) if to_text else None
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(COLUMNS)
    rows = []
    for entry in data["entries"]:
        try:
            start, end = entry_interval(entry, now)
        except (ValueError, KeyError, TypeError):
            continue
        rows.append((start, end, entry))
    rows.sort(key=lambda row: (row[0], str(row[2].get("id"))))
    count = 0
    for start, end, entry in rows:
        day = start.astimezone(tz).date()
        if (lo and day < lo) or (hi and day > hi):
            continue
        category = by_id(data, "categories", entry.get("category")) or {}
        group = by_id(data, "groups", category.get("group")) or {}
        writer.writerow([
            entry.get("id"), day.isoformat(), start.astimezone(tz).strftime("%Y-%m-%d %H:%M"),
            end.astimezone(tz).strftime("%Y-%m-%d %H:%M") if entry.get("end") else "",
            round((end - start).total_seconds() / 60), _safe(category.get("name")), _safe(group.get("name")),
            "yes" if group.get("is_distraction") else "no", entry.get("status"), entry.get("source"),
            _safe(entry.get("note")),
        ])
        count += 1
    return buffer.getvalue(), count
