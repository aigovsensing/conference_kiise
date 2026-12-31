"""scripts/update_deadlines.py 의 날짜 투영·수정 규칙 테스트.

실행: python3 -m unittest discover -s tests -v
"""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))

import update_deadlines as ud  # noqa: E402


def item(abbr, edition, kind, date, **extra):
    return {"abbr": abbr, "edition": str(edition), "kind": kind, "date": date, **extra}


class ShiftYearsTest(unittest.TestCase):
    def test_moves_date_and_bumps_edition(self):
        out = ud.shift_years(item("X", 2025, "논문", "2025-12-01"), 1)
        self.assertEqual(out["date"], "2026-12-01")
        self.assertEqual(out["edition"], "2026")

    def test_leap_day_falls_back_to_28_on_non_leap_year(self):
        out = ud.shift_years(item("X", 2024, "논문", "2024-02-29"), 1)
        self.assertEqual(out["date"], "2025-02-28")

    def test_projection_is_always_an_estimate(self):
        out = ud.shift_years(item("X", 2025, "논문", "2025-12-01", status="confirmed"), 1)
        self.assertNotIn("status", out)


class RollTest(unittest.TestCase):
    def test_keeps_only_items_inside_the_window_sorted_by_date(self):
        import datetime as dt
        seed = [item("B", 2025, "논문", "2025-06-10"), item("A", 2025, "논문", "2025-03-01")]
        lo, hi = dt.date(2026, 1, 1), dt.date(2026, 12, 31)
        out = ud.roll(seed, lo, hi)
        self.assertEqual([(i["abbr"], i["date"]) for i in out],
                         [("A", "2026-03-01"), ("B", "2026-06-10")])

    def test_every_n_years_steps_by_n(self):
        import datetime as dt
        seed = [item("BI", 2024, "논문", "2024-05-01", every=2)]
        out = ud.roll(seed, dt.date(2024, 1, 1), dt.date(2030, 12, 31))
        self.assertEqual([i["date"] for i in out], ["2024-05-01", "2026-05-01", "2028-05-01", "2030-05-01"])


class ApplyOverridesTest(unittest.TestCase):
    def setUp(self):
        self.seed = [
            item("X", 2025, "논문", "2025-12-01"),
            item("X", 2026, "논문", "2026-12-01"),   # 2025 의 투영값 (예상)
        ]

    def test_replaces_base_and_its_stale_projection(self):
        out = ud.apply_overrides(self.seed, [item("X", 2025, "논문", "2025-12-04")])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["date"], "2025-12-04")
        self.assertEqual(out[0]["status"], "confirmed")

    def test_is_idempotent(self):
        ov = [item("X", 2025, "논문", "2025-12-04")]
        once = ud.apply_overrides(self.seed, ov)
        twice = ud.apply_overrides(once, ov)
        self.assertEqual(once, twice)

    def test_confirmed_later_edition_is_kept(self):
        seed = [item("X", 2025, "논문", "2025-12-01"),
                item("X", 2026, "논문", "2026-12-01", status="confirmed")]
        out = ud.apply_overrides(seed, [item("X", 2025, "논문", "2025-12-04")])
        self.assertIn("2026-12-01", [i["date"] for i in out])

    def test_override_for_missing_edition_uses_latest_earlier_base(self):
        seed = [item("X", 2024, "논문", "2024-12-01", cat="misc")]
        out = ud.apply_overrides(seed, [item("X", 2025, "논문", "2025-12-04")])
        new = [i for i in out if i["edition"] == "2025"]
        self.assertEqual(len(new), 1)
        self.assertEqual(new[0].get("cat"), "misc")  # base 의 cat 을 이어받는다

    def test_deadline_time_is_carried_over(self):
        out = ud.apply_overrides(self.seed, [item("X", 2025, "논문", "2025-12-04", time="22:00", tz="UTC")])
        self.assertEqual((out[0]["time"], out[0]["tz"]), ("22:00", "UTC"))

    def test_several_rounds_need_replaces(self):
        seed = [item("X", 2025, "초록", "2025-10-01"), item("X", 2025, "초록", "2025-11-01")]
        with self.assertRaises(SystemExit):
            ud.apply_overrides(seed, [item("X", 2025, "초록", "2025-10-05")])

    def test_two_rounds_of_one_edition_keep_separate_entries(self):
        seed = [item("C", 2027, "논문", "2027-01-12"), item("C", 2028, "논문", "2028-01-12")]
        ovs = [item("C", 2027, "논문", "2027-01-15", replaces="2027-01-12", note="1차"),
               item("C", 2027, "논문", "2027-04-19", note="2차")]
        for order in (ovs, ovs[::-1]):
            once = ud.apply_overrides(seed, order)
            self.assertEqual(sorted(i["date"] for i in once), ["2027-01-15", "2027-04-19"])
            twice = ud.apply_overrides(once, order)
            key = lambda i: i["date"]
            self.assertEqual(sorted(twice, key=key), sorted(once, key=key))


class SplitOverridesTest(unittest.TestCase):
    def test_routes_misc_conferences_to_misc(self):
        kiise = [item("KIISE_ONLY", 2025, "논문", "2025-01-01")]
        misc = [item("HRI", 2025, "논문", "2025-01-01")]
        ov = [item("HRI", 2025, "논문", "2025-02-01"), item("KIISE_ONLY", 2025, "논문", "2025-02-01")]
        kiise_ov, misc_ov = ud.split_overrides(ov, kiise, misc)
        self.assertEqual([o["abbr"] for o in misc_ov], ["HRI"])
        self.assertEqual([o["abbr"] for o in kiise_ov], ["KIISE_ONLY"])


if __name__ == "__main__":
    unittest.main()
