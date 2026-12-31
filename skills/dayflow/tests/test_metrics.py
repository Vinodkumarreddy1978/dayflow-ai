"""Every report figure against numbers computed by hand from tests/fixtures.py.

Week Mon 14 - Sun 20 Dec 2026 (Asia/Kolkata), per Local Day, sleep split at midnight:
  Mon 390 sleep-in + Office 240 + Meetings 90 + Social 40 + Reading 45 + 60 sleep-out = 865
  Tue 390 + Office 210 + Social 20 + Gym 60 + Reading 30 + 60                       = 770
  Wed 390 + Office 210 + Meetings 120 + Social 60                                   = 780
  Thu nothing                                                                        =   0
  Fri Office 120 + Office (auto-closed) 360 + Gaming 120 + 60                        = 660
  Sat 390 + Family 180 + Social 25 + Gaming 60 + 60                                  = 715
  Sun 390 + Gym 45 + Reading 60 + Family 120 + Social 20 (running to 20:30)         = 635
  Total 4425 = 73h 45m; distracted 40+20+60+25+20 = 165; 6 recorded days; 4425/6 = 737.5 -> 738.
Previous week 7-13 Dec: 5 weekdays x (390+60+480+45) + 2 weekend days x (390+60+240+45) = 6345.
"""

import unittest

import fixtures
from dayflow_lib import metrics
from helpers import IST


def report(period="week", **kw):
    return metrics.build_report(fixtures.data_file(), IST, fixtures.NOW, period, **kw)


class WeekReport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = report()

    def test_period(self):
        p = self.r["period"]
        self.assertEqual((p["start"], p["end"], p["days"]), ("2026-12-14", "2026-12-20", 7))

    def test_daily_totals_split_at_midnight(self):
        self.assertEqual([d["minutes"] for d in self.r["byDay"]], [865, 770, 780, 0, 660, 715, 635])

    def test_totals(self):
        t = self.r["totals"]
        self.assertEqual(t["recordedMinutes"], 4425)
        self.assertEqual(t["recordedHm"], "73h 45m")
        self.assertEqual(t["distractedMinutes"], 165)
        self.assertEqual(t["distractedSharePct"], 3.7)
        self.assertEqual(t["daysWithData"], 6)
        self.assertEqual(t["averageMinutesPerRecordedDay"], 738)
        self.assertEqual(t["momentCount"], 30)   # app definition: per-day counts summed
        self.assertEqual(t["distinctEntries"], 26)  # 4 sleeps cross midnight inside the week
        self.assertEqual(t["autoClosedEntries"], 1)

    def test_groups_and_shares(self):
        got = {g["name"]: (g["minutes"], g["momentCount"]) for g in self.r["byGroup"]}
        self.assertEqual(got, {
            "Health": (2295, 7), "Work": (1350, 7), "Personal": (300, 2),
            "Entertainment": (180, 2), "Distracted Time": (165, 5), "Learning": (135, 3),
        })
        self.assertEqual(self.r["byGroup"][0]["sharePct"], 51.9)

    def test_categories(self):
        got = {c["name"]: c["minutes"] for c in self.r["topCategories"]}
        self.assertEqual(got["Sleep"], 2190)
        self.assertEqual(got["Office"], 1140)
        self.assertEqual(got["Meetings"], 210)

    def test_productivity_scores(self):
        # Mon: raw = 330*.8 + 450*.9 + 45*1 - 40*.8 = 682, positive minutes 825 -> 50+50*682/825 = 91.3 -> 91
        self.assertEqual([d["productivityScore"] for d in self.r["byDay"]], [91, 93, 89, None, 91, 85, 88])
        self.assertEqual(self.r["productivity"]["averageDailyScore"], 89.5)

    def test_comparison(self):
        c = self.r["comparison"]
        self.assertEqual(c["previousPeriodMinutes"], 6345)
        self.assertEqual(c["changePct"], -30.3)

    def test_goals_and_streaks(self):
        goals = {g["target"]: g for g in self.r["goals"]}
        self.assertNotIn("Gaming", goals)  # inactive
        social = goals["Social Media"]
        # 20 Dec (today) 20m ok, 19th 25m ok, 18th 0m with records ok, 17th nothing recorded -> breaks.
        self.assertEqual(social["streak"], {"current": 3, "longest": 3})
        # Met (the app's "Met" badge rule): 15, 17 (zero minutes), 18, 19, 20. Streak days exclude
        # the 17th, which had no records at all.
        self.assertEqual(social["inSelectedPeriod"]["daysMet"], 5)
        self.assertEqual(social["inSelectedPeriod"]["daysMetWithRecords"], 4)
        learning = goals["Learning"]
        self.assertEqual(learning["streak"], {"current": 1, "longest": 2})
        work = goals["Work"]
        self.assertIsNone(work["streak"])
        self.assertEqual(work["currentPeriod"]["achievedMinutes"], 1350)
        self.assertTrue(work["currentPeriod"]["met"])

    def test_insights_match_the_app(self):
        titles = [i["title"] for i in self.r["insights"]]
        self.assertEqual(titles, [
            "Health took the largest share",
            "Distraction stayed at 4%",
            "3 heavy days in a row",
            "You recorded 6 of 7 days",
            "You recorded 30% less than last period",
        ])
        self.assertEqual(self.r["insights"][0]["detail"], "38h 15m of your 73h 45m recorded, across 7 activities.")
        self.assertEqual(self.r["insights"][1]["detail"], "About 28m on an average recorded day.")
        self.assertEqual(self.r["appRecommendations"],
                         ["Plan one genuinely lighter day this week rather than waiting for one to happen."])

    def test_hour_of_day(self):
        hours = {h["hour"]: h["minutes"] for h in self.r["byHourOfDay"]}
        self.assertEqual(hours[9], 150)  # Mon 60 + Tue 60 + Wed 30
        self.assertEqual(sum(hours.values()), 4425)

    def test_weekdays_start_on_monday(self):
        self.assertEqual(self.r["byWeekday"][0]["weekday"], "Monday")
        self.assertEqual(self.r["byWeekday"][3]["daysWithData"], 0)


