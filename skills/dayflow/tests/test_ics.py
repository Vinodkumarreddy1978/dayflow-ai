import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

from helpers import IST
from dayflow_lib import ics, tz

UTC = timezone.utc
WINDOW = (datetime(2026, 11, 1, tzinfo=UTC), datetime(2027, 1, 1, tzinfo=UTC))


def cal(body, extra=""):
    return "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Test//EN\r\n%s%s\r\nEND:VCALENDAR\r\n" % (extra, body.strip().replace("\n", "\r\n"))


def read(text, emails=("me@example.com",)):
    instances, problems, _ = ics.read_events(text, IST, WINDOW[0], WINDOW[1], emails)
    return instances, problems


STANDUP = """
BEGIN:VEVENT
UID:standup-1
SUMMARY:Team standup
DTSTART;TZID=India Standard Time:20261201T100000
DTEND;TZID=India Standard Time:20261201T101500
RRULE:FREQ=WEEKLY;BYDAY=TU,TH;COUNT=6
EXDATE;TZID=India Standard Time:20261203T100000
END:VEVENT
BEGIN:VEVENT
UID:standup-1
RECURRENCE-ID;TZID=India Standard Time:20261208T100000
SUMMARY:Team standup (moved)
DTSTART;TZID=India Standard Time:20261208T113000
DTEND;TZID=India Standard Time:20261208T120000
END:VEVENT
"""


