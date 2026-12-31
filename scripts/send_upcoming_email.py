#!/usr/bin/env python3
"""Email the "⏳ 다가오는 마감" (upcoming deadlines) digest.

Settings live in data/email.json (edited from the web page's
"📧 이메일 발송관리" menu, or by hand):

  {
    "enabled": true,
    "smtp_host": "smtp.gmail.com", "smtp_port": 587,
    "smtp_user": "me@gmail.com", "sender": "me@gmail.com",
    "schedule": {"timezone": "Asia/Seoul", "days": ["MON"], "time": "07:00"},
    "dday": 7,                         # include deadlines from D-Day to D-7
    "categories": ["S", "A", "M"],     # S 최우수 · A 우수 · M 기타(참고용)
    "send_if_empty": true,
    "page_url": "https://…/upcoming.html",
    "receivers": [
      "plain@example.com",                                   # stock-alert style
      {"email": "a@example.com", "name": "", "dday": 14, "enabled": true}
    ]
  }

A receiver's own "dday" overrides the default one. Each receiver gets a
separate message, so addresses are never exposed to one another.

GitHub Actions (.github/workflows/upcoming-deadline-email.yml) runs this
every hour (plus extra runs around Monday 07:00 KST, because GitHub delays or
drops scheduled runs); the script only sends when the latest slot of the
schedule (e.g. Monday 07:00 KST) has passed within the last GRACE_HOURS and
has not been sent yet. The sent slot is recorded in data/email_state.json, which
the workflow commits. Changing the schedule on the web page therefore needs
no workflow edit.

A failed delivery is retried: first within the run (RUN_TRIES sessions), then
by later runs of the same slot, at least RETRY_GAP_MIN apart and MAX_RUNS runs
in all, only for the receivers that have not got the mail yet. The slot counts
as sent once everybody has it or the runs are used up.

The SMTP password comes from the GMAIL_APP_PASSWORD environment variable
(a repository secret) — never from email.json. SMTP_HOST, SMTP_PORT,
SMTP_USER, EMAIL_FROM and EMAIL_TO environment variables, when set, override
the file (same convention as leemgs/stock-alert). The repository is public, so
the addresses belong in the secrets EMAIL_TO and SMTP_USER, not in email.json.
EMAIL_TO is a comma list, or a JSON list in the "receivers" format above.
Workflow logs are public too: log() masks every address.

  python3 scripts/send_upcoming_email.py            # scheduled run (sends if due)
  python3 scripts/send_upcoming_email.py --force    # send now, ignore schedule
  python3 scripts/send_upcoming_email.py --dry-run --preview /tmp/mail.html
  python3 scripts/send_upcoming_email.py --check-login   # log in only: sends and records nothing
"""
import argparse
import contextlib
import datetime as dt
import hashlib
import html
import json
import os
import pathlib
import re
import smtplib
import ssl
import sys
import time
import urllib.parse
import urllib.request
from email.message import EmailMessage
from email.utils import formataddr
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONFIG = ROOT / "data" / "email.json"
STATE = ROOT / "data" / "email_state.json"
DEADLINES_JS = ROOT / "docs" / "assets" / "deadlines.js"
DATA_JS = ROOT / "docs" / "assets" / "data.js"

DAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
DOW_KO = ["월", "화", "수", "목", "금", "토", "일"]
GRADE_KO = {"S": "최우수(S)", "A": "우수(A)", "M": "기타"}
# GitHub often runs scheduled workflows hours late (observed gaps of 4-11 h between "hourly" runs), so a
# delayed run must still send. 18 h keeps a Monday 07:00 mail on Monday; the state file prevents repeats.
GRACE_HOURS = 18
CHANGE_DAYS = 7        # the mail lists deadlines confirmed or moved in this many days …
CHANGE_LIMIT = 20      # … at most this many of them
RUN_TRIES = 3          # SMTP sessions per run
RUN_TRY_WAIT = (15, 60)  # seconds to wait before the 2nd, 3rd session
# Gmail takes mail on both ports. Its 587 dropped every connection on 2026-12-21 and 12-28, so a retry switches port.
OTHER_PORT = {587: 465, 465: 587}
MAX_RUNS = 4           # runs per slot before giving up
RETRY_GAP_MIN = 45     # minutes between runs that retry (the Monday crons are only ~8 min apart)
DEFAULT_PAGE = "https://aigovsensing.github.io/conference_kiise/upcoming.html"


# one plain ASCII address: anything else breaks the message header or is refused by the server
MAILABLE = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+")
ADDRESS = re.compile(r"([\w.+-])[\w.+-]*@([\w-]+(?:\.[\w-]+)+)")


def mask(text) -> str:
    """Hide the addresses in a text that ends up in a public log, file or issue."""
    return ADDRESS.sub(r"\1***@\2", str(text))