class OtherPeriods(unittest.TestCase):
    def test_month_is_cut_at_today(self):
        r = report("month")
        # 1 Dec 585 + 2-4 Dec 975*3 + 5-6 Dec 735*2 + previous week 6345 + this week 4425
        self.assertEqual(r["totals"]["recordedMinutes"], 15750)
        self.assertEqual(r["period"]["end"], "2026-12-20")
        self.assertTrue(r["period"]["cutAtToday"])
        self.assertEqual(r["totals"]["daysWithData"], 19)
        self.assertEqual(r["totals"]["distractedMinutes"], 750)
        self.assertIn("15 heavy days in a row", [i["title"] for i in r["insights"]])

    def test_all_starts_at_file_creation(self):
        r = report("all")
        self.assertEqual(r["period"]["start"], "2026-12-01")
        self.assertEqual(r["totals"]["recordedMinutes"], 15750)
        self.assertIsNone(r["comparison"])
        self.assertIn("You recorded 19 of 20 days", [i["title"] for i in r["insights"]])

    def test_single_day(self):
        r = report("day", anchor_text="2026-12-14")
        self.assertEqual(r["totals"]["recordedMinutes"], 865)
        self.assertEqual(r["comparison"]["previousPeriodMinutes"], 735)

    def test_custom_range(self):
        r = report(from_text="2026-12-14", to_text="2026-12-16")
        self.assertEqual(r["totals"]["recordedMinutes"], 865 + 770 + 780)

    def test_week_start_sunday(self):
        data = fixtures.data_file()
        data["settings"]["week_starts_on"] = "sunday"
        r = metrics.build_report(data, IST, fixtures.NOW, "week")
        self.assertEqual((r["period"]["start"], r["period"]["end"]), ("2026-12-20", "2026-12-20"))

    def test_empty_file(self):
        from helpers import fresh
        r = metrics.build_report(fresh(), IST, fixtures.NOW, "week")
        self.assertEqual(r["totals"]["recordedMinutes"], 0)
        self.assertTrue(r["appSummary"].startswith("Nothing was recorded"))


class Formatting(unittest.TestCase):
    def test_hours_formatter_matches_app(self):
        self.assertEqual(metrics.hm(0), "0m")
        self.assertEqual(metrics.hm(45), "45m")
        self.assertEqual(metrics.hm(120), "2h")
        self.assertEqual(metrics.hm(27.5), "28m")
        self.assertEqual(metrics.hm(4425), "73h 45m")


if __name__ == "__main__":
    unittest.main()