class Parsing(unittest.TestCase):
    def test_unfolding_and_escapes(self):
        text = cal("BEGIN:VEVENT\nUID:a\nSUMMARY:Budget\\, Q1\\; plan\n  review\nDTSTART:20261201T040000Z\nDURATION:PT45M\nEND:VEVENT")
        (event,), _ = read(text)
        self.assertEqual(event["title"], "Budget, Q1; plan review")
        self.assertEqual(event["end"] - event["start"], timedelta(minutes=45))

    def test_quoted_parameters(self):
        text = cal('BEGIN:VEVENT\nUID:q\nSUMMARY:x\nDTSTART;TZID="Asia/Kolkata":20261201T100000\nDTEND;TZID="Asia/Kolkata":20261201T110000\n'
                   'ATTENDEE;CN="Me: Myself";PARTSTAT=DECLINED:mailto:me@example.com\nEND:VEVENT')
        (event,), _ = read(text)
        self.assertEqual(event["start"], datetime(2026, 12, 1, 4, 30, tzinfo=UTC))
        self.assertEqual(event["my_partstat"], "DECLINED")

    def test_weekly_rrule_count_exdate_and_override(self):
        events, problems = read(cal(STANDUP))
        self.assertEqual(problems, [])
        starts = [e["start"].astimezone(IST).strftime("%m-%d %H:%M") for e in events]
        # Tue/Thu x6 from 1 Dec: 1, 3 (excluded), 8 (moved to 11:30), 10, 15, 17.
        self.assertEqual(starts, ["12-01 10:00", "12-08 11:30", "12-10 10:00", "12-15 10:00", "12-17 10:00"])
        moved = events[1]
        self.assertEqual(moved["title"], "Team standup (moved)")
        self.assertEqual(moved["key"], "standup-1/20261208T043000Z")
        self.assertEqual(moved["end"] - moved["start"], timedelta(minutes=30))
        self.assertEqual(events[0]["end"] - events[0]["start"], timedelta(minutes=15))

    def test_utc_and_floating_times(self):
        text = cal("BEGIN:VEVENT\nUID:u\nSUMMARY:x\nDTSTART:20261201T090000Z\nDTEND:20261201T100000Z\nEND:VEVENT\n"
                   "BEGIN:VEVENT\nUID:f\nSUMMARY:y\nDTSTART:20261201T090000\nDTEND:20261201T100000\nEND:VEVENT")
        events, _ = read(text)
        by_uid = {e["uid"]: e["start"] for e in events}
        self.assertEqual(by_uid["u"], datetime(2026, 12, 1, 9, tzinfo=UTC))
        self.assertEqual(by_uid["f"], datetime(2026, 12, 1, 3, 30, tzinfo=UTC))  # floating = user's zone

    def test_classification_fields(self):
        text = cal("""
BEGIN:VEVENT
UID:declined
SUMMARY:d
DTSTART:20261201T040000Z
DTEND:20261201T050000Z
ATTENDEE;PARTSTAT=DECLINED:mailto:ME@example.com
END:VEVENT
BEGIN:VEVENT
UID:cancelled
SUMMARY:c
STATUS:CANCELLED
DTSTART:20261201T040000Z
DTEND:20261201T050000Z
END:VEVENT
BEGIN:VEVENT
UID:free
SUMMARY:f
TRANSP:TRANSPARENT
DTSTART:20261201T040000Z
DTEND:20261201T050000Z
END:VEVENT
BEGIN:VEVENT
UID:allday
SUMMARY:a
DTSTART;VALUE=DATE:20261201
DTEND;VALUE=DATE:20261202
END:VEVENT
BEGIN:VEVENT
UID:tentative
SUMMARY:t
DTSTART:20261201T040000Z
DTEND:20261201T050000Z
ORGANIZER:mailto:boss@example.com
ATTENDEE;PARTSTAT=TENTATIVE:mailto:me@example.com
END:VEVENT
BEGIN:VEVENT
UID:outlook-free
SUMMARY:o
X-MICROSOFT-CDO-BUSYSTATUS:FREE
DTSTART:20261201T040000Z
DTEND:20261201T050000Z
END:VEVENT
""")
        events, _ = read(text)
        by_uid = {e["uid"]: e for e in events}
        self.assertEqual(by_uid["declined"]["my_partstat"], "DECLINED")
        self.assertEqual(by_uid["cancelled"]["status"], "CANCELLED")
        self.assertEqual(by_uid["free"]["transp"], "TRANSPARENT")
        self.assertTrue(by_uid["allday"]["all_day"])
        self.assertEqual(by_uid["tentative"]["my_partstat"], "TENTATIVE")
        self.assertEqual(by_uid["outlook-free"]["busy"], "FREE")

    def test_cancelled_single_instance_override(self):
        text = cal(STANDUP + "\nBEGIN:VEVENT\nUID:standup-1\nRECURRENCE-ID;TZID=India Standard Time:20261210T100000\n"
                   "STATUS:CANCELLED\nSUMMARY:Team standup\nDTSTART;TZID=India Standard Time:20261210T100000\n"
                   "DTEND;TZID=India Standard Time:20261210T101500\nEND:VEVENT")
        events, _ = read(text)
        cancelled = [e for e in events if e["status"] == "CANCELLED"]
        self.assertEqual([e["key"] for e in cancelled], ["standup-1/20261210T043000Z"])

    def test_google_calendar_owner_from_calname(self):
        text = cal("BEGIN:VEVENT\nUID:g\nSUMMARY:x\nDTSTART:20261201T040000Z\nDTEND:20261201T050000Z\n"
                   "ATTENDEE;PARTSTAT=DECLINED:mailto:owner@example.com\nEND:VEVENT", "X-WR-CALNAME:owner@example.com\r\n")
        events, _, owner = ics.read_events(text, IST, WINDOW[0], WINDOW[1], ())
        self.assertEqual(owner, "owner@example.com")
        self.assertEqual(events[0]["my_partstat"], "DECLINED")

    def test_unknown_timezone_is_reported_not_dropped(self):
        text = cal("BEGIN:VEVENT\nUID:z\nSUMMARY:Mystery\nDTSTART;TZID=Nowhere/Land:20261201T100000\nDTEND;TZID=Nowhere/Land:20261201T110000\nEND:VEVENT")
        events, problems = read(text)
        self.assertEqual(events, [])
        self.assertEqual(problems[0]["title"], "Mystery")
        self.assertIn("Nowhere/Land", problems[0]["reason"])

    def test_unsupported_rule_is_reported(self):
        text = cal("BEGIN:VEVENT\nUID:h\nSUMMARY:Hourly\nDTSTART:20261201T040000Z\nDTEND:20261201T041000Z\nRRULE:FREQ=HOURLY\nEND:VEVENT")
        events, problems = read(text)
        self.assertEqual(events, [])
        self.assertIn("not supported", problems[0]["reason"])

    def test_not_a_calendar(self):
        with self.assertRaises(ics.IcsError):
            ics.read_events("hello", IST, WINDOW[0], WINDOW[1])