def log(msg: str) -> None:
    print(f"[UPCOMING-EMAIL] {mask(msg)}", flush=True)


# ---------------------------------------------------------------- config
def parse_receivers(value: str) -> list:
    """EMAIL_TO: addresses separated by commas, semicolons or lines, or a JSON list as in email.json."""
    if not value.startswith("["):
        return [x.strip() for x in re.split(r"[,;\r\n]+", value) if x.strip()]
    try:
        out = json.loads(value)
    except ValueError:
        out = None
    if not isinstance(out, list) or not all(isinstance(r, (str, dict)) for r in out):
        raise SystemExit("Secret EMAIL_TO 의 형식이 잘못되었습니다 — 이메일 발송관리 페이지에서 값을 다시 복사해 등록하세요.")
    return out


def load_config() -> dict:
    cfg = json.loads(CONFIG.read_text(encoding="utf-8")) if CONFIG.exists() else {}
    env = {k: v.strip() for k, v in os.environ.items() if v and v.strip()}
    if "SMTP_HOST" in env:
        cfg["smtp_host"] = env["SMTP_HOST"]
    if "SMTP_PORT" in env:
        cfg["smtp_port"] = env["SMTP_PORT"]
    if "SMTP_USER" in env:
        cfg["smtp_user"] = env["SMTP_USER"]
    if "EMAIL_FROM" in env:
        cfg["sender"] = env["EMAIL_FROM"]
    if "EMAIL_TO" in env:
        cfg["receivers"] = parse_receivers(env["EMAIL_TO"])
    # which source was used, recorded in the state file (never the addresses themselves)
    cfg["_from"] = {"receivers": "secret" if "EMAIL_TO" in env else "file",
                    "smtp_user": "secret" if "SMTP_USER" in env else "file"}
    cfg.setdefault("smtp_host", "smtp.gmail.com")
    cfg["smtp_port"] = int(cfg.get("smtp_port") or 587)
    cfg.setdefault("sender", cfg.get("smtp_user"))
    cfg["dday"] = clamp_dday(cfg.get("dday"), 7)
    cfg["categories"] = [c for c in (cfg.get("categories") or ["S", "A", "M"])
                         if c in GRADE_KO] or ["S", "A", "M"]
    sch = cfg.setdefault("schedule", {})
    sch.setdefault("timezone", "Asia/Seoul")
    sch["days"] = [d.upper()[:3] for d in (sch.get("days") or ["MON"])
                   if d.upper()[:3] in DAYS] or ["MON"]
    sch.setdefault("time", "07:00")
    return cfg


def clamp_dday(value, default: int) -> int:
    try:
        return max(0, min(365, int(value)))
    except (TypeError, ValueError):
        return default


def bad_receivers(cfg: dict) -> list:
    """Positions (1, 2, …) of enabled receivers whose address cannot be mailed to. Never the text itself."""
    rows = [{"email": r} if isinstance(r, str) else r for r in cfg.get("receivers") or []]
    return [n for n, r in enumerate(rows, 1)
            if r.get("enabled") is not False and not MAILABLE.fullmatch((r.get("email") or "").strip())]


def receivers(cfg: dict) -> list:
    """Normalized [{email, name, dday}] of enabled receivers with a usable address (deduplicated)."""
    out, seen = [], set()
    for r in cfg.get("receivers") or []:
        if isinstance(r, str):
            r = {"email": r}
        email = (r.get("email") or "").strip()
        if not MAILABLE.fullmatch(email) or r.get("enabled") is False:
            continue
        if email.lower() in seen:
            continue
        seen.add(email.lower())
        out.append({"email": email, "name": (r.get("name") or "").strip(),
                    "dday": clamp_dday(r.get("dday"), cfg["dday"])})
    return out


# ---------------------------------------------------------------- schedule
def latest_slot(now: dt.datetime, cfg: dict):
    """Most recent scheduled send time <= now (within the past week)."""
    sch = cfg["schedule"]
    hh, mm = (int(x) for x in sch["time"].split(":")[:2])
    for back in range(8):
        day = (now - dt.timedelta(days=back)).date()
        if DAYS[day.weekday()] in sch["days"]:
            slot = dt.datetime(day.year, day.month, day.day, hh, mm, tzinfo=now.tzinfo)
            if slot <= now:
                return slot
    return None


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(state: dict) -> None:
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def receiver_key(email: str) -> str:
    """Short hash of an address: email_state.json is public, and EMAIL_TO may be a secret."""
    return hashlib.sha256(email.strip().lower().encode()).hexdigest()[:16]


def pending_retry(state: dict, slot) -> dict:
    """The unfinished delivery of this slot ({} if there is none)."""
    retry = state.get("retry") or {}
    return retry if slot is not None and retry.get("slot") == slot.isoformat() else {}


