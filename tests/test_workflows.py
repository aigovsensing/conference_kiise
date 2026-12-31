"""GitHub Actions 워크플로와 .github/scripts 의 동작을 지키는 테스트.

푸시·이슈·PR 은 임시 원격 저장소와 가짜 gh 로 대신해 실제 GitHub 에는 아무것도 하지 않는다.
"""
import os
import pathlib
import re
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"
SCRIPTS = ROOT / ".github" / "scripts"

# 자동 실행 일정. 실수로 바뀌거나 빠지면 알아차릴 수 있게 여기에도 적어 둔다.
SCHEDULES = {
    "deadline-precheck.yml": ["17 0,6,12 * * *"],
    "korea-monthly-check.yml": ["0 19 1 * *"],
    "korea-scan.yml": ["0 20 * * 1"],
    "tests.yml": ["40 1 * * 3"],
    "upcoming-deadline-email.yml": ["5 * * * *"] + [f"{m} 22 * * 0" for m in (2, 8, 14, 21, 28, 36, 44, 52)]
                                   + [f"{m} 23 * * 0" for m in (7, 22, 37, 52)],
    "update-deadlines.yml": ["0 18 * * 0"],
    "update-publications.yml": ["30 18 1 * *"],
}
# 자동 갱신 결과를 커밋하는 워크플로
WRITERS = ("korea-monthly-check.yml", "korea-scan.yml", "upcoming-deadline-email.yml",
           "update-deadlines.yml", "update-publications.yml")

FAKE_GH = """#!/usr/bin/env bash
echo "$*" >> "$GH_LOG"
case "$1 $2" in
  "api "*) echo "${GH_ISSUES:-true}" ;;
  "issue list") case "$*" in *not*) echo "$GH_STALE" ;; *) echo "$GH_FOUND" ;; esac ;;
  "issue create") exit "${GH_CREATE:-0}" ;;
  "pr create") exit "${GH_PR:-0}" ;;
esac
"""


class WorkflowFileTest(unittest.TestCase):
    def test_schedules_are_unchanged(self):
        found = {p.name: re.findall(r'^\s*- cron: "([^"]+)"', p.read_text(encoding="utf-8"), re.M)
                 for p in WORKFLOWS.glob("*.yml")}
        self.assertEqual(found, SCHEDULES)

    def test_every_workflow_has_a_manual_run_and_a_time_limit(self):
        for p in WORKFLOWS.glob("*.yml"):
            text = p.read_text(encoding="utf-8")
            with self.subTest(workflow=p.name):
                self.assertIn("workflow_dispatch:", text)
                self.assertEqual(text.count("timeout-minutes:"), text.count("runs-on:"))

    def test_referenced_files_exist(self):
        for p in WORKFLOWS.glob("*.yml"):
            for ref in re.findall(r"(?:python3|bash) ((?:scripts|\.github/scripts)/[\w./-]+)", p.read_text(encoding="utf-8")):
                with self.subTest(workflow=p.name, file=ref):
                    self.assertTrue((ROOT / ref).is_file())

    def test_writers_queue_up_and_start_from_the_latest_commit(self):
        for name in WRITERS:
            text = (WORKFLOWS / name).read_text(encoding="utf-8")
            with self.subTest(workflow=name):
                self.assertIn("cancel-in-progress: false", text)
                self.assertIn("ref: ${{ github.ref_name }}", text)
                self.assertRegex(text, r"commit-push\.sh|propose-korea\.sh")
                self.assertNotRegex(text, r"\bgit push\b")
                if name != "upcoming-deadline-email.yml":       # 발송 기록은 무조건 남아야 한다
                    self.assertLess(text.index("scripts/validate_site.py"), text.rindex(".github/scripts/"))

    def test_shell_scripts_parse(self):
        for p in SCRIPTS.glob("*.sh"):
            with self.subTest(script=p.name):
                subprocess.run(["bash", "-n", str(p)], check=True)


