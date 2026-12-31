#!/usr/bin/env python3
"""Roll the paper-deadline calendar window forward.

Reads data/deadlines.json (canonical deadline seed), projects every entry
forward year by year (same month/day, edition +1) so the calendar always
covers roughly [today - 60 days, today + 400 days], then rewrites:

  - data/deadlines.json        (rolled canonical data)
  - docs/assets/deadlines.js   (asset consumed by the dashboard)
  - docs/index.html            (cache-busting ?v= stamp for deadlines.js)
  - docs/<section>.html        (section pages regenerated from index.html)
  - docs/ics/*.ics             (calendar subscription feeds, by scripts/build_feeds.js)

Dates that became confirmed or moved since the previous run are kept for CHANGE_DAYS in the
"changes" list (shown on the page and in the weekly email). See find_changes().

Deadlines of the 기타(misc) conferences live in the 초록마감/논문마감 columns
of data/misc_sw_conferences_*.csv. They are projected the same way and
merged into deadlines.js only (tagged "cat": "misc"); data/deadlines.json
stays KIISE-only.

Verified dates live in data/deadline_overrides.json. Projection alone is
not enough: real deadlines drift from year to year (MobiSys moved from Dec 1 to
Dec 4, ICME from Dec 5 to Dec 30), and fixing one rolled entry by hand leaves
the old projections of later editions behind, so the weekly roll re-creates
them. An override replaces the stale entry *and its stale projections*, is
shown as 확정, and becomes the anchor that next year's estimate is projected
from. See apply_overrides().

All projected dates are estimates based on the previous cycle; the
dashboard already labels them as such. An entry verified against the
official CFP may carry "status": "confirmed" (shown as 확정); the flag is
dropped when the entry is projected to later years. Run weekly via GitHub Actions
(.github/workflows/update-deadlines.yml) or manually:

  python3 scripts/update_deadlines.py
"""
import csv
import datetime
import json
import pathlib
import re
import shutil
import subprocess

import build_section_pages

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "deadlines.json"
OVERRIDES = ROOT / "data" / "deadline_overrides.json"
MISC_GLOB = "misc_sw_conferences_*.csv"
OUT = ROOT / "docs" / "assets" / "deadlines.js"
INDEX = ROOT / "docs" / "index.html"

PAST_DAYS = 60     # keep this much recent history visible
FUTURE_DAYS = 400  # keep at least ~13 months of upcoming deadlines
OVERRIDE = "override"     # "src" of entries made from data/deadline_overrides.json
SAME_ROUND_DAYS = 21      # a tentative and a confirmed date this close are the same round
CHANGE_DAYS = 90   # how long a confirmed/moved deadline stays in the list of recent changes
# time zones known to TZ_OFFSET in docs/assets/ics.js (it would silently read any other as AoE)
TIME_ZONES = {"AoE", "UTC", "GMT", "KST", "JST", "CET", "CEST", "EST", "EDT", "CST", "CDT", "MST", "MDT", "PST", "PDT"}

JS_HEADER = """\
// 자동 생성 파일 — 직접 수정하지 마세요.
// 원본은 data/deadlines.json 이며 scripts/update_deadlines.py 가 이 파일을 생성합니다.
// (GitHub Actions 가 매주 실행하여 달력 범위를 오늘 기준으로 연장합니다.)
//
// 날짜는 직전 개최 연도 일정을 기반으로 한 "예상치"이므로,
// 실제 마감일은 반드시 각 학회 공식 홈페이지에서 확인해야 합니다.
// abbr 은 docs/assets/data.js 의 약칭과 일치해야 캘린더 칩이 학회 정보와 연결됩니다.
"""


def shift_years(item: dict, years: int) -> dict:
    """Return a copy of item moved forward by N years (edition bumped too)."""
    d = datetime.date.fromisoformat(item["date"])
    try:
        nd = d.replace(year=d.year + years)
    except ValueError:  # Feb 29 on a non-leap target year
        nd = d.replace(year=d.year + years, day=28)
    out = dict(item)
    out["date"] = nd.isoformat()
    out.pop("status", None)  # a projected date is always an estimate
    out.pop("src", None)
    edition = str(item.get("edition", ""))
    if edition.isdigit():
        out["edition"] = str(int(edition) + years)
    return out


