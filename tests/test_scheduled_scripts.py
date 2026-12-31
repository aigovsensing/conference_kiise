"""GitHub Actions 가 예약 실행하는 스크립트를 저장소 사본에서 실제로 돌려 본다(네트워크·메일 없음).

날짜를 앞으로 옮겨 가며 실행해, 지금은 멀쩡해도 몇 달 뒤 예약 실행에서 깨지는 문제를 미리 잡는다.
"""
import datetime as dt
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
# 저장소 데이터는 매주 앞으로 굴러가므로 날짜는 모두 실행일 기준으로 잡는다. (TEST_TODAY: 미래에 돌려 보기)
TODAY = dt.date.fromisoformat(os.environ.get("TEST_TODAY") or dt.date.today().isoformat())
# 오늘 날짜를 FAKE_TODAY 로 바꾸고, 네트워크를 막은 채 스크립트를 실행한다.
RUNNER = """
import datetime, json, os, runpy, sys, time, urllib.request, urllib.error
real = datetime.date
class Day(real):
    @classmethod
    def today(cls):
        return real.fromisoformat(os.environ["FAKE_TODAY"])
datetime.date = Day
time.sleep = lambda s: None
pages = json.loads(os.environ.get("FAKE_PAGES", "{}"))
class Reply:
    def __init__(self, text): self.text = text.encode()
    def read(self, *a): return self.text
    def __enter__(self): return self
    def __exit__(self, *a): return False
def urlopen(req, timeout=None):
    url = req.full_url
    for part, text in pages.items():
        if part in url:
            return Reply(text)
    raise urllib.error.URLError("no network in tests")
urllib.request.urlopen = urlopen
sys.argv = sys.argv[1:]
sys.path.insert(0, os.path.dirname(sys.argv[0]))
runpy.run_path(sys.argv[0], run_name="__main__")
"""


class ScheduledRunTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = pathlib.Path(tmp.name)
        for name in ("data", "docs", "scripts"):
            shutil.copytree(ROOT / name, self.repo / name, ignore=shutil.ignore_patterns("__pycache__"))

    def run_script(self, name, *args, today=TODAY, pages=None, ok=True, **env):
        r = subprocess.run([sys.executable, "-c", RUNNER, str(self.repo / "scripts" / name), *map(str, args)],
                           env={**os.environ, "FAKE_TODAY": str(today), "FAKE_PAGES": json.dumps(pages or {}),
                                "PYTHONDONTWRITEBYTECODE": "1", **env},
                           cwd=self.repo, capture_output=True, text=True, timeout=60)
        if ok:
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def read(self, rel):
        return (self.repo / rel).read_text(encoding="utf-8")

    def json(self, rel):
        return json.loads(self.read(rel))

    def test_deadline_roll_stays_valid_for_the_next_two_years(self):
        leap = dt.date(TODAY.year + (4 - TODAY.year % 4), 2, 29)
        for today in (TODAY, *(TODAY + dt.timedelta(days=d) for d in (7, 60, 200, 366, 730)), leap):
            with self.subTest(today=today):
                self.run_script("update_deadlines.py", today=today)
                self.run_script("validate_site.py", "--strict", today=today)
                once = self.read("docs/assets/deadlines.js")
                self.run_script("update_deadlines.py", today=today)
                self.assertEqual(once, self.read("docs/assets/deadlines.js"), "두 번 실행하면 결과가 달라진다")

    def test_feed_problem_never_holds_back_the_deadlines(self):
        (self.repo / "scripts" / "build_feeds.js").write_text("throw new Error('broken')", encoding="utf-8")
        later = TODAY + dt.timedelta(days=60)
        r = self.run_script("update_deadlines.py", today=later)
        self.assertIn("::warning::docs/ics/*.ics were not updated", r.stdout)
        self.assertIn(f'"updated": "{later}"', self.read("docs/assets/deadlines.js"))
        self.assertIn("::warning::docs/ics", self.run_script("validate_site.py", today=later).stdout)
        self.assertEqual(self.run_script("validate_site.py", "--strict", today=later, ok=False).returncode, 1)

    def test_override_shows_up_as_a_recent_change(self):
        self.run_script("update_deadlines.py")
        est = next(i for i in self.json("data/deadlines.json")["items"]
                   if i.get("status") != "confirmed" and i["date"] > str(TODAY + dt.timedelta(days=30)))
        moved = str(dt.date.fromisoformat(est["date"]) - dt.timedelta(days=3))
        path = self.repo / "data/deadline_overrides.json"
        ov = json.loads(path.read_text(encoding="utf-8"))
        ov["items"].append({"abbr": est["abbr"], "edition": est["edition"], "kind": est["kind"],
                            "date": moved, "replaces": est["date"]})
        path.write_text(json.dumps(ov), encoding="utf-8")
        self.run_script("update_deadlines.py")
        top = [c for c in self.json("data/deadlines.json")["changes"] if c["abbr"] == est["abbr"] and c["date"] == moved]
        self.assertEqual([(c["on"], c["type"], c["from"]) for c in top], [(str(TODAY), "moved", est["date"])])
        self.assertIn(moved, self.read("docs/ics/all-confirmed.ics").replace("\n ", ""))

    def test_age_check_notices_a_stopped_update(self):
        self.run_script("update_deadlines.py")
        late = TODAY + dt.timedelta(days=11)
        r = self.run_script("validate_site.py", "--max-age", today=late, ok=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("docs/assets/deadlines.js: last updated", r.stdout)

    def test_monthly_korea_check_with_an_undated_candidate(self):
        d = self.json("data/korea_conferences.json")
        n = len(d["items"])
        later = max(TODAY.year, *(i["year"] for i in d["items"])) + 2
        d["items"].append({"abbr": "ICML", "edition": str(later), "year": later, "country": "JP", "name": "x", "city": "도쿄",
                           "cityEn": "Tokyo", "venue": "", "start": "", "end": "", "deadlines": [],
                           "site": f"https://icml.cc/Conferences/{later}", "needsReview": True})
        (self.repo / "data/korea_conferences.json").write_text(json.dumps(d), encoding="utf-8")
        body = self.repo / "body.md"
        self.run_script("check_korea.py", "--issue-body", body, today=dt.date(later - 1, 12, 1))
        after = self.json("data/korea_conferences.json")
        self.assertIn("ICML", [i["abbr"] for i in after["items"] if i["edition"] == str(later)])   # 보관 처리되지 않는다
        self.assertEqual(len(after["items"]) + len(after["past"]), n + 1 + len(d.get("past", [])))
        self.assertIn("일정 미정", body.read_text(encoding="utf-8"))
        self.run_script("validate_site.py", today=dt.date(later - 1, 12, 1))

    def test_weekly_korea_scan_proposes_a_candidate_once(self):
        y = str(TODAY.year + 1)
        d = self.json("data/korea_conferences.json")                # 이미 등록됐거나 제안된 적이 없는 상태로 시작
        d["items"] = [i for i in d["items"] if (i["abbr"], i["edition"]) != ("ICML", y)]
        before = json.dumps(d, ensure_ascii=False)
        (self.repo / "data/korea_conferences.json").write_text(before, encoding="utf-8")
        (self.repo / "data/korea_scan_state.json").write_text('{"reported": []}', encoding="utf-8")
        page = {f"icml.cc/Conferences/{y}": f"<h1>ICML {y}</h1><p>COEX, Seoul, July 10 - 15, {y}</p>"}
        body = self.repo / "pr.md"
        self.run_script("scan_korea.py", "--propose", "--pr-body", body, pages=page)
        found = [i for i in self.json("data/korea_conferences.json")["items"]
                 if (i["abbr"], i["edition"]) == ("ICML", y)]
        self.assertEqual([(i["country"], i["venue"], i["start"], i["end"]) for i in found],
                         [("KR", "COEX", f"{y}-07-10", f"{y}-07-15")])
        self.assertIn(f"ICML {y}", body.read_text(encoding="utf-8"))
        self.run_script("validate_site.py")
        body.unlink()
        (self.repo / "data/korea_conferences.json").write_text(before, encoding="utf-8")   # PR 을 머지하지 않고 닫은 경우
        self.run_script("scan_korea.py", "--propose", "--pr-body", body, pages=page)
        self.assertFalse(body.exists(), "이미 제안한 후보가 다시 제안된다")

    def test_weekly_korea_scan_survives_every_site_being_down(self):
        before = self.read("data/korea_conferences.json")
        self.run_script("scan_korea.py", "--propose", "--pr-body", self.repo / "pr.md")
        self.assertEqual(before, self.read("data/korea_conferences.json"))

    def test_precheck_and_email_dry_run(self):
        out = self.repo / "out"
        env = {"EMAIL_TO": "a@example.com", "SMTP_USER": "me@example.com"}
        self.run_script("update_deadlines.py")
        self.run_script("precheck_deadlines.py", "--force", "--now", f"{TODAY}T06:00:00+09:00", "--out-dir", out, **env)
        # 이슈 파일은 앞으로 30일 안에 예상일이 있을 때만 생기고, 생기면 셋 다 있어야 한다. due.txt 는 늘 생긴다
        self.assertIn(sorted(p.name for p in out.glob("*")),
                      (["due.txt"], ["body.md", "due.txt", "slot.txt", "title.txt"]))
        state = self.read("data/email_state.json")
        r = self.run_script("send_upcoming_email.py", "--force", "--dry-run", "--now", f"{TODAY}T07:10:00+09:00", **env)
        self.assertIn("(dry-run)", r.stdout)
        self.assertNotIn("a@example.com", r.stdout)                 # 공개 로그에 주소가 남지 않는다
        self.assertEqual(state, self.read("data/email_state.json"))

    def test_publications_keep_old_values_when_a_source_fails_or_collapses(self):
        old = {r["abbr"]: r["counts"] for r in self.json("data/publications.json")["records"]}
        groups = json.dumps({"group_by": [{"key": str(y), "count": 1} for y in range(2021, 2026)]})
        self.run_script("update_publications.py", pages={"dblp.org": "<html>are you a bot?</html>",
                                                        "api.openalex.org": groups})
        new = {r["abbr"]: r["counts"] for r in self.json("data/publications.json")["records"]}
        self.assertEqual(new["CVPR"], old["CVPR"])                  # DBLP 차단: 이전 값 유지
        self.assertEqual(max(new["AAAI"]), max(old["AAAI"]))        # OpenAlex 급감: 이전 값 유지
        self.run_script("validate_site.py")

    def test_publications_fail_loudly_when_everything_is_down(self):
        before = self.read("data/publications.json")
        self.assertNotEqual(self.run_script("update_publications.py", ok=False).returncode, 0)
        self.assertEqual(before, self.read("data/publications.json"))

    def test_validator_blocks_a_broken_update(self):
        p = self.repo / "docs/assets/deadlines.js"
        p.write_text(p.read_text(encoding="utf-8")[:2000], encoding="utf-8")
        r = self.run_script("validate_site.py", ok=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("::error::docs/assets/deadlines.js", r.stdout)


if __name__ == "__main__":
    unittest.main()