def too_soon(retry: dict, now: dt.datetime) -> bool:
    return bool(retry) and now - dt.datetime.fromisoformat(retry["last_try"]) < dt.timedelta(minutes=RETRY_GAP_MIN)


def record_result(state: dict, slot, now: dt.datetime, sent: list, failed: list, force: bool) -> None:
    """Update the state after a run. sent: addresses, failed: [(address, error)].

    A manual (force) run leaves the schedule alone, unless it completes a slot whose
    scheduled delivery had failed: then the pending retry must not mail people twice.
    """
    retry = pending_retry(state, slot)
    if slot is not None and (retry or not force):
        runs = retry.get("runs", 0) + (0 if force else 1)
        if not failed or runs >= MAX_RUNS:
            state["last_slot"] = slot.isoformat()
            state.pop("retry", None)
        else:
            state["retry"] = {
                "slot": slot.isoformat(), "runs": runs, "last_try": now.isoformat(timespec="seconds"),
                "delivered": sorted(set(retry.get("delivered", [])) | {receiver_key(a) for a in sent}),
            }
    state.update({
        "last_run": now.isoformat(timespec="seconds"),
        "last_mode": "force" if force else "schedule",
        "last_sent": len(sent),
        "last_failed": len(failed),
        "last_error": "; ".join(dict.fromkeys(err for _, err in failed)) or None,
    })


# ---------------------------------------------------------------- data
def load_js_object(path: pathlib.Path):
    """Parse a generated `window.X = {...};` asset as JSON."""
    text = path.read_text(encoding="utf-8")
    start = text.index("=", text.index("window.")) + 1
    return json.loads(text[start:text.rindex(";")])


def load_items(field: str = "items") -> list:
    """Upcoming-deadline items enriched with conference name/grade (as the web page does).

    field="changes": the recently confirmed/moved deadlines, in the same form.
    """
    deadlines = load_js_object(DEADLINES_JS).get(field) or []
    data = load_js_object(DATA_JS)
    by_abbr, misc_by_abbr = {}, {}
    for year in reversed(data.get("years") or []):       # prefer the latest survey year
        for r in data["records"]:
            if r.get("year") != year:
                continue
            m = misc_by_abbr if r.get("grade") == "M" else by_abbr
            m.setdefault(r["abbr"], r)
    out = []
    for it in deadlines:
        misc = it.get("cat") == "misc"
        rec = (misc_by_abbr if misc else by_abbr).get(it["abbr"]) or {}
        out.append(dict(it, grade="M" if misc else rec.get("grade", ""),
                        name=rec.get("name", ""), subName=rec.get("subName", ""),
                        major=rec.get("major", "")))
    return out


def recent_changes(today: dt.date, categories: list) -> list:
    """Deadlines confirmed or moved lately that are still ahead, the nearest first.

    Only an addition to the mail: whatever is wrong here must not stop the mail itself.
    """
    every = set(categories) >= {"S", "A", "M"}
    try:
        out = [dict(c, d=dt.date.fromisoformat(c["date"])) for c in load_items("changes")
               if 0 <= (today - dt.date.fromisoformat(c["on"])).days <= CHANGE_DAYS
               and (c["grade"] in categories or (every and not c["grade"]))]
        return sorted((c for c in out if c["d"] >= today),
                      key=lambda c: (c["date"], c["abbr"], c["kind"]))
    except Exception as exc:  # noqa: BLE001
        log(f"최근 변경 목록을 읽지 못해 생략합니다: {exc}")
        return []


def change_line(c: dict) -> str:
    word = {"moved": "변경", "confirmed": "확정", "new": "추가"}.get(c["type"], c["type"])
    dates = f"{c['from']} → {c['date']}" if c.get("from") else c["date"]
    return f"[{word}] {c['abbr']} {c['edition']} {c['kind']} 마감 {dates}"


def select(items: list, today: dt.date, dday: int, categories: list) -> list:
    every = set(categories) >= {"S", "A", "M"}
    out = []
    for it in items:
        d = dt.date.fromisoformat(it["date"])
        left = (d - today).days
        if 0 <= left <= dday and (it["grade"] in categories or (every and not it["grade"])):
            out.append(dict(it, left=left, d=d))
    out.sort(key=lambda i: (i["date"], i["abbr"], i["kind"]))
    return out


# ---------------------------------------------------------------- message
def search_url(it: dict) -> str:
    q = f"{it['name'] or it['abbr']} {it['edition']} call for papers deadline"
    return "https://www.google.com/search?q=" + urllib.parse.quote_plus(q)


