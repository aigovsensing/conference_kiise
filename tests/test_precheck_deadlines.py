"""scripts/precheck_deadlines.py 의 예상일 점검 범위 테스트."""
import datetime as dt
import json
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))

import precheck_deadlines as pc  # noqa: E402

SLOT = dt.datetime(2027, 1, 4, 7, 0)
CFG = {"categories": ["S", "A", "M"], "schedule": {"time": "07:00"}}


def item(abbr, left, **extra):
    date = (SLOT.date() + dt.timedelta(days=left)).isoformat()
    return {"abbr": abbr, "edition": "2027", "kind": "논문", "date": date, "name": abbr, "grade": "S", **extra}


class BuildTest(unittest.TestCase):
    def build(self, *items, dday=7):
        return pc.build(list(items), SLOT, dday, CFG)

    def test_estimate_outside_the_mail_is_listed_separately(self):
        title, body = self.build(item("NEAR", 3), item("FAR", 19))
        self.assertIn("예상일 2건", title)
        near, far = body.index("이번 메일에 들어가는 예상일 (1건)"), body.index("D-8 ~ D-30 예상일 (1건)")
        self.assertTrue(near < body.index("**NEAR 2027**") < far < body.index("**FAR 2027**"))
        self.assertIn('"abbr": "FAR"', body)                 # 정정 초안에도 들어간다

    def test_issue_is_made_even_if_only_later_estimates_exist(self):
        _, body = self.build(item("SURE", 3, status="confirmed"), item("FAR", 30))
        self.assertIn("**1건** 중 **0건이 예상일**", body)
        self.assertNotIn("이번 메일에 들어가는 예상일", body)

    def test_draft_keeps_the_round_and_its_time(self):
        """그대로 붙여 넣어도 마감 시각이 23:59 AoE 로 바뀌거나 잠정일이 함께 남지 않는다."""
        it = item("SIG", 3, time="22:00", tz="UTC", note="1차 라운드")
        _, body = self.build(it)
        draft = json.loads(body.split("```json\n", 1)[1].split("```", 1)[0])
        self.assertEqual(draft, [{"abbr": "SIG", "edition": "2027", "kind": "논문", "date": it["date"],
                                  "replaces": it["date"], "time": "22:00", "tz": "UTC", "note": "1차 라운드"}])

    def test_nothing_to_check(self):
        self.assertIsNone(self.build(item("SURE", 20, status="confirmed"), item("TOO_FAR", 31)))

    def test_wider_mail_window_is_kept(self):
        _, body = self.build(item("FAR", 40), dday=45)
        self.assertIn("이번 메일에 들어가는 예상일 (1건)", body)
        self.assertNotIn("🔭", body)


if __name__ == "__main__":
    unittest.main()
