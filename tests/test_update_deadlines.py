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



class ProjectionTest(unittest.TestCase):
    """확정된 회차와 격년 학회의 투영 규칙."""
    import datetime as _dt
    LO, HI = _dt.date(2027, 11, 1), _dt.date(2029, 2, 1)

    def run_years(self, seed, overrides):
        return [(i["edition"], i["date"], i.get("status")) for i in
                ud.roll(ud.apply_overrides(seed, overrides), self.LO, self.HI)]

    def test_override_of_a_past_year_does_not_bring_the_old_estimate_back(self):
        ovs = [item("X", 2027, "논문", "2027-03-31"), item("X", 2028, "논문", "2028-03-10")]
        for seed in ([], [item("X", 2028, "논문", "2028-03-31")]):
            with self.subTest(seed=seed):
                self.assertEqual(self.run_years(seed, ovs), [("2028", "2028-03-10", "confirmed")])

    def test_last_years_date_still_in_the_window_is_kept(self):
        ovs = [item("X", 2028, "논문", "2027-12-01"), item("X", 2029, "논문", "2028-11-20")]
        self.assertEqual(self.run_years([], ovs), [("2028", "2027-12-01", "confirmed"), ("2029", "2028-11-20", "confirmed")])

    def test_only_the_confirmed_round_is_replaced(self):
        seed = [item("R", 2027, "논문", "2027-01-15"), item("R", 2027, "논문", "2027-04-15")]
        ovs = [item("R", 2028, "논문", "2028-01-20", replaces="2028-01-15")]
        rolled = ud.roll([dict(i) for i in seed], self.LO, self.HI)
        self.assertEqual(self.run_years(seed + rolled, ovs),
                         [("2028", "2028-01-20", "confirmed"), ("2028", "2028-04-15", None), ("2029", "2029-01-20", None)])

    def test_official_but_tentative_date_stays_an_estimate(self):
        seed = [item("T", 2028, "논문", "2028-03-31")]
        ov = item("T", 2028, "논문", "2028-03-10", tentative=True)
        self.assertEqual(self.run_years(seed, [ov]), [("2028", "2028-03-10", None)])

    def test_biennial_conference_skips_a_year(self):
        ov = item("B", 2026, "논문", "2026-03-05", every=2)
        self.assertEqual(self.run_years([], [ov]), [("2028", "2028-03-05", None)])
        # 굴린 결과를 저장했다가 다시 굴려도 매년으로 바뀌지 않는다
        once = ud.roll(ud.apply_overrides([], [ov]), self.LO, self.HI)
        later = ud.roll(ud.apply_overrides(once, [ov]), self._dt.date(2028, 11, 1), self._dt.date(2030, 4, 1))
        self.assertEqual([(i["edition"], i["date"]) for i in later], [("2030", "2030-03-05")])