def subject_for(items: list, today: dt.date, dday: int) -> str:
    day = f"{today.isoformat()}({DOW_KO[today.weekday()]})"
    if not items:
        return f"[KIISE 선정 학회 마감 알림] D-{dday} 이내 예정된 마감 없음 · {day}"
    return f"[KIISE 선정 학회 마감 알림] D-{dday} 이내 다가오는 마감 {len(items)}건 · {day}"


def split_items(items: list) -> tuple:
    """(confirmed, estimated) — estimated = projected from last year's date, not verified."""
    sure = [i for i in items if i.get("status") == "confirmed"]
    return sure, [i for i in items if i.get("status") != "confirmed"]


def _row(it: dict, estimated: bool) -> str:
    e = html.escape
    left = it["left"]
    badge_bg = "#d93025" if left <= 3 else "#d9560b" if left <= 7 else "#2a78d6"
    dlabel = "D-Day" if left == 0 else f"D-{left}"
    gpill = ""
    if it["grade"]:
        gbg = {"S": "#2a78d6", "A": "#9ec5f4", "M": "#c3c1b8"}[it["grade"]]
        gfg = "#ffffff" if it["grade"] == "S" else "#0b0b0b"
        gpill = (f'<span style="display:inline-block;margin-left:6px;padding:1px 7px;'
                 f'border-radius:9px;font-size:11px;background:{gbg};color:{gfg}">'
                 f"{GRADE_KO[it['grade']]}</span>")
    note = f" · {e(it['note'])}" if it.get("note") else ""
    sub = f" · {e(it['subName'])}" if it.get("subName") else ""
    bg = "background:#fff8e6;" if estimated else ""
    # a confirmed date is shown plainly; an estimate is dashed, labelled and linked to the official CFP
    date_style = ("border-bottom:1px dashed #d9560b" if estimated else "")
    warn = (f'<div style="font-size:12px;color:#8a4b00;margin-top:5px">⚠️ <b>예상일</b> — 실제 마감일이 다를 수 있습니다. '
            f'<a href="{e(search_url(it))}" style="color:#b25e00;font-weight:600">공식 CFP 확인 ↗</a></div>'
            if estimated else "")
    return (
        f'<tr style="{bg}">'
        f'<td style="padding:10px 8px;border-bottom:1px solid #e1e0d9;white-space:nowrap;vertical-align:top">'
        f'<span style="display:inline-block;min-width:52px;text-align:center;padding:3px 6px;'
        f'border-radius:6px;background:{badge_bg};color:#fff;font-weight:700;font-size:13px">{dlabel}</span>'
        f'<div style="font-size:12px;color:#52514e;margin-top:4px"><span style="{date_style}">'
        f'{it["d"]:%Y.%m.%d} ({DOW_KO[it["d"].weekday()]}){" 예상" if estimated else ""}</span></div></td>'
        f'<td style="padding:10px 8px;border-bottom:1px solid #e1e0d9;vertical-align:top">'
        f'<a href="{e(search_url(it))}" style="color:#0b0b0b;text-decoration:none;font-weight:700">'
        f'{e(it["abbr"])} {e(str(it["edition"]))}</a>{gpill}'
        f'<div style="font-size:13px;color:#0b0b0b;margin-top:3px">{e(it["kind"])} 마감{note}</div>'
        + (f'<div style="font-size:12px;color:#898781;margin-top:2px">{e(it["name"])}{sub}</div>'
           if it["name"] else "") + warn + '</td></tr>')


def _section(title: str, color: str, rows: list) -> str:
    head = (f'<tr><td colspan="2" style="padding:14px 8px 6px;font-size:13px;font-weight:700;color:{color};'
            f'border-bottom:2px solid {color}">{title}</td></tr>')
    return head + "".join(rows)


def changes_html(changes: list, page: str) -> str:
    if not changes:
        return ""
    e = html.escape
    rows = "".join(f'<li style="margin:3px 0">{e(change_line(c))}</li>' for c in changes[:CHANGE_LIMIT])
    more = len(changes) - CHANGE_LIMIT
    if more > 0:
        rows += f'<li style="margin:3px 0"><a href="{e(page)}" style="color:#2a78d6">외 {more}건 더 보기 ↗</a></li>'
    return (f'<div style="margin:16px 0 0;padding:12px 14px;border-radius:8px;background:#eef4fc;font-size:13px">'
            f'<b>🔔 최근 {CHANGE_DAYS}일 동안 확정·변경된 마감 ({len(changes)}건)</b>'
            f'<ul style="margin:8px 0 0;padding-left:18px;color:#0b0b0b">{rows}</ul></div>')