def is_official(item: dict) -> bool:
    """Announced by the conference: confirmed, or an override marked tentative (shown as an estimate)."""
    return item.get("status") == "confirmed" or item.get("src") == OVERRIDE


def roll(seed: list, lo: datetime.date, hi: datetime.date) -> list:
    """Project every seed item forward (every N years, default 1) into [lo, hi].

    An edition that is announced is not projected onto again: each announced date takes the place of the
    nearest estimate that last year's rounds would give. (Overrides of past years stay in the file, so the
    old date would otherwise come back next to the confirmed one.)
    """
    groups = {}
    for item in seed:
        groups.setdefault((item.get("cat"), item["abbr"], item["kind"]), []).append(item)

    out = []
    for group in groups.values():
        every = max(int(i.get("every") or 1) for i in group)   # a rolled entry may have lost it
        rounds = {}                            # edition -> [(seed item, years moved)]
        for i in group:
            rounds.setdefault(str(i.get("edition", "")), []).append((i, 0))
        editions = [int(e) for e in rounds if e.isdigit()]
        for e in rounds.keys() - {str(e) for e in editions}:   # no year in it: only the date moves
            rounds[e] = [(i, n) for i, _ in rounds[e] for n in range(0, 100, every)]
        for e in range(min(editions, default=0), max(editions, default=-1) + 100):
            have = rounds.get(str(e), [])
            if not have:
                continue
            known = rounds.get(str(e + every), [])
            ahead = {}                         # projected date -> (seed item, years moved)
            for i, n in have:
                ahead.setdefault(shift_years(i, n + every)["date"], (i, n + every))
            # dates the next edition already has need no projection; only then may the rest be matched
            moved = [i["date"] for i, _ in known if ahead.pop(i["date"], None) is None and is_official(i)]
            for c in sorted(moved):
                if ahead:
                    day = datetime.date.fromisoformat(c)
                    del ahead[min(ahead, key=lambda d: abs(datetime.date.fromisoformat(d) - day))]
            ahead = [x for d, x in ahead.items() if d <= hi.isoformat()]
            if ahead or known:
                rounds[str(e + every)] = known + ahead
        out += [shift_years(i, n) if n else dict(i) for r in rounds.values() for i, n in r]

    seen, items = set(), []
    for it in sorted(out, key=lambda i: (i["date"], i["abbr"], i["kind"], i.get("status") != "confirmed", not is_official(i))):
        key = (it.get("cat"), it["abbr"], it["kind"], it["date"])
        if lo.isoformat() <= it["date"] <= hi.isoformat() and key not in seen:
            seen.add(key)
            items.append(it)
    return items


def load_overrides() -> list:
    """Validated verified-date corrections from data/deadline_overrides.json."""
    if not OVERRIDES.exists():
        return []
    raw = json.loads(OVERRIDES.read_text(encoding="utf-8")).get("items", [])
    out = []
    for n, ov in enumerate(raw, 1):
        for k in ("abbr", "edition", "kind", "date"):
            if not str(ov.get(k, "")).strip():
                raise SystemExit(f"{OVERRIDES.name} #{n}: '{k}' is required")
        try:
            datetime.date.fromisoformat(ov["date"])
        except ValueError:
            raise SystemExit(f"{OVERRIDES.name} #{n} ({ov['abbr']}): bad date {ov['date']!r} (YYYY-MM-DD)")
        if "time" in ov and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(ov["time"])):
            raise SystemExit(f"{OVERRIDES.name} #{n} ({ov['abbr']}): bad time {ov['time']!r} (HH:MM)")
        if "tz" in ov and ov["tz"] not in TIME_ZONES:
            raise SystemExit(f"{OVERRIDES.name} #{n} ({ov['abbr']}): unknown tz {ov['tz']!r}")
        if str(ov.get("every", 1)) not in ("1", "2", "3", "4"):
            raise SystemExit(f"{OVERRIDES.name} #{n} ({ov['abbr']}): bad every {ov['every']!r} (years between editions)")
        out.append(ov)
    return out