class Recurrence(unittest.TestCase):
    END = datetime(2028, 1, 1, tzinfo=UTC)

    def starts(self, dtstart, rule, **kw):
        return [d.strftime("%Y-%m-%d") for d in ics.expand(dtstart, ics.parse_rrule(rule), self.END, **kw)]

    def test_daily_interval(self):
        start = datetime(2026, 12, 1, 9, tzinfo=UTC)
        self.assertEqual(self.starts(start, "FREQ=DAILY;INTERVAL=2;COUNT=3"), ["2026-12-01", "2026-12-03", "2026-12-05"])

    def test_weekly_interval_byday_until(self):
        start = datetime(2026, 12, 7, 9, tzinfo=UTC)  # Monday
        self.assertEqual(self.starts(start, "FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,WE;UNTIL=20261224T000000Z"),
                         ["2026-12-07", "2026-12-09", "2026-12-21", "2026-12-23"])

    def test_monthly_nth_weekday_until(self):
        start = datetime(2027, 1, 12, 15, tzinfo=UTC)
        self.assertEqual(self.starts(start, "FREQ=MONTHLY;BYDAY=2TU;UNTIL=20270301T000000Z"), ["2027-01-12", "2027-02-09"])

    def test_monthly_last_friday(self):
        start = datetime(2026, 10, 30, 15, tzinfo=UTC)
        self.assertEqual(self.starts(start, "FREQ=MONTHLY;BYDAY=-1FR;COUNT=3"), ["2026-10-30", "2026-11-27", "2026-12-25"])

    def test_monthly_bymonthday_interval(self):
        start = datetime(2026, 1, 15, 8, tzinfo=UTC)
        self.assertEqual(self.starts(start, "FREQ=MONTHLY;INTERVAL=2;BYMONTHDAY=15;COUNT=3"),
                         ["2026-01-15", "2026-03-15", "2026-05-15"])

    def test_monthly_31st_skips_short_months(self):
        start = datetime(2027, 1, 31, 8, tzinfo=UTC)
        self.assertEqual(self.starts(start, "FREQ=MONTHLY;COUNT=3"), ["2027-01-31", "2027-03-31", "2027-05-31"])

    def test_last_weekday_with_bysetpos(self):
        start = datetime(2026, 12, 31, 8, tzinfo=UTC)
        self.assertEqual(self.starts(start, "FREQ=MONTHLY;BYDAY=MO,TU,WE,TH,FR;BYSETPOS=-1;COUNT=2"),
                         ["2026-12-31", "2027-01-29"])

    def test_yearly(self):
        start = datetime(2026, 3, 15, 8, tzinfo=UTC)
        self.assertEqual(self.starts(start, "FREQ=YEARLY;COUNT=2"), ["2026-03-15", "2027-03-15"])

    def test_wall_clock_kept_across_dst(self):
        ny = tz.resolve_user_timezone("America/New_York")
        start = datetime(2026, 3, 2, 9, tzinfo=ny)
        got = [d.astimezone(UTC).hour for d in ics.expand(start, ics.parse_rrule("FREQ=WEEKLY;COUNT=3"), self.END)]
        self.assertEqual(got, [14, 13, 13])

    def test_exdate_and_rdate(self):
        start = datetime(2026, 12, 1, 9, tzinfo=UTC)
        got = ics.expand(start, ics.parse_rrule("FREQ=DAILY;COUNT=3"), self.END,
                         extra_dates=[datetime(2026, 12, 10, 9, tzinfo=UTC)],
                         exdates=[datetime(2026, 12, 2, 9, tzinfo=UTC)])
        self.assertEqual([d.day for d in got], [1, 3, 10])


