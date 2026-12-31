#!/usr/bin/env python3
"""Fetch real yearly conference publication counts (DBLP + OpenAlex).

Two sources, kept per record ("source"):
  * DBLP  — the 16 KIISE sub-field representatives below. DBLP sometimes serves a
    bot-check page to CI runners; then the previous values are kept.
  * OpenAlex — additional conferences for upcoming.html (OPENALEX below), counted
    by publication year over the listed OpenAlex source ids. Only conferences whose
    OpenAlex coverage was checked against known DBLP numbers are listed.
Counts are the number of indexed records per conference/year (not an official
accepted-paper count).
The generated files intentionally retain source and retrieval metadata so the
dashboard never presents these values as hand-entered or predictive statistics.
"""
import datetime
import http.client
import json
import pathlib
import time
import urllib.parse
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA_OUT = ROOT / "data" / "publications.json"
JS_OUT = ROOT / "docs" / "assets" / "publications.js"

YEARS = list(range(2021, 2026))
CONFERENCES = [
    # KIISE 2024 목록의 16개 소분야를 빠짐없이 대표한다.
    ("ACM CCS", "Sec", "ccs"),
    ("USENIX OSDI", "OS", "osdi"),
    ("IEEE INFOCOM", "Net", "infocom"),
    ("ACM CHI", "CGI", "chi"),
    ("ICSE", "SE", "icse"),
    ("ACM POPL", "PL", "popl"),
    ("SC", "HPC", "sc"),
    ("ISCA", "Arch", "isca"),
    ("STOC", "Alg", "stoc"),
    ("KDD", "DM", "kdd"),
    ("ACL", "NLP", "acl"),
    ("ICML", "ML", "icml"),
    ("ACM SIGMOD", "DB", "sigmod"),
    ("RECOMB", "Bio", "recomb"),
    ("CVPR", "CV", "cvpr"),
    ("ICRA", "Robot", "icra"),
]
API = "https://dblp.org/search/publ/api"
SOURCE_URL = "https://dblp.org/"
USER_AGENT = "conference-kiise-dashboard/1.0 (https://github.com/aigovsensing/conference_kiise)"


# (표시 약칭, 연구 분야, OpenAlex source id 목록) — 2026-12 에 DBLP 수치와 대조해 커버리지가 타당한 학회만 등재.
# 제외(OpenAlex 커버리지 불완전): POPL, PLDI, USENIX NSDI/OSDI, SIGMOD, INFOCOM, ACL.
OPENALEX_API = "https://api.openalex.org/works"
OPENALEX = [
    ("EMNLP", "NLP", ["S4363608991"]),
    ("NAACL", "NLP", ["S4363608774", "S4306420633"]),
    ("IJCAI", "ML", ["S4306419999"]),
    ("AAAI", "ML", ["S4210191458"]),
    ("NeurIPS", "ML", ["S4363606243"]),
    ("ICLR", "ML", ["S4306419637"]),
    ("ICCV", "CV", ["S4363607764"]),
    ("WWW", "DM", ["S7407088480"]),
    ("CIKM", "DM", ["S4393918199"]),
    ("ICDM", "DM", ["S4210214883"]),
    ("WSDM", "DM", ["S4363608885"]),
    ("SIGIR", "DM", ["S4363608773"]),
    ("ICDE", "DB", ["S4210210321"]),
    ("ASPLOS", "Arch", ["S7407086669"]),
    ("MICRO", "Arch", ["S4210171338"]),
    ("HPCA", "Arch", ["S4210184388"]),
    ("SOSP", "OS", ["S7407089168"]),
    ("SIGCOMM", "Net", ["S7407086014"]),
    ("MobiCom", "Net", ["S4363608994"]),
    ("FSE", "SE", ["S4363608883"]),
    ("ASE", "SE", ["S4363608212"]),
    ("IPDPS", "HPC", ["S4210174069"]),
    ("NDSS", "Sec", ["S4306420590"]),
    ("USENIX Security", "Sec", ["S4306421123"]),
    ("S&P", "Sec", ["S4210233669"]),
]


def fetch_openalex(ids: list) -> list:
    query = urllib.parse.urlencode({
        "filter": "primary_location.source.id:" + "|".join(ids)
                  + f",publication_year:{YEARS[0]}-{YEARS[-1]}",
        "group_by": "publication_year",
    })
    request = urllib.request.Request(OPENALEX_API + "?" + query, headers={"User-Agent": USER_AGENT})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                groups = json.load(response)["group_by"]
            by_year = {int(g["key"]): int(g["count"]) for g in groups}
            return [by_year.get(y, 0) for y in YEARS]
        except (urllib.error.URLError, ConnectionError, http.client.HTTPException, ValueError) as error:
            if attempt == 3:
                raise
            time.sleep(10 * (attempt + 1))


class DblpBlocked(Exception):
    """DBLP 가 JSON 이 아닌 응답(봇 차단 등)을 계속 돌려줄 때."""


def retry_delay(header, default: int) -> int:
    """Retry-After 는 초 또는 날짜 형식일 수 있다. 날짜면 기본값을 쓰고, 너무 긴 대기는 5분으로 자른다."""
    return min(int(header), 300) if str(header or "").strip().isdigit() else default


