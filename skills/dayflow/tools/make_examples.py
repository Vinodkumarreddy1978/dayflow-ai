#!/usr/bin/env python3
"""Regenerates examples/ and assets/ from the synthetic test scenario.

Run from the skill folder: python tools/make_examples.py
Everything written here is fake data.
"""

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))

import fixtures  # noqa: E402
from dayflow_lib import store  # noqa: E402
from dayflow_lib.tz import resolve_user_timezone  # noqa: E402

SAMPLE_ICS = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//DayFlow//Synthetic sample//EN
X-WR-CALNAME:sample.user@example.com
BEGIN:VTIMEZONE
TZID:India Standard Time
BEGIN:STANDARD
DTSTART:16010101T000000
TZOFFSETFROM:+0530
TZOFFSETTO:+0530
END:STANDARD
END:VTIMEZONE
BEGIN:VEVENT
UID:sample-standup@example.com
SUMMARY:Team standup
DTSTART;TZID=India Standard Time:20261221T100000
DTEND;TZID=India Standard Time:20261221T101500
RRULE:FREQ=WEEKLY;BYDAY=MO,WE,FR;UNTIL=20270131T000000Z
EXDATE;TZID=India Standard Time:20261225T100000
ORGANIZER:mailto:lead@example.com
ATTENDEE;PARTSTAT=ACCEPTED:mailto:sample.user@example.com
END:VEVENT
BEGIN:VEVENT
UID:sample-standup@example.com
RECURRENCE-ID;TZID=India Standard Time:20261223T100000
SUMMARY:Team standup (moved)
DTSTART;TZID=India Standard Time:20261223T113000
DTEND;TZID=India Standard Time:20261223T114500
ATTENDEE;PARTSTAT=ACCEPTED:mailto:sample.user@example.com
END:VEVENT
BEGIN:VEVENT
UID:sample-review@example.com
SUMMARY:Quarterly review\\, part 1
DTSTART:20261222T083000Z
DURATION:PT1H30M
ATTENDEE;PARTSTAT=ACCEPTED:mailto:sample.user@example.com
END:VEVENT
BEGIN:VEVENT
UID:sample-declined@example.com
SUMMARY:Optional brown-bag talk
DTSTART;TZID=Asia/Kolkata:20261222T130000
DTEND;TZID=Asia/Kolkata:20261222T140000
ATTENDEE;PARTSTAT=DECLINED:mailto:sample.user@example.com
END:VEVENT
BEGIN:VEVENT
UID:sample-tentative@example.com
SUMMARY:Vendor demo
DTSTART;TZID=Asia/Kolkata:20261223T160000
DTEND;TZID=Asia/Kolkata:20261223T170000
ATTENDEE;PARTSTAT=TENTATIVE:mailto:sample.user@example.com
END:VEVENT
BEGIN:VEVENT
UID:sample-cancelled@example.com
SUMMARY:Cancelled sync
STATUS:CANCELLED
DTSTART;TZID=Asia/Kolkata:20261224T110000
DTEND;TZID=Asia/Kolkata:20261224T113000
END:VEVENT
BEGIN:VEVENT
UID:sample-focus@example.com
SUMMARY:Focus time
TRANSP:TRANSPARENT
DTSTART;TZID=Asia/Kolkata:20261224T140000
DTEND;TZID=Asia/Kolkata:20261224T160000
END:VEVENT
BEGIN:VEVENT
UID:sample-holiday@example.com
SUMMARY:Holiday
DTSTART;VALUE=DATE:20261225
DTEND;VALUE=DATE:20261226
END:VEVENT
END:VCALENDAR
"""


def write_json(path, value):
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(value if isinstance(value, str) else json.dumps(value, indent=2) + "\n")
    print("wrote", os.path.relpath(path, ROOT))


def main():
    tz = resolve_user_timezone(fixtures.TZ_NAME)
    os.makedirs(os.path.join(ROOT, "examples"), exist_ok=True)
    os.makedirs(os.path.join(ROOT, "assets"), exist_ok=True)

    data = fixtures.data_file()
    data["entries"].sort(key=store.entry_start_key)
    write_json(os.path.join(ROOT, "examples", "sample-data.json"), store.dumps(data))
    write_json(os.path.join(ROOT, "examples", "sample-website-export.json"), fixtures.website_export())
    with open(os.path.join(ROOT, "examples", "sample-calendar.ics"), "w", encoding="utf-8", newline="") as handle:
        handle.write(SAMPLE_ICS.replace("\n", "\r\n"))
    print("wrote examples/sample-calendar.ics")

    template = store.new_data("Europe/London", fixtures.CREATED, tz)
    template["created_at"] = template["updated_at"] = "REPLACE-WITH-NOW e.g. 2027-01-05T09:00+00:00"
    template["settings"]["timezone"] = "REPLACE-WITH-IANA-ZONE e.g. Europe/London"
    write_json(os.path.join(ROOT, "assets", "dayflow-data.template.json"), store.dumps(template))


if __name__ == "__main__":
    main()