def days_between(a: str, b: str) -> int:
    return abs((datetime.date.fromisoformat(a) - datetime.date.fromisoformat(b)).days)


def without_superseded(overrides: list) -> list:
    """Leave out tentative rows that a confirmed row of the same edition has replaced.

    The confirmed row names the tentative date in ``replaces``, or is close to it (rounds of one edition
    are about a month apart or more).
    """
    def round_key(o):
        return o["abbr"], o["kind"], str(o["edition"]), o.get("cat")

    sure = [o for o in overrides if not o.get("tentative")]
    return [o for o in overrides if not (o.get("tentative") and any(
        round_key(s) == round_key(o)
        and (s.get("replaces") == o["date"] or days_between(s["date"], o["date"]) <= SAME_ROUND_DAYS)
        for s in sure))]


def apply_overrides(seed: list, overrides: list, since: str = "") -> list:
    """Replace seed entries by verified dates, together with their stale projections.

    For each override (abbr, kind, edition E, date):
      * the seed entry of the same conference/kind/edition is the base to replace
        (``replaces`` = its old date, only needed when an edition has several
        rounds); if the seed has none for E, the latest earlier edition is the base,
        since that is what would otherwise be projected onto E;
      * the base and every *unconfirmed later edition that is just the base's
        projection* are removed, so nothing stale is re-created by roll();
      * the override is added as a confirmed entry (keeping ``every``/``cat``) and
        becomes the anchor for the following years' estimates.
    Several overrides may describe the rounds of one edition; each keeps its own entry.
    Idempotent: re-applying an override to its own result changes nothing.

    Entries made from an override carry ``src``. When their row was edited, the new row replaces them even
    though ``replaces`` still names the original date; when it was deleted, they become estimates again.
    ``since``: rows before this date have left the calendar, so other rounds are not touched for them.
    """
    def ed(i):
        return int(i["edition"]) if str(i.get("edition", "")).isdigit() else None

    overrides = without_superseded(overrides)
    rows = {(o["abbr"], o["kind"], str(o["edition"]), o["date"]) for o in overrides}
    seed = [dict(i) for i in seed]
    stale = []                                 # made from an override row that is no longer there
    for i in seed:
        if i.get("src") == OVERRIDE and (i["abbr"], i["kind"], str(i["edition"]), i["date"]) not in rows:
            i.pop("src")
            i.pop("status", None)
            stale.append(i)
    for ov in overrides:
        group = [i for i in seed if (i["abbr"], i["kind"]) == (ov["abbr"], ov["kind"])]
        same = [i for i in group if str(i["edition"]) == str(ov["edition"])]
        done = [i for i in same if i["date"] == ov["date"]]
        if done:                               # already applied by an earlier run
            same = done[:1]
        else:                                  # never take over another override's round
            others = {o["date"] for o in overrides if o is not ov and
                      (o["abbr"], o["kind"], str(o["edition"])) == (ov["abbr"], ov["kind"], str(ov["edition"]))}
            free = [i for i in same if i["date"] not in others]
            edited = [i for i in free if any(i is x for x in stale)]
            same = [i for i in free if not ov.get("replaces") or i["date"] == ov["replaces"]]
            if ov["date"] < since:
                same = []
            elif edited and (len(same) != 1 or not ov.get("replaces")):
                same = [min(edited, key=lambda i: days_between(i["date"], ov["date"]))]
            elif ov.get("replaces") and free and not same:
                print(f"::warning::{OVERRIDES.name}: {ov['abbr']} {ov['edition']} {ov['kind']} — no entry on "
                      f"{ov['replaces']} to replace; {', '.join(i['date'] for i in free)} stay(s) as well")
        if len(same) > 1:
            raise SystemExit(f"override {ov['abbr']} {ov['edition']} {ov['kind']}: several rounds in the "
                             f"seed ({', '.join(i['date'] for i in same)}) — set \"replaces\" to the date to change")
        base = same[0] if same else None
        if base is None:
            earlier = [i for i in group if ed(i) is not None and str(ov["edition"]).isdigit()
                       and ed(i) < int(ov["edition"])]
            base = max(earlier, key=ed) if earlier else None
        drop = []
        if base is not None:
            if same or base.get("status") != "confirmed":      # last edition's verified date stays
                drop.append(base)
            for i in group:
                if i is base or ed(i) is None or ed(base) is None or ed(i) <= ed(base):
                    continue
                if i.get("status") != "confirmed" and \
                        i["date"] == shift_years(base, ed(i) - ed(base))["date"]:
                    drop.append(i)             # stale projection of the replaced entry
        new = {"abbr": ov["abbr"], "edition": str(ov["edition"]), "kind": ov["kind"],
               "date": ov["date"], "status": "confirmed", "src": OVERRIDE}
        if ov.get("tentative"):                # official but marked tentative: show it as an estimate
            del new["status"]
        for k in ("cat", "every"):
            if base is not None and k in base:
                new[k] = base[k]
        for k in ("cat", "every"):
            if ov.get(k):
                new[k] = ov[k]
        for k in ("note", "time", "tz"):   # no time/tz means 23:59 AoE
            if ov.get(k):
                new[k] = ov[k]
        seed = [i for i in seed if not any(i is d for d in drop)] + [new]

    def follows(i):                            # last edition's date gives an estimate for this one anyway
        return any((x["abbr"], x["kind"], x.get("cat")) == (i["abbr"], i["kind"], i.get("cat"))
                   and ed(x) is not None and ed(i) is not None and ed(x) < ed(i) for x in seed)

    gone = [i for i in seed if any(i is x for x in stale) and follows(i)]

    def leftover(i):                           # such an entry, or the estimate made from it
        return any(i is g for g in gone) or not is_official(i) and any(
            (g["abbr"], g["kind"], g.get("cat")) == (i["abbr"], i["kind"], i.get("cat"))
            and ed(i) is not None and ed(i) > ed(g) and i["date"] == shift_years(g, ed(i) - ed(g))["date"] for g in gone)

    return [i for i in seed if not leftover(i)]