class ShellTest(unittest.TestCase):
    """임시 원격 저장소와 가짜 gh 로 .github/scripts 를 실제로 실행한다."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = pathlib.Path(tmp.name)
        (self.tmp / "bin").mkdir()
        gh = self.tmp / "bin" / "gh"
        gh.write_text(FAKE_GH, encoding="utf-8")
        gh.chmod(0o755)
        self.log, self.summary = self.tmp / "gh.log", self.tmp / "summary.md"
        self.log.touch()
        self.env = {**{k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "GITHUB_"))},
                    "PATH": f"{self.tmp / 'bin'}:{os.environ['PATH']}", "GH_LOG": str(self.log),
                    "GITHUB_STEP_SUMMARY": str(self.summary), "GITHUB_REPOSITORY": "o/r", "GITHUB_REF_NAME": "main",
                    "PUSH_TRIES": "2", "PUSH_WAIT": "0", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
                    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
        self.git(self.tmp, "init", "-q", "--bare", "-b", "main", "remote.git")
        self.repo = self.clone("work")
        for rel in ("data/korea_scan_state.json", "data/korea_conferences.json", "docs/assets/korea.js", "a.txt", "b.txt"):
            self.write(self.repo, rel, "old\n")
        self.git(self.repo, "add", ".")
        self.git(self.repo, "commit", "-q", "-m", "init")
        self.git(self.repo, "push", "-q", "origin", "HEAD:main")
        self.git(self.repo, "checkout", "-q", "-B", "main")

    def git(self, cwd, *args):
        return subprocess.run(["git", *args], cwd=cwd, env=self.env, check=True, capture_output=True, text=True).stdout

    def clone(self, name):
        self.git(self.tmp, "clone", "-q", "remote.git", name)
        return self.tmp / name

    def write(self, repo, rel, text):
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8")

    def remote(self, rel, branch="main"):
        return self.git(self.tmp / "remote.git", "show", f"{branch}:{rel}")

    def sh(self, script, *args, **env):
        return subprocess.run(["bash", str(SCRIPTS / script), *map(str, args)], cwd=self.repo,
                              env={**self.env, **env}, capture_output=True, text=True, timeout=60)

    def someone_else_pushes(self, rel, text):
        other = self.clone("other")
        self.write(other, rel, text)
        self.git(other, "commit", "-qam", "other")
        self.git(other, "push", "-q", "origin", "HEAD:main")

    # ---- commit-push.sh
    def test_nothing_changed(self):
        r = self.sh("commit-push.sh", "m", "a.txt")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "No changes to commit."))

    def test_push_works_after_someone_else_pushed(self):
        self.someone_else_pushes("b.txt", "theirs\n")
        self.write(self.repo, "a.txt", "new\n")
        self.write(self.repo, "docs/assets/korea.js", "not listed\n")     # 목록에 없는 변경은 올리지 않는다
        r = self.sh("commit-push.sh", "m", "a.txt")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual([self.remote(f) for f in ("a.txt", "b.txt", "docs/assets/korea.js")],
                         ["new\n", "theirs\n", "old\n"])

    def test_conflict_never_overwrites_the_other_commit(self):
        self.someone_else_pushes("a.txt", "theirs\n")
        self.write(self.repo, "a.txt", "mine\n")
        r = self.sh("commit-push.sh", "m", "a.txt")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(self.remote("a.txt"), "theirs\n")

    # ---- notify-issue.sh
    def notify(self, *extra, **env):
        body = self.tmp / "body.md"
        body.write_text("본문", encoding="utf-8")
        r = self.sh("notify-issue.sh", "--label", "L", "--color", "FFFFFF", "--desc", "d", "--title", "T",
                    "--body", body, *extra, **env)
        return r, self.log.read_text(encoding="utf-8")

    def test_issues_turned_off_is_only_a_warning(self):
        r, log = self.notify(GH_ISSUES="false")
        self.assertEqual(r.returncode, 0)
        self.assertIn("::warning::", r.stdout)
        self.assertIn("본문", self.summary.read_text(encoding="utf-8"))
        self.assertNotIn("issue create", log)

    def test_must_deliver_fails_the_run(self):
        r, _ = self.notify("--must-deliver", GH_ISSUES="false")
        self.assertEqual(r.returncode, 1)
        self.assertIn("본문", self.summary.read_text(encoding="utf-8"))

    def test_open_issue_is_reused(self):
        r, log = self.notify("--reuse-open", GH_FOUND="7")
        self.assertEqual(r.returncode, 0)
        self.assertIn("issue comment 7", log)
        self.assertNotIn("issue create", log)

    def test_same_slot_is_not_reported_twice_and_stale_ones_are_closed(self):
        _, log = self.notify("--key", "2027-01-11", GH_FOUND="7", GH_STALE="5")
        self.assertNotIn("issue create", log)
        self.assertIn("issue close 5", log)
        self.log.write_text("")
        _, log = self.notify("--key", "2027-01-11")
        self.assertIn("issue create", log)

    # ---- check-mail-login.sh
    def check_mail(self, due=True, code='import sys; sys.exit(0)', **env):
        out = self.tmp / "precheck"
        out.mkdir(exist_ok=True)
        if due:
            (out / "due.txt").write_text("2027-01-04", encoding="utf-8")
        self.write(self.repo, "scripts/send_upcoming_email.py", code)
        self.write(self.repo, ".github/scripts/notify-issue.sh", (SCRIPTS / "notify-issue.sh").read_text(encoding="utf-8"))
        r = self.sh("check-mail-login.sh", out, **env)
        return r.returncode, self.log.read_text(encoding="utf-8")

    def test_mail_login_is_checked_only_when_a_mail_is_due(self):
        self.assertEqual(self.check_mail(due=False, code="raise SystemExit(1)"), (0, ""))
        self.assertEqual(self.check_mail(), (0, ""))

    def test_mail_login_problem_makes_an_issue_and_fails_the_run(self):
        real = (ROOT / "scripts" / "send_upcoming_email.py").read_text(encoding="utf-8")
        code, log = self.check_mail(code=real, GMAIL_APP_PASSWORD="", EMAIL_TO="", SMTP_USER="")
        self.assertEqual(code, 1)
        self.assertIn("발송 전 점검 실패 — 2027-01-04 발송분", log)
        report = (self.tmp / "precheck" / "login.md").read_text(encoding="utf-8")
        self.assertIn("EMAIL_TO", report)
        self.assertIn("GMAIL_APP_PASSWORD", report)

    def test_mail_login_problem_is_noticed_without_issues(self):
        code, _ = self.check_mail(code="raise SystemExit(1)", GH_ISSUES="false")
        self.assertEqual(code, 1)
        self.assertIn("발송 전 점검 실패", self.summary.read_text(encoding="utf-8").replace("메일 발송", "발송"))

    # ---- propose-korea.sh
    def propose(self, candidate=True, **env):
        self.write(self.repo, "data/korea_scan_state.json", "seen\n")
        if candidate:
            self.write(self.repo, "data/korea_conferences.json", "candidate\n")
            self.write(self.repo, "docs/assets/korea.js", "candidate\n")
        body = self.tmp / "pr.md"
        body.write_text("후보 설명", encoding="utf-8")
        r = self.sh("propose-korea.sh", body, **env)
        branches = [b for b in self.git(self.tmp / "remote.git", "branch", "--format=%(refname:short)").split() if b != "main"]
        return r, branches

    def test_candidate_goes_to_a_branch_and_only_the_state_to_main(self):
        r, branches = self.propose()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(len(branches), 1)
        self.assertEqual(self.remote("data/korea_conferences.json", branches[0]), "candidate\n")
        self.assertEqual(self.remote("data/korea_conferences.json"), "old\n")     # 검토 전에는 게시되지 않는다
        self.assertEqual(self.remote("data/korea_scan_state.json"), "seen\n")
        self.assertIn("pr create --base main", self.log.read_text(encoding="utf-8"))

    def test_scan_without_a_candidate_only_saves_the_state(self):
        r, branches = self.propose(candidate=False)
        self.assertEqual((r.returncode, branches), (0, []))
        self.assertEqual(self.remote("data/korea_scan_state.json"), "seen\n")

    def test_candidate_is_not_lost_when_neither_pr_nor_issue_works(self):
        r, branches = self.propose(GH_PR="1", GH_ISSUES="false")
        self.assertEqual(r.returncode, 1)                       # 실패로 끝나야 GitHub 가 메일로 알린다
        self.assertEqual(len(branches), 1)
        self.assertIn(f"compare/main...{branches[0]}", self.summary.read_text(encoding="utf-8"))
        self.assertEqual(self.remote("data/korea_scan_state.json"), "seen\n")


if __name__ == "__main__":
    unittest.main()
