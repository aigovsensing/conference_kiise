"""scripts/send_upcoming_email.py 의 발송 실패·재시도 규칙 테스트 (실제 메일은 보내지 않는다)."""
import contextlib
import io
import json
import pathlib
import smtplib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))

import send_upcoming_email as se  # noqa: E402

A, B = "a@example.com", "b@example.com"
CLOSED = smtplib.SMTPServerDisconnected("Connection unexpectedly closed")
CONFIG = {"smtp_user": "me@example.com", "receivers": [A, B],
          "schedule": {"timezone": "Asia/Seoul", "days": ["MON"], "time": "07:00"}}


class FakeSMTP:
    """login_errors / send_errors: 호출마다 하나씩 꺼내 쓰는 오류(None 이면 성공)."""
    login_errors, send_errors, sent, sessions, ports = [], {}, [], 0, []

    def __init__(self, host, port, **k):
        type(self).sessions += 1
        self.ports.append(port)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def starttls(self, **k):
        pass

    def login(self, *a):
        err = self.login_errors.pop(0) if self.login_errors else None
        if err:
            raise err

    def send_message(self, msg):
        to = msg["To"]
        errs = self.send_errors.get(to)
        err = errs.pop(0) if errs else None
        if err:
            raise err
        self.sent.append(to)


class DeliveryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = pathlib.Path(tmp.name)
        (root / "email.json").write_text(json.dumps(CONFIG), encoding="utf-8")
        FakeSMTP.login_errors, FakeSMTP.send_errors = [], {}
        FakeSMTP.sent, FakeSMTP.sessions, FakeSMTP.ports = [], 0, []
        self.issue = mock.Mock()
        for p in (mock.patch.object(se, "CONFIG", root / "email.json"),
                  mock.patch.object(se, "STATE", root / "email_state.json"),
                  mock.patch.object(se, "load_items", lambda field="items": []),
                  mock.patch.object(se, "create_issue", self.issue),
                  mock.patch.object(se.time, "sleep"),
                  mock.patch.object(se.smtplib, "SMTP", FakeSMTP),
                  mock.patch.object(se.smtplib, "SMTP_SSL", FakeSMTP),
                  mock.patch.dict(se.os.environ, {"GMAIL_APP_PASSWORD": "x"}, clear=True)):
            p.start()
            self.addCleanup(p.stop)

    def run_at(self, hhmm, *flags):
        """2026-12-28(월) hh:mm KST 에 실행하고 (종료 코드, 이번 실행의 수신자)를 돌려준다."""
        FakeSMTP.sent = []
        argv = ["x", "--now", f"2026-12-28T{hhmm}:00+09:00", *flags]
        with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()):
            code = se.main()
        return code, FakeSMTP.sent

    def state(self):
        return se.load_state()

    def test_success_is_sent_once(self):
        self.assertEqual(self.run_at("07:02"), (0, [A, B]))
        self.assertEqual(self.run_at("09:00"), (0, []))
        self.assertNotIn("retry", self.state())

    def test_dropped_connection_is_retried_within_the_run(self):
        FakeSMTP.login_errors = [CLOSED]
        self.assertEqual(self.run_at("07:02"), (0, [A, B]))
        self.assertEqual(FakeSMTP.sessions, 2)
        self.issue.assert_not_called()

    def test_retry_switches_between_the_gmail_ports(self):
        FakeSMTP.login_errors = [CLOSED] * 2
        self.assertEqual(self.run_at("07:02"), (0, [A, B]))
        self.assertEqual(FakeSMTP.ports, [587, 465, 587])

    def test_other_servers_keep_their_configured_port(self):
        se.CONFIG.write_text(json.dumps({**CONFIG, "smtp_host": "smtp.example.com", "smtp_port": 25}), encoding="utf-8")
        FakeSMTP.login_errors = [CLOSED] * 2
        self.assertEqual(self.run_at("07:02"), (0, [A, B]))
        self.assertEqual(FakeSMTP.ports, [25, 25, 25])

    def test_recorded_error_says_where_it_broke(self):
        FakeSMTP.login_errors = [CLOSED] * se.RUN_TRIES
        self.run_at("07:02")
        self.assertIn("[587 로그인]", self.state()["last_error"])
        FakeSMTP.login_errors, FakeSMTP.send_errors = [], {A: [CLOSED] * 3, B: [CLOSED] * 3}
        self.run_at("08:07")
        self.assertIn("[587 발송]", self.state()["last_error"])

    def check_login(self, **env):
        report = se.STATE.parent / "report.md"
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["x", "--check-login", "--report", str(report)]), \
                mock.patch.dict(se.os.environ, env), contextlib.redirect_stdout(out):
            code = se.main()
        return code, report.read_text(encoding="utf-8") if report.exists() else "", out.getvalue()

    def test_login_check_sends_and_records_nothing(self):
        code, report, out = self.check_login(EMAIL_TO=A, SMTP_USER="me@example.com")
        self.assertEqual((code, report, FakeSMTP.sent), (0, "", []))
        self.assertFalse(se.STATE.exists())
        self.issue.assert_not_called()
        self.assertIn("수신자 1명 (Secret), 발신 계정 (Secret)", out)

    def test_login_check_survives_one_dropped_connection(self):
        FakeSMTP.login_errors = [CLOSED]
        self.assertEqual(self.check_login()[0], 0)
        self.assertEqual(FakeSMTP.ports, [587, 465])

    def test_login_check_reports_a_wrong_password_without_addresses(self):
        FakeSMTP.login_errors = [smtplib.SMTPAuthenticationError(535, b"bad login me@example.com")] * 9
        code, report, out = self.check_login()
        self.assertEqual((code, FakeSMTP.sessions), (1, 1))
        self.assertIn("[587 로그인]", report)
        self.assertNotIn("me@example.com", report + out)

    def test_login_check_reports_missing_settings(self):
        cfg = {k: v for k, v in CONFIG.items() if k not in ("receivers", "smtp_user")}
        se.CONFIG.write_text(json.dumps(cfg), encoding="utf-8")
        code, report, _ = self.check_login()
        self.assertEqual((code, FakeSMTP.sessions), (1, 0))
        self.assertIn("EMAIL_TO", report)
        self.assertIn("SMTP_USER", report)

    def test_failed_slot_is_retried_by_a_later_run(self):
        FakeSMTP.login_errors = [CLOSED] * se.RUN_TRIES
        self.assertEqual(self.run_at("07:02"), (1, []))
        self.assertNotIn("last_slot", self.state())
        self.assertEqual(self.run_at("07:08"), (0, []))      # 45분이 지나지 않음
        self.assertEqual(self.run_at("08:07"), (0, [A, B]))
        self.assertEqual(self.state()["last_slot"], "2026-12-28T07:00:00+09:00")
        self.assertIsNone(self.state()["last_error"])

    def test_retry_skips_receivers_who_already_got_it(self):
        FakeSMTP.send_errors = {B: [CLOSED] * se.RUN_TRIES}
        self.assertEqual(self.run_at("07:02"), (1, [A]))
        self.assertNotIn(A, json.dumps(self.state()))        # 공개 파일에 주소를 남기지 않는다
        self.assertEqual(self.run_at("08:07"), (0, [B]))

    def test_gives_up_after_max_runs_with_two_issues(self):
        FakeSMTP.login_errors = [CLOSED] * 100
        for hh in range(8, 8 + se.MAX_RUNS):
            self.assertEqual(self.run_at(f"{hh:02}:00")[0], 1)
        self.assertEqual(self.issue.call_count, 2)
        sessions = FakeSMTP.sessions
        self.assertEqual(self.run_at("14:00"), (0, []))
        self.assertEqual(FakeSMTP.sessions, sessions)

    def test_wrong_password_is_not_hammered(self):
        FakeSMTP.login_errors = [smtplib.SMTPAuthenticationError(535, b"bad credentials")] * 9
        self.assertEqual(self.run_at("07:02")[0], 1)
        self.assertEqual(FakeSMTP.sessions, 1)

    def test_manual_send_completes_a_failed_slot(self):
        FakeSMTP.login_errors = [CLOSED] * se.RUN_TRIES
        self.run_at("07:02")
        self.assertEqual(self.run_at("07:30", "--force"), (0, [A, B]))
        self.assertEqual(self.run_at("09:00"), (0, []))      # 두 번 보내지 않는다

    def test_manual_send_alone_does_not_use_up_the_slot(self):
        self.assertEqual(self.run_at("07:01", "--force"), (0, [A, B]))
        self.assertEqual(self.run_at("07:10"), (0, [A, B]))

    def test_receivers_come_from_the_secret(self):
        value = json.dumps([{"email": "c@example.com", "dday": 14}, {"email": "d@example.com", "enabled": False}])
        with mock.patch.dict(se.os.environ, {"EMAIL_TO": value, "SMTP_USER": "me2@example.com"}):
            self.assertEqual(self.run_at("07:02"), (0, ["c@example.com"]))
        self.assertEqual(self.state()["address_source"], {"receivers": "secret", "smtp_user": "secret"})
        self.assertNotIn("@", json.dumps(self.state()))

    def test_empty_secret_falls_back_to_the_file(self):
        with mock.patch.dict(se.os.environ, {"EMAIL_TO": "", "SMTP_USER": ""}):
            self.assertEqual(self.run_at("07:02"), (0, [A, B]))
        self.assertEqual(self.state()["address_source"]["receivers"], "file")

    def test_broken_secret_stops_without_printing_it(self):
        with mock.patch.dict(se.os.environ, {"EMAIL_TO": '[{"email": "c@example.com"'}):
            with self.assertRaises(SystemExit) as cm:
                self.run_at("07:02")
        self.assertNotIn("example.com", str(cm.exception))

    def test_email_to_accepts_the_usual_separators(self):
        for text in (f"{A},{B}", f"{A}; {B}", f"{A}\n{B}\n", f"{A}\r\n{B}", json.dumps([A, B])):
            with self.subTest(text=text), mock.patch.dict(se.os.environ, {"EMAIL_TO": text}):
                self.assertEqual([r["email"] for r in se.receivers(se.load_config())], [A, B])

    def test_login_check_reports_an_address_that_cannot_be_mailed(self):
        for bad in ("홍길동@example.com", "x y@example.com", "nobody", "Kim <k@example.com>"):
            with self.subTest(bad=bad):
                code, report, out = self.check_login(EMAIL_TO=f"{A},{bad}", SMTP_USER="me@example.com")
                self.assertEqual(code, 1)
                self.assertIn("2번째 주소", report)
                self.assertNotIn(bad, report + out)

    def test_one_bad_address_does_not_stop_the_others(self):
        with mock.patch.dict(se.os.environ, {"EMAIL_TO": f"{A},홍길동@example.com,{B}"}):
            self.assertEqual(self.run_at("07:02"), (0, [A, B]))

    def test_only_bad_addresses_count_as_no_receivers(self):
        with mock.patch.dict(se.os.environ, {"EMAIL_TO": "nobody"}):
            self.assertEqual(self.run_at("07:02"), (1, []))
        self.assertEqual(self.issue.call_count, 1)

    def test_retries_of_one_mail_share_their_message_id(self):
        def ids(day, **env):
            with mock.patch.dict(se.os.environ, env):
                return [m["Message-ID"] for _, m in se.build_messages(se.load_config(), [], day)]
        mon, next_mon = se.dt.date(2026, 12, 28), se.dt.date(2027, 1, 4)
        self.assertEqual(ids(mon), ids(mon, GITHUB_EVENT_NAME="schedule", GITHUB_RUN_ID="7"))
        manual = ids(mon, GITHUB_EVENT_NAME="workflow_dispatch", GITHUB_RUN_ID="7")
        self.assertEqual(len(set(ids(mon) + ids(next_mon) + manual)), 6)
        self.assertNotIn(A, "".join(ids(mon)))

    def test_missing_receivers_fail_once_per_slot(self):
        cfg = {k: v for k, v in CONFIG.items() if k != "receivers"}
        se.CONFIG.write_text(json.dumps(cfg), encoding="utf-8")
        self.assertEqual(self.run_at("07:02"), (1, []))
        self.assertEqual(self.run_at("08:02"), (0, []))
        self.assertEqual(self.issue.call_count, 1)

    def test_mail_lists_recently_moved_deadlines(self):
        def change(abbr, on, date, **k):
            return {"on": on, "type": "confirmed", "abbr": abbr, "edition": "2027", "kind": "논문", "date": date,
                    "grade": "S", **k}
        rows = [change("SURE", "2026-12-27", "2027-02-01"), change("OLD", "2026-12-01", "2027-02-01"),
                change("GONE", "2026-12-27", "2026-12-20"), change("LOW", "2026-12-27", "2027-02-01", grade="A"),
                change("MOVED", "2026-12-28", "2027-03-10", type="moved", **{"from": "2027-06-04"})]
        cfg = {**se.load_config(), "categories": ["S"]}
        with mock.patch.object(se, "load_items", lambda field="items": rows if field == "changes" else []):
            _, msg = se.build_messages(cfg, [], se.dt.date(2026, 12, 28))[0]
        for part in (msg.get_body(("plain",)).get_content(), msg.get_body(("html",)).get_content()):
            self.assertIn("확정·변경된 마감 (2건)", part)
            self.assertLess(part.index("SURE 2027"), part.index("MOVED 2027 논문 마감 2027-06-04 → 2027-03-10"))
            for abbr in ("OLD", "GONE", "LOW"):
                self.assertNotIn(abbr + " 2027", part)

    def test_broken_change_list_does_not_stop_the_mail(self):
        with mock.patch.object(se, "load_items", lambda field="items": [{"abbr": "X"}] if field == "changes" else []):
            self.assertEqual(self.run_at("07:02"), (0, [A, B]))

    def test_public_output_never_contains_an_address(self):
        FakeSMTP.send_errors = {B: [smtplib.SMTPRecipientsRefused({B: (550, b"no such user " + B.encode())})]}
        out = io.StringIO()
        argv = ["x", "--now", "2026-12-28T07:02:00+09:00"]
        with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(out):
            self.assertEqual(se.main(), 1)
        public = out.getvalue() + json.dumps(self.state()) + str(self.issue.call_args)
        for addr in (A, B, "me@example.com"):
            self.assertNotIn(addr, public.replace("***@", "*@"))


if __name__ == "__main__":
    unittest.main()