class CorrectionTest(unittest.TestCase):
    """이미 반영된 정정을 다시 고치거나 지웠을 때 옛 날짜가 남지 않는다 (저장 → 다음 주 재실행까지)."""
    import datetime as _dt
    LO, HI = _dt.date(2026, 11, 1), _dt.date(2028, 3, 1)

    def run_twice(self, seed, overrides):
        once = ud.roll(ud.apply_overrides(seed, overrides, self.LO.isoformat()), self.LO, self.HI)
        twice = ud.roll(ud.apply_overrides(once, overrides, self.LO.isoformat()), self.LO, self.HI)
        self.assertEqual(once, twice)
        return once

    def dates(self, items):
        return [(i["edition"], i["date"], i.get("status") == "confirmed") for i in items]

    def test_editing_an_applied_override(self):
        first = [item("C", 2027, "논문", "2027-01-15", replaces="2027-01-12", note="1차"),
                 item("C", 2027, "논문", "2027-04-19", note="2차")]
        stored = self.run_twice([item("C", 2027, "논문", "2027-01-12")], first)
        edited = [dict(first[0], date="2027-01-20"), first[1]]
        self.assertEqual(self.dates(self.run_twice(stored, edited)),
                         [("2027", "2027-01-20", True), ("2027", "2027-04-19", True), ("2028", "2028-01-20", False)])

    def test_deleting_an_override_makes_it_an_estimate_again(self):
        stored = self.run_twice([item("C", 2027, "논문", "2027-01-12")], [item("C", 2027, "논문", "2027-01-20")])
        self.assertEqual(self.dates(self.run_twice(stored, []))[0], ("2027", "2027-01-20", False))
        # 지난 회차의 확정일이 있으면 그 날짜에서 다시 추정한다
        past = [item("C", 2026, "논문", "2026-01-10")]
        stored = self.run_twice([], past + [item("C", 2027, "논문", "2027-01-20")])
        self.assertEqual(self.dates(self.run_twice(stored, past)),
                         [("2027", "2027-01-10", False), ("2028", "2028-01-10", False)])

    def test_confirming_a_tentative_date(self):
        tentative = item("T", 2027, "논문", "2027-03-15", tentative=True)
        stored = self.run_twice([], [tentative])
        for extra in ({}, {"replaces": "2027-03-15"}):
            for date in ("2027-03-15", "2027-03-17"):
                with self.subTest(date=date, **extra):
                    got = self.run_twice(stored, [tentative, item("T", 2027, "논문", date, **extra)])
                    self.assertEqual(self.dates(got), [("2027", date, True)])

    def test_tentative_round_is_not_taken_for_another_confirmed_round(self):
        ovs = [item("T", 2027, "논문", "2027-01-15"), item("T", 2027, "논문", "2027-04-15", tentative=True)]
        self.assertEqual(self.dates(self.run_twice([], ovs))[:2], [("2027", "2027-01-15", True), ("2027", "2027-04-15", False)])

    def test_tentative_date_replaces_last_years_projection(self):
        ovs = [item("T", 2026, "논문", "2026-01-22"), item("T", 2027, "논문", "2027-01-28", tentative=True)]
        self.assertEqual(self.dates(self.run_twice([], ovs)), [("2027", "2027-01-28", False), ("2028", "2028-01-28", False)])

    def test_stored_estimate_and_older_override_do_not_leave_a_duplicate(self):
        seed = [item("I", 2027, "논문", "2027-01-22"), item("I", 2028, "논문", "2028-01-22")]
        ovs = [item("I", 2026, "논문", "2026-01-22"), item("I", 2028, "논문", "2028-01-25")]
        self.assertEqual(self.dates(self.run_twice(seed, ovs)), [("2027", "2027-01-22", False), ("2028", "2028-01-25", True)])

    def test_override_that_left_the_calendar_does_not_touch_other_rounds(self):
        seed = [item("R", 2027, "논문", "2027-02-15"), item("R", 2027, "논문", "2027-05-15")]
        got = self.run_twice(seed, [item("R", 2027, "논문", "2026-10-01")])
        self.assertEqual([d for e, d, _ in self.dates(got) if e == "2027"], ["2027-02-15", "2027-05-15"])

    def test_change_list_drops_dates_corrected_again(self):
        today = self._dt.date(2027, 1, 14)
        old = [{"on": "2027-01-12", "type": "moved", "abbr": "I", "edition": "2027", "kind": "논문",
                "date": "2027-03-20", "from": "2027-03-01"}]
        now = [item("I", 2027, "논문", "2027-03-27", status="confirmed")]
        found = ud.find_changes([item("I", 2027, "논문", "2027-03-20", status="confirmed")], now, today)
        self.assertEqual([c["date"] for c in ud.merge_changes(old, found, today, now)], ["2027-03-27"])

    def test_round_that_only_left_the_calendar_is_not_reported_as_moved(self):
        old = [item("U", 2027, "논문", "2027-02-01"), item("U", 2027, "논문", "2027-05-01")]
        new = [item("U", 2027, "논문", "2027-05-08", status="confirmed")]
        self.assertEqual(ud.find_changes(old, new, self._dt.date(2027, 4, 5), "2027-02-04")[0]["from"], "2027-05-01")


class ChangesTest(unittest.TestCase):
    import datetime as _dt
    TODAY = _dt.date(2027, 1, 4)

    def find(self, old, new):
        return [(c["type"], c["abbr"], c.get("from"), c["date"]) for c in ud.find_changes(old, new, self.TODAY)]

    def test_moved_confirmed_and_new(self):
        old = [item("M", 2027, "논문", "2027-06-04"), item("C", 2027, "논문", "2027-05-01")]
        new = [item("M", 2027, "논문", "2027-03-10", status="confirmed"),
               item("C", 2027, "논문", "2027-05-01", status="confirmed"),
               item("N", 2027, "초록", "2027-03-04", status="confirmed")]
        self.assertEqual(self.find(old, new), [("moved", "M", "2027-06-04", "2027-03-10"),
                                               ("confirmed", "C", None, "2027-05-01"),
                                               ("new", "N", None, "2027-03-04")])

    def test_window_moving_forward_is_not_a_change(self):
        old = [item("X", 2026, "논문", "2026-11-01", status="confirmed"), item("Y", 2027, "논문", "2027-05-01", status="confirmed")]
        new = [item("Y", 2027, "논문", "2027-05-01", status="confirmed"), item("Y", 2028, "논문", "2028-05-01")]
        self.assertEqual(self.find(old, new), [])

    def test_rounds_of_one_edition_are_compared_one_by_one(self):
        old = [item("R", 2027, "논문", "2027-01-12"), item("R", 2027, "논문", "2027-05-01")]
        new = [item("R", 2027, "논문", "2027-01-15", status="confirmed"), item("R", 2027, "논문", "2027-05-01")]
        self.assertEqual(self.find(old, new), [("moved", "R", "2027-01-12", "2027-01-15")])

    def test_unreadable_previous_file_reports_nothing(self):
        self.assertEqual(self.find([], [item("N", 2027, "논문", "2027-03-04", status="confirmed")]), [])

    def test_old_and_repeated_changes_are_dropped(self):
        def c(on, date):
            return {"on": on, "type": "confirmed", "abbr": "X", "edition": "2027", "kind": "논문", "date": date}
        kept = [c("2026-09-01", "2027-01-01"), c("2026-12-31", "2027-02-01")]
        out = ud.merge_changes(kept, [c("2027-01-04", "2027-02-01"), c("2027-01-04", "2027-03-01")], self.TODAY)
        self.assertEqual([(x["on"], x["date"]) for x in out], [("2027-01-04", "2027-02-01"), ("2027-01-04", "2027-03-01")])


if __name__ == "__main__":
    unittest.main()
