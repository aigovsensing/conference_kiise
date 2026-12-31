#!/usr/bin/env python3
"""Day-before check of the weekly deadline email: which dates in it are only estimates?

The calendar's dates are projected from last year's schedule, so some are wrong
(MobiSys 12/1 vs the real 12/4). A few hours before the email goes out
(default: Sunday for the Monday 07:00 KST mail) this script lists every deadline
that tomorrow's email will contain **and that is still an estimate**, with a link
to the official CFP and a ready-to-edit data/deadline_overrides.json snippet, so a
person can verify the dates and fix them before they are mailed.

It also lists the estimates up to LOOKAHEAD_DAYS away. The real deadline can be
earlier than the estimate (ICML 2027 abstracts: Jan 14, estimated Jan 23), and
checking only the days the email covers would find that out too late.

It only writes an issue title/body to disk; .github/workflows/deadline-precheck.yml
creates the GitHub issue (GitHub e-mails the repository owner about new issues).

  python3 scripts/precheck_deadlines.py --out-dir /tmp/precheck            # scheduled run
  python3 scripts/precheck_deadlines.py --force --out-dir /tmp/precheck    # ignore the timing window
  python3 scripts/precheck_deadlines.py --now 2027-01-10T09:00:00+09:00 --force --out-dir /tmp/p

Files written to --out-dir only when an issue is needed: title.txt, body.md, slot.txt.
None of them is written (and the exit code is still 0) when there is nothing to check.
due.txt (the send date) is written whenever a send is due within the window, estimates or not:
the workflow then also checks that the mail login works.
"""
import argparse
import datetime as dt
import json
import pathlib
import sys
from zoneinfo import ZoneInfo

import send_upcoming_email as mail

WINDOW_HOURS = 30    # create the issue when the next send is at most this far away ("the day before")
LOOKAHEAD_DAYS = 30   # also check estimates this far ahead: the real date may be earlier
LABEL = "deadline-check"


def log(msg: str) -> None:
    print(f"[DEADLINE-PRECHECK] {msg}", flush=True)


def next_slot(now: dt.datetime, cfg: dict):
    """First scheduled send time strictly after now."""
    sch = cfg["schedule"]
    hh, mm = (int(x) for x in sch["time"].split(":")[:2])
    for ahead in range(0, 8):
        day = (now + dt.timedelta(days=ahead)).date()
        if mail.DAYS[day.weekday()] in sch["days"]:
            slot = dt.datetime(day.year, day.month, day.day, hh, mm, tzinfo=now.tzinfo)
            if slot > now:
                return slot
    return None