def html_body(items: list, today: dt.date, dday: int, cfg: dict, name: str = "", changes: list = ()) -> str:
    e = html.escape
    page = cfg.get("page_url") or DEFAULT_PAGE
    manage = page.rsplit("/", 1)[0] + "/email.html"
    sure, est = split_items(items)
    body = ""
    if sure:
        body += _section(f"✅ 확정된 마감 ({len(sure)}건)", "#0b8457", [_row(i, False) for i in sure])
    if est:
        body += _section(f"⚠️ 예상일 — 공식 사이트 확인 필요 ({len(est)}건)", "#b25e00", [_row(i, True) for i in est])
    if not items:
        body = ('<tr><td colspan="2" style="padding:24px 8px;text-align:center;color:#898781">'
                f"D-{dday} 이내에 예정된 초록·논문 마감이 없습니다.</td></tr>")
    banner = ""
    if est:
        banner = ('<div style="margin:0 0 12px;padding:10px 12px;border-radius:8px;background:#fff3cd;'
                  'border:1px solid #f0c36d;font-size:13px;color:#664d03">'
                  f"⚠️ 아래 <b>{len(est)}건</b>은 직전 연도 일정으로 계산한 <b>예상일</b>이라 실제 마감일과 "
                  "다를 수 있습니다. 제출 전에 각 항목의 <b>공식 CFP 확인</b> 링크로 반드시 확인하세요.</div>")
    summary = (f"확정 <b>{len(sure)}건</b> · 예상 <b>{len(est)}건</b>" if items else "<b>0건</b>")
    hello = f"{e(name)}님, " if name else ""
    return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="UTF-8"></head>
<body style="margin:0;padding:0;background:#f9f9f7;font-family:system-ui,-apple-system,'Segoe UI','Apple SD Gothic Neo','Malgun Gothic',sans-serif;color:#0b0b0b">
<div style="max-width:640px;margin:0 auto;padding:20px 14px">
  <div style="background:#fcfcfb;border:1px solid #e1e0d9;border-radius:14px;padding:20px 18px">
    <h1 style="margin:0 0 4px;font-size:20px">⏳ 다가오는 마감 (D-{dday} 이내)</h1>
    <p style="margin:0 0 14px;font-size:13px;color:#52514e">{hello}{today:%Y년 %m월 %d일}({DOW_KO[today.weekday()]}) 기준
      KIISE 우수 SW 국제학술대회의 초록·논문 마감 {summary}을 알려드립니다.</p>
    {banner}
    <table role="presentation" style="width:100%;border-collapse:collapse">{body}</table>
    {changes_html(changes, page)}
    <p style="margin:16px 0 0;font-size:12px;color:#52514e">확정 표시가 없는 날짜는 모두 예상일입니다.
      실제 마감일은 반드시 각 학회 공식 홈페이지에서 확인하세요. 학회명을 누르면 CFP 검색 결과가 열립니다.</p>
    <p style="margin:16px 0 0">
      <a href="{e(page)}" style="display:inline-block;padding:9px 16px;border-radius:8px;background:#2a78d6;color:#fff;text-decoration:none;font-size:14px;font-weight:600">전체 마감 일정 보기 ↗</a>
    </p>
    <p style="margin:8px 0 0;font-size:12px;word-break:break-all">
      <a href="{e(page)}" style="color:#2a78d6">{e(page)}</a>
    </p>
  </div>
  <p style="font-size:11px;color:#898781;text-align:center;margin:12px 0 0">
    KIISE 우수 SW 국제학술대회 대시보드 · 발송 설정 변경/수신 해지:
    <a href="{e(manage)}" style="color:#898781">📧 이메일 발송관리</a></p>