class ZoneFallbacks(unittest.TestCase):
    def setUp(self):
        os.environ["DAYFLOW_DISABLE_ZONEINFO"] = "1"

    def tearDown(self):
        os.environ.pop("DAYFLOW_DISABLE_ZONEINFO", None)

    def test_vtimezone_definition_used_without_zone_data(self):
        vtz = """BEGIN:VTIMEZONE
TZID:Custom Pacific
BEGIN:STANDARD
DTSTART:16010101T020000
TZOFFSETFROM:-0700
TZOFFSETTO:-0800
RRULE:FREQ=YEARLY;BYDAY=1SU;BYMONTH=11
END:STANDARD
BEGIN:DAYLIGHT
DTSTART:16010101T020000
TZOFFSETFROM:-0800
TZOFFSETTO:-0700
RRULE:FREQ=YEARLY;BYDAY=2SU;BYMONTH=3
END:DAYLIGHT
END:VTIMEZONE
"""
        text = cal("BEGIN:VEVENT\nUID:w\nSUMMARY:x\nDTSTART;TZID=Custom Pacific:20260715T090000\nDTEND;TZID=Custom Pacific:20260715T100000\nEND:VEVENT\n"
                   "BEGIN:VEVENT\nUID:j\nSUMMARY:y\nDTSTART;TZID=Custom Pacific:20261215T090000\nDTEND;TZID=Custom Pacific:20261215T100000\nEND:VEVENT",
                   vtz.replace("\n", "\r\n"))
        events, problems, _ = ics.read_events(text, IST, datetime(2026, 1, 1, tzinfo=UTC), WINDOW[1])
        by_uid = {e["uid"]: e["start"] for e in events}
        self.assertEqual(problems, [])
        self.assertEqual(by_uid["w"].hour, 16)  # PDT, UTC-7
        self.assertEqual(by_uid["j"].hour, 17)  # PST, UTC-8

    @unittest.skipUnless(sys.platform == "win32", "Windows registry only exists on Windows")
    def test_windows_tzid_from_registry_without_zone_data(self):
        events, problems = read(cal(STANDUP))
        self.assertEqual(problems, [])
        self.assertEqual(events[0]["start"], datetime(2026, 12, 1, 4, 30, tzinfo=UTC))
        ny = tz.resolve_ics_tzid("Eastern Standard Time")
        self.assertEqual(datetime(2026, 7, 1, 12, tzinfo=ny).utcoffset(), timedelta(hours=-4))
        self.assertEqual(datetime(2026, 1, 1, 12, tzinfo=ny).utcoffset(), timedelta(hours=-5))
        self.assertEqual(datetime(2026, 7, 1, 12, tzinfo=UTC).astimezone(ny).hour, 8)

    @unittest.skipUnless(sys.platform == "win32", "Windows registry only exists on Windows")
    def test_user_iana_zone_from_registry(self):
        kolkata = tz.resolve_user_timezone("Asia/Kolkata")
        self.assertEqual(datetime(2026, 7, 1, tzinfo=kolkata).utcoffset(), timedelta(hours=5, minutes=30))

    def test_clear_message_when_nothing_resolves(self):
        from dayflow_lib.errors import DayFlowError
        with self.assertRaises(DayFlowError) as ctx:
            tz.resolve_user_timezone("Nowhere/Land")
        self.assertIn("utc_offset_fallback", ctx.exception.hint)

    def test_offset_fallback_warns(self):
        warnings = []
        zone = tz.resolve_user_timezone("Nowhere/Land", 330, warnings)
        self.assertEqual(datetime(2026, 7, 1, tzinfo=zone).utcoffset(), timedelta(minutes=330))
        self.assertTrue(warnings)

    def test_outlook_offset_label_without_vtimezone(self):
        zone = tz.resolve_ics_tzid("(UTC+05:30) Chennai, Kolkata, Mumbai, New Delhi")
        if sys.platform != "win32":
            self.assertEqual(datetime(2026, 7, 1, tzinfo=zone).utcoffset(), timedelta(minutes=330))
        else:
            self.assertIsNotNone(zone)


class WindowsNames(unittest.TestCase):
    def test_mapping_covers_outlook_defaults(self):
        for name in ("India Standard Time", "Pacific Standard Time", "W. Europe Standard Time",
                     "GMT Standard Time", "AUS Eastern Standard Time", "China Standard Time"):
            zone = tz.resolve_ics_tzid(name)
            self.assertIsNotNone(zone, name)


if __name__ == "__main__":
    unittest.main()
