#!/usr/bin/env python3
"""Roll the paper-deadline calendar window forward.

Reads data/deadlines.json (canonical deadline seed), projects every entry
forward year by year (same month/day, edition +1) so the calendar always
covers roughly [today - 60 days, today + 400 days], then rewrites:

  - data/deadlines.json        (rolled canonical data)
  - docs/assets/deadlines.js   (asset consumed by the dashboard)
  - docs/index.html            (cache-busting ?v= stamp for deadlines.js)
  - docs/<section>.html        (section pages regenerated from index.html)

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

import build_section_pages

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "deadlines.json"
OVERRIDES = ROOT / "data" / "deadline_overrides.json"
MISC_GLOB = "misc_sw_conferences_*.csv"
OUT = ROOT / "docs" / "assets" / "deadlines.js"
INDEX = ROOT / "docs" / "index.html"

PAST_DAYS = 60     # keep this much recent history visible
FUTURE_DAYS = 400  # keep at least ~13 months of upcoming deadlines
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
    edition = str(item.get("edition", ""))
    if edition.isdigit():
        out["edition"] = str(int(edition) + years)
    return out


def roll(seed: list, lo: datetime.date, hi: datetime.date) -> list:
    """Project every seed item forward (every N years, default 1) into [lo, hi]."""
    seen = set()
    items = []
    for item in seed:
        every = int(item.pop("every", 1) or 1)
        n = 0
        while True:
            it = shift_years(item, n) if n else dict(item)
            d = datetime.date.fromisoformat(it["date"])
            if d > hi:
                break
            if d >= lo:
                key = (it["abbr"], it["kind"], it["date"])
                if key not in seen:
                    seen.add(key)
                    items.append(it)
            n += every
    items.sort(key=lambda i: (i["date"], i["abbr"], i["kind"]))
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
        out.append(ov)
    return out


def apply_overrides(seed: list, overrides: list) -> list:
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
    """
    def ed(i):
        return int(i["edition"]) if str(i.get("edition", "")).isdigit() else None

    seed = list(seed)
    for ov in overrides:
        group = [i for i in seed if (i["abbr"], i["kind"]) == (ov["abbr"], ov["kind"])]
        same = [i for i in group if str(i["edition"]) == str(ov["edition"])]
        done = [i for i in same if i["date"] == ov["date"]]
        if done:                               # already applied by an earlier run
            same = done[:1]
        else:                                  # never take over another override's round
            others = {o["date"] for o in overrides if o is not ov and
                      (o["abbr"], o["kind"], str(o["edition"])) == (ov["abbr"], ov["kind"], str(ov["edition"]))}
            same = [i for i in same if i["date"] not in others
                    and (not ov.get("replaces") or i["date"] == ov["replaces"])]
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
            drop.append(base)
            for i in group:
                if i is base or ed(i) is None or ed(base) is None or ed(i) <= ed(base):
                    continue
                if i.get("status") != "confirmed" and \
                        i["date"] == shift_years(base, ed(i) - ed(base))["date"]:
                    drop.append(i)             # stale projection of the replaced entry
        new = {"abbr": ov["abbr"], "edition": str(ov["edition"]), "kind": ov["kind"],
               "date": ov["date"], "status": "confirmed"}
        for k in ("cat", "every"):
            if base is not None and k in base:
                new[k] = base[k]
        if ov.get("cat"):
            new["cat"] = ov["cat"]
        for k in ("note", "time", "tz"):   # no time/tz means 23:59 AoE
            if ov.get(k):
                new[k] = ov[k]
        seed = [i for i in seed if not any(i is d for d in drop)] + [new]
    return seed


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


def main() -> None:
    today = datetime.date.today()
    lo = today - datetime.timedelta(days=PAST_DAYS)
    hi = today + datetime.timedelta(days=FUTURE_DAYS)

    data = json.loads(SRC.read_text(encoding="utf-8"))
    msd = misc_seed()
    k_ov, m_ov = split_overrides(load_overrides(), data["items"], msd)
    data["items"] = roll(apply_overrides(data["items"], k_ov), lo, hi)
    data["updated"] = today.isoformat()
    items = data["items"]
    misc = roll(apply_overrides(msd, m_ov), lo, hi)

    SRC.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    out = dict(data, items=sorted(items + misc,
                                  key=lambda i: (i["date"], i["abbr"], i["kind"])))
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

    print(f"deadline window: {lo} .. {hi} — {len(items)} items "
          f"({len({i['abbr'] for i in items})} conferences) + 기타 {len(misc)} items "
          f"({len({i['abbr'] for i in misc})} conferences)")


if __name__ == "__main__":
    main()