</div></body></html>"""


def text_body(items: list, today: dt.date, dday: int, cfg: dict, changes: list = ()) -> str:
    lines = [f"⏳ 다가오는 마감 (D-{dday} 이내) — {today.isoformat()}({DOW_KO[today.weekday()]}) 기준", ""]

    def line(it: dict) -> None:
        dl = "D-Day" if it["left"] == 0 else f"D-{it['left']}"
        grade = f" [{GRADE_KO[it['grade']]}]" if it["grade"] else ""
        lines.append(f"{dl:>6}  {it['date']}  {it['abbr']} {it['edition']} {it['kind']} 마감{grade}")
        if it["name"]:
            lines.append(f"        {it['name']}")

    sure, est = split_items(items)
    if sure:
        lines.append(f"✅ 확정된 마감 ({len(sure)}건)")
        for it in sure:
            line(it)
        lines.append("")
    if est:
        lines.append(f"⚠️ 예상일 — 공식 사이트 확인 필요 ({len(est)}건)")
        lines.append("   (직전 연도 일정으로 계산한 날짜라 실제와 다를 수 있습니다)")
        for it in est:
            line(it)
            lines.append(f"        공식 CFP 확인: {search_url(it)}")
        lines.append("")
    if not items:
        lines.append(f"D-{dday} 이내에 예정된 초록·논문 마감이 없습니다.")
        lines.append("")
    if changes:
        lines.append(f"🔔 최근 {CHANGE_DAYS}일 동안 확정·변경된 마감 ({len(changes)}건)")
        lines += [f"  {change_line(c)}" for c in changes[:CHANGE_LIMIT]]
        if len(changes) > CHANGE_LIMIT:
            lines.append(f"  외 {len(changes) - CHANGE_LIMIT}건 — 아래 주소에서 확인")
        lines.append("")
    lines += ["실제 마감일은 반드시 각 학회 공식 홈페이지에서 확인하세요.",
              f"전체 일정: {cfg.get('page_url') or DEFAULT_PAGE}"]
    return "\n".join(lines)


# ---------------------------------------------------------------- delivery
def create_issue(title: str, body: str) -> None:
    token, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not token or not repo:
        log("GITHUB_TOKEN/GITHUB_REPOSITORY 가 없어 실패 이슈를 생성하지 않습니다.")
        return
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/issues", method="POST",
        data=json.dumps({"title": title, "body": body}).encode(),
        headers={"Authorization": f"Bearer {token}",
                 "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as res:
            log(f"실패 이슈 생성: {json.load(res).get('html_url')}")
    except Exception as exc:  # noqa: BLE001 — best effort
        log(f"실패 이슈 생성 중 오류(무시): {exc}")


def is_permanent(exc: Exception) -> bool:
    """5xx answers to the login or the address: trying again in a minute cannot help."""
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return exc.smtp_code >= 500
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        return all(code >= 500 for code, _ in exc.recipients.values())
    return False


def port_for(cfg: dict, attempt: int) -> int:
    """The configured port; on every second attempt Gmail's other one."""
    port = cfg["smtp_port"]
    return OTHER_PORT.get(port, port) if attempt % 2 and cfg["smtp_host"] == "smtp.gmail.com" else port


@contextlib.contextmanager
def smtp_session(cfg: dict, pw: str, port: int):
    """A logged-in SMTP connection. An exception gets a .stage: where it broke ("587 로그인")."""
    ctx = ssl.create_default_context()
    stage = "연결"
    try:
        smtp = (smtplib.SMTP_SSL(cfg["smtp_host"], port, context=ctx, timeout=30) if port == 465
                else smtplib.SMTP(cfg["smtp_host"], port, timeout=30))
        with smtp as s:
            if port != 465:
                stage = "STARTTLS"
                s.starttls(context=ctx)
            stage = "로그인"
            s.login(cfg["smtp_user"], pw)
            stage = "발송"
            yield s
    except Exception as exc:
        exc.stage = f"{port} {stage}"
        raise


def describe(exc: Exception) -> str:
    """The error as it may be published: with its stage, without addresses."""
    stage = getattr(exc, "stage", "")
    return mask(f"[{stage}] {exc}" if stage else exc)


def send_session(cfg: dict, pw: str, messages: list, port: int) -> list:
    """One SMTP session. Returns [(to, exception)] of the messages that were not sent."""
    failed, done = [], 0
    try:
        with smtp_session(cfg, pw, port) as s:
            for to, msg in messages:
                try:
                    s.send_message(msg)
                    log(f"발송 성공: {to}")
                except Exception as exc:  # noqa: BLE001 — keep sending to the others
                    exc.stage = f"{port} 발송"
                    log(f"발송 실패: {to} — {describe(exc)}")
                    failed.append((to, exc))
                done += 1
    except Exception as exc:  # noqa: BLE001 — connect/login failed: nobody after `done` got it
        log(f"SMTP 세션 실패: {describe(exc)}")
        failed += [(to, exc) for to, _ in messages[done:]]
    return failed


def smtp_password(cfg: dict) -> tuple:
    """(password, error): the error names what is missing."""
    pw = os.environ.get("GMAIL_APP_PASSWORD", "").strip()
    if cfg.get("smtp_user") and pw:
        return pw, None
    return pw, "SMTP 설정 누락: Secret SMTP_USER(또는 email.json 의 smtp_user) 또는 Secret GMAIL_APP_PASSWORD"


def send_all(cfg: dict, messages: list) -> list:
    """Send [(to, EmailMessage)], retrying transient failures. Returns [(to, error)]."""
    pw, err = smtp_password(cfg)
    if err:
        log(err)
        return [(to, err) for to, _ in messages]
    gave_up, todo, failed = [], messages, []
    for n in range(RUN_TRIES):
        port = port_for(cfg, n)
        if n:
            wait = RUN_TRY_WAIT[n - 1]
            log(f"{wait}초 뒤 {len(todo)}명에게 포트 {port} 로 다시 시도합니다 ({n + 1}/{RUN_TRIES})")
            time.sleep(wait)
        failed = send_session(cfg, pw, todo, port)
        gave_up += [f for f in failed if is_permanent(f[1])]
        failed = [f for f in failed if not is_permanent(f[1])]
        again = {to for to, _ in failed}
        todo = [m for m in todo if m[0] in again]
        if not todo:
            break
    return [(to, describe(exc)) for to, exc in gave_up + failed]