def keep_good(abbr: str, counts: list, old: list) -> list:
    """이전 값의 절반 아래로 줄어든 연도는 이전 값을 유지한다(출처의 일시적 누락으로 그래프가 무너지지 않게)."""
    if not old:
        return counts
    out = [o if n < o * 0.5 else n for n, o in zip(counts, old)]
    if out != counts:
        print(f"WARNING {abbr}: 급감한 값 무시 {counts} → 이전 값 유지 {out}", flush=True)
    return out


def fetch_count(stream: str, year: int) -> int:
    query = f"stream:streams/conf/{stream}: year:{year}:"
    url = API + "?" + urllib.parse.urlencode({"q": query, "format": "json", "h": 0})
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(10):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                payload = json.load(response)
            break
        except json.JSONDecodeError as error:
            # DBLP 가 봇 차단 HTML 등 JSON 이 아닌 응답을 줄 때(실측: 2026-12-02 실패)
            if attempt >= 2:  # 차단은 오래 가므로 길게 매달리지 않는다(최대 3회)
                raise DblpBlocked(str(error))
            delay = 20 * (attempt + 1)
            print(f"DBLP non-JSON response ({error}); retrying in {delay}s", flush=True)
            time.sleep(delay)
        except urllib.error.HTTPError as error:
            if ((error.code != 429 and error.code < 500) or attempt == 9):
                raise
            delay = retry_delay(error.headers.get("Retry-After"), 10 * (attempt + 1))
            print(f"DBLP HTTP {error.code}; retrying in {delay}s", flush=True)
            time.sleep(delay)
        except (urllib.error.URLError, ConnectionError, http.client.HTTPException) as error:
            if attempt == 9:
                raise
            delay = 10 * (attempt + 1)
            print(f"DBLP connection error ({error}); retrying in {delay}s", flush=True)
            time.sleep(delay)
    return int(payload["result"]["hits"]["@total"])


def main() -> None:
    # 이전 수집값(같은 연도 구성일 때만 재사용) — 일부 학회 수집이 실패해도 전체를 버리지 않는다.
    previous = {}
    if DATA_OUT.exists():
        old = json.loads(DATA_OUT.read_text(encoding="utf-8"))
        if old.get("years") == YEARS:
            previous = {r["stream"]: r for r in old.get("records", [])}

    records, failed = [], []
    blocked = False
    for abbr, field, stream in CONFERENCES:
        if blocked:  # 차단 중에는 나머지 DBLP 호출을 건너뛰고 이전 값을 유지
            failed.append(abbr)
            if stream in previous:
                records.append(previous[stream])
            continue
        try:
            counts = []
            for year in YEARS:
                counts.append(fetch_count(stream, year))
                time.sleep(3)  # DBLP asks automated clients to keep request rates low
        except DblpBlocked as error:
            # 차단 상태에서는 나머지 학회도 모두 실패하므로 즉시 중단(이전 값 유지)
            print(f"DBLP 차단 감지 — DBLP 수집 중단 ({abbr}): {error}", flush=True)
            blocked = True
            failed.append(abbr)
            if stream in previous:
                records.append(previous[stream])
            continue
        except Exception as error:  # noqa: BLE001 — 한 학회의 실패가 전체 수집을 막지 않게 한다
            print(f"WARNING {abbr}: {error}", flush=True)
            failed.append(abbr)
            if stream in previous:
                records.append(previous[stream])
            continue
        counts = keep_good(abbr, counts, previous.get(stream, {}).get("counts"))
        records.append({"abbr": abbr, "field": field, "stream": stream, "source": "DBLP", "counts": counts})
        print(f"{abbr}: {counts}")
    for r in records:
        r.setdefault("source", "DBLP")
    if failed:
        print(f"DBLP 수집 실패(이전 값 유지 또는 제외): {', '.join(failed)}")

    oa_ok = 0
    for abbr, field, ids in OPENALEX:
        stream = "openalex:" + "+".join(ids)
        try:
            counts = fetch_openalex(ids)
        except Exception as error:  # noqa: BLE001
            print(f"WARNING OpenAlex {abbr}: {error}", flush=True)
            if stream in previous:
                records.append(previous[stream])
            continue
        counts = keep_good(abbr, counts, previous.get(stream, {}).get("counts"))
        records.append({"abbr": abbr, "field": field, "stream": stream, "source": "OpenAlex", "counts": counts})
        oa_ok += 1
        print(f"{abbr} (OpenAlex): {counts}")
        time.sleep(0.2)
    if not oa_ok and len(failed) == len(CONFERENCES):
        raise SystemExit("DBLP·OpenAlex 수집이 모두 실패했습니다")

    today = datetime.date.today().isoformat()
    data = {
        "sample": False,
        "source": "DBLP Computer Science Bibliography · OpenAlex",
        "sourceUrl": SOURCE_URL,
        "method": "DBLP Search API conference-stream record count; OpenAlex works grouped by publication_year (per-record source)",
        "retrieved": today,
        "years": YEARS,
        "records": records,
    }
    serialized = json.dumps(data, ensure_ascii=False, indent=2)
    DATA_OUT.write_text(serialized + "\n", encoding="utf-8")
    JS_OUT.write_text(
        "// DBLP·OpenAlex에서 자동 수집한 실제 등재 레코드 수 — 직접 수정하지 마세요.\n"
        "window.KIISE_PUBLICATIONS = " + serialized + ";\n",
        encoding="utf-8",
    )
    print(f"updated {len(records)} conferences ({YEARS[0]}–{YEARS[-1]}) on {today}")


if __name__ == "__main__":
    main()
