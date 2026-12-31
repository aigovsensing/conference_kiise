#!/usr/bin/env python3
"""Check the data the live site is built from, before it is published.

Commits made by the scheduled workflows do not start the Tests workflow (GitHub
does not trigger workflows for pushes made with the built-in token), so every
workflow runs this script itself right before committing. When it fails nothing is
pushed, the site keeps the last good version and GitHub e-mails about the failed run.

  python3 scripts/validate_site.py             # structure + comparison with HEAD
  python3 scripts/validate_site.py --max-age   # also: are the scheduled updates still running?

If a large removal is intended, commit it by hand; only the automatic commits are blocked.
"""
import argparse
import datetime
import json
import pathlib
import re
import subprocess
import sys

import build_section_pages
from update_deadlines import TIME_ZONES

ROOT = pathlib.Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
ASSETS = {"data": "KIISE_DATA", "deadlines": "KIISE_DEADLINES",
          "korea": "KIISE_KOREA", "publications": "KIISE_PUBLICATIONS"}
MAX_DROP = 0.3            # an automatic update never removes this share of the entries at once
MAX_AGE = {"deadlines": ("updated", 10), "publications": ("retrieved", 40)}   # days (weekly / monthly jobs)


def parse_asset(text: str, name: str) -> dict:
    """The JSON object assigned to window.<name> in a generated asset file."""
    m = re.search(rf"^window\.{name} = (\{{.*\}});\s*\Z", text, re.S | re.M)
    if not m:
        raise ValueError(f"window.{name} = {{…}}; not found")
    return json.loads(m.group(1))


def is_date(value) -> bool:
    try:
        return datetime.date.fromisoformat(value).isoformat() == value
    except (TypeError, ValueError):
        return False


def check_data(d: dict) -> list:
    errs = []
    for r in d.get("records", []):
        if not r.get("abbr") and not r.get("name"):
            errs.append(f"record {r.get('no')}: no name")
        if r.get("grade") not in ("S", "A", "M"):
            errs.append(f"record {r.get('no')}: grade {r.get('grade')!r}")
    if not d.get("records"):
        errs.append("no conference records")
    return errs


def check_deadlines(d: dict) -> list:
    errs, seen = [], set()
    if not is_date(d.get("updated")):
        errs.append(f"bad 'updated' {d.get('updated')!r}")
    if not d.get("items"):
        errs.append("no deadlines")
    for it in d.get("items", []):
        who = f"{it.get('abbr')} {it.get('edition')} {it.get('kind')}"
        if not all(str(it.get(k) or "").strip() for k in ("abbr", "edition", "kind")):
            errs.append(f"{who}: abbr/edition/kind missing")
        if it.get("kind") not in ("초록", "논문"):
            errs.append(f"{who}: unknown kind")
        if not is_date(it.get("date")):
            errs.append(f"{who}: bad date {it.get('date')!r}")
        if it.get("time") and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", it["time"]):
            errs.append(f"{who}: bad time {it['time']!r}")
        if it.get("tz") and it["tz"] not in TIME_ZONES:
            errs.append(f"{who}: unknown tz {it['tz']!r}")
        key = (it.get("cat"), who, it.get("date"))
        if key in seen:
            errs.append(f"{who} {it.get('date')}: listed twice")
        seen.add(key)
    for c in d.get("changes", []):
        if c.get("type") not in ("confirmed", "moved", "new") or not all(
                is_date(v) for v in (c.get("on"), c.get("date"), c.get("from", c.get("date")))):
            errs.append(f"bad change entry {c}")
    return errs


def check_korea(d: dict) -> list:
    errs = [] if d.get("specialWatch") else ["specialWatch is empty"]
    for it in d.get("items", []) + d.get("past", []):
        who = f"{it.get('abbr')} {it.get('edition')}"
        if it.get("country", "KR") not in ("KR", "JP"):
            errs.append(f"{who}: country {it.get('country')!r}")
        dates = [it.get("start"), it.get("end")]
        for v in dates:                        # "" = not announced yet (auto-detected entries)
            if v and not is_date(v):
                errs.append(f"{who}: bad date {v!r}")
        if all(is_date(v) for v in dates) and dates[0] > dates[1]:
            errs.append(f"{who}: starts after it ends")
        if not re.match(r"https?://", it.get("site") or ""):
            errs.append(f"{who}: bad site {it.get('site')!r}")
    return errs