LOGIN_REPORT = """## 📧 다음 마감 알림 메일을 보낼 수 없는 상태입니다

발송 전 점검에서 문제가 발견되었습니다. 메일은 아직 보내지 않았습니다.

{problems}

### 해결 방법
1. `로그인` 단계에서 `535` 오류이면 Gmail 앱 비밀번호가 바뀌었거나 취소된 것입니다. 새로 만들어 저장소
   Secret `GMAIL_APP_PASSWORD` 를 갱신하세요 (Settings → Secrets and variables → Actions).
2. 수신자·발신 계정이 없다고 나오면 Secret `EMAIL_TO`, `SMTP_USER` 를 등록하세요.
3. Actions → **Upcoming deadline email** → Run workflow 에서 **로그인만 점검**을 켜고 실행해 확인합니다.
"""


def check_login(cfg: dict) -> list:
    """Problems that would stop the next send: [] when receivers exist and the login works. Sends nothing."""
    problems = []
    recv = receivers(cfg)
    where = {"secret": "Secret", "file": "data/email.json"}
    log(f"수신자 {len(recv)}명 ({where[cfg['_from']['receivers']]}), 발신 계정 ({where[cfg['_from']['smtp_user']]})")
    if not recv:
        problems.append("수신자 없음: Secret EMAIL_TO 를 등록하세요")
    problems += [f"수신자 목록의 {n}번째 주소 형식이 잘못되어 이 수신자에게는 보내지 못합니다" for n in bad_receivers(cfg)]
    pw, err = smtp_password(cfg)
    if err:
        return problems + [err]
    for n in range(RUN_TRIES):
        if n:
            time.sleep(RUN_TRY_WAIT[n - 1])
        port = port_for(cfg, n)
        try:
            with smtp_session(cfg, pw, port):
                log(f"로그인 성공 (포트 {port})")
            return problems
        except Exception as exc:  # noqa: BLE001 — reported below
            err = describe(exc)
            log(f"로그인 실패: {err}")
            if is_permanent(exc):
                break
    return problems + [err]


def message_id(email: str, today: dt.date) -> str:
    """The same for every retry of one mail, so a mail that arrived although the connection broke right
    after it is recognised as a repeat. A manual run is a mail of its own."""
    run = os.environ.get("GITHUB_RUN_ID", "") if os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch" else ""
    return f"<{today.isoformat()}.{run or 'weekly'}.{receiver_key(email)}@conference-kiise.invalid>"