def build(items: list, slot: dt.datetime, dday: int, cfg: dict) -> tuple:
    """(title, body) for the issue, or None when no estimated date is involved.

    dday: the days covered by the email; estimates after that, up to LOOKAHEAD_DAYS, get their own table.
    """
    ahead = max(dday, LOOKAHEAD_DAYS)
    picked = mail.select(items, slot.date(), ahead, cfg["categories"])
    mailed = [i for i in picked if i["left"] <= dday]
    sure = mail.split_items(mailed)[0]
    est = mail.split_items(picked)[1]
    est_mailed = [i for i in est if i["left"] <= dday]
    est_later = [i for i in est if i["left"] > dday]
    if not est:
        return None
    day = f"{slot:%Y-%m-%d}({mail.DOW_KO[slot.weekday()]})"
    title = f"📅 마감일 사전 점검 — {day} 발송분 (예상일 {len(est)}건)"

    def table(rows: list, estimated: bool) -> str:
        out = ["| 마감일 | D-day | 학회 | 종류 | 등급 | " + ("공식 CFP |" if estimated else "비고 |"),
               "|---|---|---|---|---|---|"]
        for it in rows:
            dl = "D-Day" if it["left"] == 0 else f"D-{it['left']}"
            grade = mail.GRADE_KO.get(it["grade"], "")
            last = f"[CFP 확인 ↗]({mail.search_url(it)})" if estimated else (it.get("note") or "")
            out.append(f"| {it['d']:%Y-%m-%d} ({mail.DOW_KO[it['d'].weekday()]}) | {dl} | "
                       f"**{it['abbr']} {it['edition']}** | {it['kind']} | {grade} | {last} |")
        return "\n".join(out)

    # several rounds of one edition (VLDB monthly, "2차 라운드" …) need "replaces", or the override
    # is ambiguous and update_deadlines.py refuses it
    rounds = {}
    for i in items:
        rounds[(i["abbr"], i["kind"], str(i["edition"]), i.get("cat"))] = \
            rounds.get((i["abbr"], i["kind"], str(i["edition"]), i.get("cat")), 0) + 1
    draft = []
    for i in est:
        d = {"abbr": i["abbr"], "edition": str(i["edition"]), "kind": i["kind"], "date": i["date"]}
        if rounds[(i["abbr"], i["kind"], str(i["edition"]), i.get("cat"))] > 1:
            d["replaces"] = i["date"]
        draft.append(d)
    snippet = json.dumps(draft, ensure_ascii=False, indent=2)
    sections = ""
    if est_mailed:
        sections += (f"### ⚠️ 이번 메일에 들어가는 예상일 ({len(est_mailed)}건) — 먼저 확인\n\n"
                     f"{table(est_mailed, True)}\n\n")
    if est_later:
        sections += (f"### 🔭 D-{dday + 1} ~ D-{ahead} 예상일 ({len(est_later)}건) — 앞당겨졌는지 확인\n\n"
                     "실제 마감이 예상일보다 빠르면 메일에 실리기 전에 마감이 지날 수 있습니다. "
                     "아직 공지가 없는 학회는 그대로 두면 다음 회차에 다시 올라옵니다.\n\n"
                     f"{table(est_later, True)}\n\n")
    body = f"""## 📅 {day} {cfg['schedule']['time']} KST 발송 메일 — 예상일 점검

곧 발송될 메일(D-{dday} 이내)에 들어가는 마감 **{len(mailed)}건** 중 **{len(est_mailed)}건이 예상일**이고,
그 뒤 D-{ahead} 까지 예상일이 **{len(est_later)}건** 더 있습니다.
예상일은 직전 연도 일정으로 계산한 값이라 실제 공지와 다를 수 있습니다(메일에도 ⚠️ 예상으로 표시됩니다).
메일이 나가기 전에 아래 항목을 확인해 주세요.

{sections}### 정정 방법
1. 위 **CFP 확인** 링크로 실제 마감일을 확인합니다.
2. [`data/deadline_overrides.json`](../blob/main/data/deadline_overrides.json) 의 `items` 에 아래 초안을 추가합니다.
   날짜가 **맞으면 그대로**(확정으로 표시됨), **다르면 `date` 를 실제 날짜로** 고치세요. 확인하지 못한 항목은 지우면 됩니다.
3. `main` 에 커밋하면 달력 데이터가 자동으로 다시 만들어지고, 이후 발송되는 메일에 **확정**으로 표시됩니다.
   (`"replaces"` 가 적힌 항목은 한 회차에 라운드가 여러 개인 학회입니다. `replaces` 는 그대로 두고 `date` 만 고치세요.)

```json
{snippet}
```
"""
    if sure:
        body += (f"\n<details><summary>✅ 이미 확정된 마감 {len(sure)}건 (확인 불필요)</summary>\n\n"
                 f"{table(sure, False)}\n\n</details>\n")
    body += "\n확인을 마쳤으면 이 이슈를 닫아 주세요. 다음 회차 점검 이슈가 만들어지면 이전 이슈는 자동으로 닫힙니다.\n"
    return title, body


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out-dir", required=True, help="where title.txt / body.md / slot.txt are written")
    ap.add_argument("--force", action="store_true", help="ignore the 'day before' timing window")
    ap.add_argument("--now", help="override the current time (ISO 8601, for testing)")
    args = ap.parse_args()

    cfg = mail.load_config()
    tz = ZoneInfo(cfg["schedule"]["timezone"])
    now = dt.datetime.fromisoformat(args.now).astimezone(tz) if args.now else dt.datetime.now(tz)

    if cfg.get("enabled") is False:
        log("email.json 의 enabled=false — 자동 발송이 꺼져 있어 점검하지 않습니다.")
        return 0
    slot = next_slot(now, cfg)
    if slot is None:
        log("다음 발송 일정이 없습니다 (발송 요일을 확인하세요).")
        return 0
    hours = (slot - now).total_seconds() / 3600
    if not args.force and hours > WINDOW_HOURS:
        log(f"다음 발송은 {slot:%Y-%m-%d %H:%M %Z} ({hours:.1f}시간 뒤) — 발송 {WINDOW_HOURS}시간 이내에 점검합니다.")
        return 0

    out = pathlib.Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "due.txt").write_text(f"{slot:%Y-%m-%d}", encoding="utf-8")
    recv = mail.receivers(cfg)
    if not recv:
        log("수신(enabled)하는 수신자가 없어 예상일을 점검하지 않습니다.")
        return 0
    dday = max(r["dday"] for r in recv)       # the widest window any receiver gets
    result = build(mail.load_items(), slot, dday, cfg)
    if result is None:
        log(f"{slot:%Y-%m-%d} 기준 D-{max(dday, LOOKAHEAD_DAYS)} 이내에 예상일이 없습니다 — 점검 이슈를 만들지 않습니다.")
        return 0
    title, body = result
    (out / "title.txt").write_text(title, encoding="utf-8")
    (out / "body.md").write_text(body, encoding="utf-8")
    (out / "slot.txt").write_text(f"{slot:%Y-%m-%d}", encoding="utf-8")
    log(f"점검 이슈 내용 작성: {title}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