def check_publications(d: dict) -> list:
    errs = [] if is_date(d.get("retrieved")) else [f"bad 'retrieved' {d.get('retrieved')!r}"]
    if not d.get("records"):
        errs.append("no publication records")
    for r in d.get("records", []):
        c = r.get("counts")
        if not isinstance(c, list) or len(c) != len(d.get("years", [])) or \
                not all(isinstance(n, int) and n >= 0 for n in c):
            errs.append(f"{r.get('abbr')}: counts {c!r} do not match years")
    return errs


CHECKS = {"data": check_data, "deadlines": check_deadlines,
          "korea": check_korea, "publications": check_publications}


def size(name: str, d: dict) -> int:
    """Number of entries that must not collapse from one automatic update to the next."""
    if name == "korea":                        # archiving moves entries from items to past
        return len(d.get("items", [])) + len(d.get("past", []))
    return len(d.get("records" if name in ("data", "publications") else "items", []))


def check_drop(name: str, old: dict, new: dict) -> list:
    a, b = size(name, old), size(name, new)
    return [f"entries dropped from {a} to {b}"] if b < a * (1 - MAX_DROP) else []


def check_age(name: str, d: dict, today: datetime.date) -> list:
    if name not in MAX_AGE:
        return []
    field, days = MAX_AGE[name]
    if not is_date(d.get(field)):
        return []                              # already reported by the structure check
    age = (today - datetime.date.fromisoformat(d[field])).days
    return [f"last updated {d[field]} ({age} days ago, limit {days}) — "
            "the scheduled workflow seems to have stopped; check the Actions tab"] if age > days else []


def committed(path: str):
    """File content at HEAD, or None (new file / not a git checkout)."""
    r = subprocess.run(["git", "show", f"HEAD:{path}"], cwd=ROOT, capture_output=True)
    return r.stdout.decode("utf-8") if r.returncode == 0 else None


def check_pages() -> list:
    errs = []
    src = build_section_pages.INDEX.read_text(encoding="utf-8")
    for page, view, section, label in build_section_pages.pages(src):
        path = DOCS / page
        if not path.exists() or path.read_text(encoding="utf-8") != \
                build_section_pages.page_for(src, page, view, section, label):
            errs.append(f"docs/{page} is out of date — run scripts/build_section_pages.py")
    for ref in re.findall(r'(?:src|href)="(assets/[^"?]+)', src):
        if not (DOCS / ref).exists():
            errs.append(f"docs/{ref} is referenced but missing")
    return errs


def check_feeds(items: list) -> list:
    """docs/ics/all.ics must list exactly the published deadlines."""
    path = DOCS / "ics" / "all.ics"
    if not path.exists():
        return ["docs/ics/all.ics is missing — run node scripts/build_feeds.js"]
    text = path.read_text(encoding="utf-8").replace("\n ", "")
    uids = re.findall(r"^UID:(.*)$", text, re.M)
    want = [f"{'misc' if i.get('cat') == 'misc' else 'kiise'}-{i['abbr']}-{i['edition']}-{i['kind']}-{i['date']}"
            "@kiise-dashboard" for i in items]
    plain = [re.sub(r"\\(.)", r"\1", u) for u in uids]
    return [] if sorted(plain) == sorted(want) else \
        ["docs/ics/*.ics do not match deadlines.js — run node scripts/build_feeds.js"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--max-age", action="store_true", help="fail when the scheduled updates have stopped")
    ap.add_argument("--strict", action="store_true",
                    help="outdated calendar feeds are an error, not a warning (Tests workflow)")
    args = ap.parse_args()

    errors, warnings = [], []
    for path in sorted((ROOT / "data").glob("*.json")):
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except ValueError as e:
            errors.append(f"data/{path.name}: {e}")
    for name, var in ASSETS.items():
        rel = f"docs/assets/{name}.js"
        try:
            new = parse_asset((ROOT / rel).read_text(encoding="utf-8"), var)
        except (OSError, ValueError) as e:
            errors.append(f"{rel}: {e}")
            continue
        found = CHECKS[name](new)
        old = committed(rel)
        if old is not None:
            try:
                found += check_drop(name, parse_asset(old, var), new)
            except ValueError:
                pass                           # HEAD itself is broken: this update repairs it
        if name == "deadlines" and not found:
            (errors if args.strict else warnings).extend(check_feeds(new["items"]))
        if args.max_age:
            found += check_age(name, new, datetime.date.today())
        errors += [f"{rel}: {e}" for e in found]
        print(f"{rel}: {size(name, new)} entries, {len(found)} problem(s)")
    errors += check_pages()

    for w in warnings:
        print(f"::warning::{w}")
    for e in errors:
        print(f"::error::{e}")
    print("FAILED — nothing should be published." if errors else "OK")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