def build_messages(cfg: dict, items: list, today: dt.date) -> list:
    out = []
    changes = recent_changes(today, cfg["categories"])
    for r in receivers(cfg):
        picked = select(items, today, r["dday"], cfg["categories"])
        if not picked and not cfg.get("send_if_empty", True):
            log(f"{r['email']}: D-{r['dday']} 이내 마감 없음 — 건너뜀")
            continue
        msg = EmailMessage()
        msg["Subject"] = subject_for(picked, today, r["dday"])
        msg["From"] = formataddr((cfg.get("sender_name") or "", cfg.get("sender") or cfg.get("smtp_user") or ""))
        msg["To"] = formataddr((r["name"], r["email"]))
        msg.set_content(text_body(picked, today, r["dday"], cfg, changes))
        msg.add_alternative(html_body(picked, today, r["dday"], cfg, r["name"], changes), subtype="html")
        msg["Message-ID"] = message_id(r["email"], today)
        out.append((r["email"], msg))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--force", action="store_true", help="send now, ignoring the schedule")
    ap.add_argument("--dry-run", action="store_true", help="build messages but do not send")
    ap.add_argument("--preview", help="write the first message's HTML to this path")
    ap.add_argument("--check-login", action="store_true",
                    help="only check the receivers and the SMTP login; sends and records nothing")
    ap.add_argument("--report", help="with --check-login: write the problems (markdown) to this path")
    ap.add_argument("--now", help="override the current time (ISO 8601, for testing)")
    args = ap.parse_args()

    cfg = load_config()
    if args.check_login:
        problems = check_login(cfg)
        for p in problems:
            log(f"문제: {p}")
        if problems and args.report:
            pathlib.Path(args.report).write_text(LOGIN_REPORT.format(
                problems="\n".join(f"- `{p}`" for p in problems)), encoding="utf-8")
        return 1 if problems else 0

    tz = ZoneInfo(cfg["schedule"]["timezone"])
    now = dt.datetime.fromisoformat(args.now).astimezone(tz) if args.now else dt.datetime.now(tz)
    state = load_state()

    slot = latest_slot(now, cfg)
    if not args.force:
        if cfg.get("enabled") is False:
            log("email.json 의 enabled=false — 자동 발송이 꺼져 있습니다.")
            return 0
        if slot is None or now - slot > dt.timedelta(hours=GRACE_HOURS):
            log(f"발송 시각 아님 (now={now:%Y-%m-%d %H:%M %Z}, "
                f"schedule={','.join(cfg['schedule']['days'])} {cfg['schedule']['time']})")
            return 0
        if state.get("last_slot") == slot.isoformat():
            log(f"이미 발송한 회차입니다: {slot.isoformat()}")
            return 0
        if too_soon(pending_retry(state, slot), now):
            log(f"직전 실패 후 {RETRY_GAP_MIN}분이 지나지 않아 재시도를 미룹니다.")
            return 0

    for n in bad_receivers(cfg):
        log(f"수신자 목록의 {n}번째 주소 형식이 잘못되어 건너뜁니다.")
        print(f"::error::Email receiver #{n} has an invalid address and gets no mail")
    unusable = not receivers(cfg) and bad_receivers(cfg)
    if (not cfg.get("receivers") or unusable) and not args.dry_run:   # e.g. the secret was deleted: do not fail silently
        err = "수신자 없음: Secret EMAIL_TO 를 등록하세요"
        log(err)
        record_result(state, slot, now, [], [], args.force)
        state["last_error"] = err
        save_state(state)
        create_issue(f"[Email] 다가오는 마감 이메일 수신자 없음 — {now.date().isoformat()}",
                     "저장소 Secret `EMAIL_TO` 에 수신자를 등록한 뒤, Actions 의 **Upcoming deadline email** "
                     "워크플로를 수동 실행(Run workflow)해 발송하세요.\n")
        return 1

    today = now.date()
    messages = build_messages(cfg, load_items(), today)
    if not args.force:  # a retry goes only to those who have not got this slot's mail
        delivered = pending_retry(state, slot).get("delivered", [])
        messages = [m for m in messages if receiver_key(m[0]) not in delivered]
    log(f"{now:%Y-%m-%d %H:%M %Z} — 수신자 {len(messages)}명에게 발송 준비")
    if args.preview and messages:
        body = messages[0][1].get_body(("html",)).get_content()
        pathlib.Path(args.preview).write_text(body, encoding="utf-8")
        log(f"미리보기 저장: {args.preview}")
    if args.dry_run:
        for to, msg in messages:
            log(f"(dry-run) {to}: {msg['Subject']}")
        return 0
    if not messages:
        log("보낼 메시지가 없습니다.")
        return 0

    first_failure = not pending_retry(state, slot)
    failed = send_all(cfg, messages)
    failed_to = {to for to, _ in failed}
    record_result(state, slot, now, [to for to, _ in messages if to not in failed_to], failed, args.force)
    state["address_source"] = cfg["_from"]
    save_state(state)

    if failed:
        will_retry = bool(pending_retry(state, slot))
        log("이후 실행에서 실패한 수신자에게 자동으로 재시도합니다." if will_retry else "자동 재시도를 하지 않습니다.")
        # one issue when a slot first fails and one when it is given up, not one per retry
        if will_retry and not first_failure and not args.force:
            return 1
        errors = "\n".join(f"- `{err}`" for err in dict.fromkeys(err for _, err in failed))
        create_issue(
            f"[Email] 다가오는 마감 이메일 발송 실패 — {today.isoformat()}",
            "## 📧 다가오는 마감 이메일(Gmail SMTP) 발송 실패\n\n"
            "Gmail 앱 비밀번호(Secret `GMAIL_APP_PASSWORD`) 또는 `data/email.json` 의 "
            "SMTP 설정을 확인한 뒤, Actions 의 **Upcoming deadline email** 워크플로를 "
            "수동 실행(Run workflow)해 다시 발송하세요.\n\n"
            + (f"이 회차는 실패한 수신자에게 최대 {MAX_RUNS}회까지 자동으로 재시도합니다.\n\n" if will_retry
               else "이 발송은 더 이상 자동으로 재시도하지 않습니다.\n\n") +
            "| 항목 | 값 |\n| --- | --- |\n"
            f"| 발생 시각 | {now:%Y-%m-%d %H:%M:%S %Z} |\n"
            f"| SMTP 호스트 | {cfg['smtp_host']}:{cfg['smtp_port']} |\n"
            f"| SMTP 사용자 | {mask(cfg.get('smtp_user'))} |\n"
            f"| 실패 / 대상 수신자 | {len(failed)} / {len(messages)} |\n\n"
            f"### 오류\n{errors}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