def split_overrides(overrides: list, kiise_seed: list, misc: list) -> tuple:
    """(kiise overrides, misc overrides): by where the conference lives (or explicit cat)."""
    kiise_abbrs = {i["abbr"] for i in kiise_seed}
    misc_abbrs = {i["abbr"] for i in misc}
    to_misc = [o for o in overrides if o.get("cat") == "misc"
               or (o["abbr"] in misc_abbrs and o["abbr"] not in kiise_abbrs)]
    return [o for o in overrides if o not in to_misc], to_misc


def misc_seed() -> list:
    """Deadline seeds of the 기타 conferences (초록마감/논문마감 columns)."""
    seed = []
    for path in sorted((ROOT / "data").glob(MISC_GLOB)):
        with path.open(encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                row = {k: (v or "").strip() for k, v in row.items()}
                for kind, col in (("초록", "초록마감"), ("논문", "논문마감")):
                    if row.get("약칭") and row.get(col):
                        seed.append({"abbr": row["약칭"], "edition": row["회차"],
                                     "kind": kind, "date": row[col],
                                     "cat": "misc", "every": row.get("주기") or 1})
    return seed


def published() -> list:
    """The deadlines on the site before this run ([] when the file cannot be read)."""
    try:
        text = OUT.read_text(encoding="utf-8")
        return json.loads(text.split("window.KIISE_DEADLINES = ", 1)[1].strip().rstrip(";"))["items"]
    except (OSError, ValueError, LookupError, TypeError):
        return []


def find_changes(old: list, new: list, today: datetime.date, since: str = "") -> list:
    """What people should know about: dates that got confirmed, moved or added as confirmed.

    Estimates that merely follow from another date are left out. A new date is paired with the nearest date that
    disappeared; dates before ``since`` only left the calendar and were not moved.
    """
    if not old:                                # nothing to compare with: do not report everything as new
        return []

    def group(items):
        out = {}
        for i in items:
            out.setdefault((i.get("cat"), i["abbr"], str(i["edition"]), i["kind"]), {})[i["date"]] = i
        return out

    before, changes = group(old), []
    for key, dates in group(new).items():
        was = before.get(key, {})
        gone = [d for d in was if d not in dates and d >= since]
        for date in sorted(dates):
            it = dates[date]
            if date in was:
                kind = "confirmed" if was[date].get("status") != "confirmed" else None
                prev = None
            else:
                prev = min(gone, key=lambda d: days_between(d, date)) if gone else None
                if prev:
                    gone.remove(prev)
                kind = "moved" if prev else "new"
            if kind is None or it.get("status") != "confirmed":
                continue
            c = {"on": today.isoformat(), "type": kind, "abbr": it["abbr"], "edition": str(it["edition"]),
                 "kind": it["kind"], "date": date}
            if prev:
                c["from"] = prev
            if it.get("cat"):
                c["cat"] = it["cat"]
            changes.append(c)
    return changes


def merge_changes(kept: list, found: list, today: datetime.date, items: list = None) -> list:
    """Newest first, without repeats and without entries older than CHANGE_DAYS.

    items: what is published now. Entries whose date was corrected again (no longer confirmed there) are dropped.
    """
    def change_key(c):
        return tuple(c.get(k) for k in ("cat", "abbr", "edition", "kind", "date"))

    if items is not None:
        now = {change_key(dict(i, edition=str(i["edition"]))) for i in items if i.get("status") == "confirmed"}
        kept = [c for c in kept or [] if change_key(c) in now]
    oldest = (today - datetime.timedelta(days=CHANGE_DAYS)).isoformat()
    out, seen = [], set()
    for c in sorted(found + [c for c in kept or [] if c["on"] >= oldest], key=lambda c: c["date"]):
        key = change_key(c)
        if key not in seen:
            seen.add(key)
            out.append(c)
    return sorted(out, key=lambda c: c["on"], reverse=True)


def build_feeds() -> None:
    """Calendar feeds are an extra: a problem there must not hold back the deadline data itself."""
    node = shutil.which("node")
    if not node:
        print("::warning::node not found — docs/ics/*.ics were not updated")
        return
    r = subprocess.run([node, str(ROOT / "scripts" / "build_feeds.js")], capture_output=True, text=True)
    print(r.stdout.strip() if r.returncode == 0 else
          f"::warning::docs/ics/*.ics were not updated: {r.stderr.strip().splitlines()[-1:]}")


def main() -> None:
    today = datetime.date.today()
    lo = today - datetime.timedelta(days=PAST_DAYS)
    hi = today + datetime.timedelta(days=FUTURE_DAYS)

    data = json.loads(SRC.read_text(encoding="utf-8"))
    msd = misc_seed()
    k_ov, m_ov = split_overrides(load_overrides(), data["items"], msd)
    data["items"] = roll(apply_overrides(data["items"], k_ov, lo.isoformat()), lo, hi)
    data["updated"] = today.isoformat()
    items = data["items"]
    misc = roll(apply_overrides(msd, m_ov, lo.isoformat()), lo, hi)
    data["changes"] = merge_changes(data.pop("changes", []), find_changes(
        published(), items + misc, today, lo.isoformat()), today, items + misc)

    SRC.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    out = dict(data, items=[{k: v for k, v in i.items() if k not in ("every", "src")} for i in
                            sorted(items + misc, key=lambda i: (i["date"], i["abbr"], i["kind"]))])
    OUT.write_text(JS_HEADER + "window.KIISE_DEADLINES = "
                   + json.dumps(out, ensure_ascii=False, indent=2) + ";\n",
                   encoding="utf-8")

    html = INDEX.read_text(encoding="utf-8")
    stamp = today.strftime("%Y%m%d")
    html2 = re.sub(r"deadlines\.js\?v=[0-9A-Za-z]+",
                   f"deadlines.js?v={stamp}", html)
    if html2 != html:
        INDEX.write_text(html2, encoding="utf-8")
    build_section_pages.main()   # keep major.html … in sync with index.html
    build_feeds()

    print(f"deadline window: {lo} .. {hi} — {len(items)} items "
          f"({len({i['abbr'] for i in items})} conferences) + 기타 {len(misc)} items "
          f"({len({i['abbr'] for i in misc})} conferences)")


if __name__ == "__main__":
    main()
