#!/usr/bin/env python3
"""Fetch real yearly conference publication counts from the DBLP Search API.

The count is DBLP's number of indexed records in each conference stream/year.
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
    # 다가오는 마감 목록(upcoming.html)에 표시할 추가 학회. DBLP 스트림 이름은 dblp.org/streams/conf/<stream> 기준.
    ("AAAI", "ML", "aaai"),
    ("IJCAI", "ML", "ijcai"),
    ("NeurIPS", "ML", "nips"),
    ("ICLR", "ML", "iclr"),
    ("EMNLP", "NLP", "emnlp"),
    ("NAACL", "NLP", "naacl"),
    ("ICCV", "CV", "iccv"),
    ("WWW", "DM", "www"),
    ("CIKM", "DM", "cikm"),
    ("ICDM", "DM", "icdm"),
    ("WSDM", "DM", "wsdm"),
    ("SIGIR", "DM", "sigir"),
    ("ICDE", "DB", "icde"),
    ("PLDI", "PL", "pldi"),
    ("ASPLOS", "Arch", "asplos"),
    ("MICRO", "Arch", "micro"),
    ("HPCA", "Arch", "hpca"),
    ("SOSP", "OS", "sosp"),
    ("USENIX NSDI", "Net", "nsdi"),
    ("SIGCOMM", "Net", "sigcomm"),
    ("MobiCom", "Net", "mobicom"),
    ("FSE", "SE", "sigsoft"),
    ("ASE", "SE", "kbse"),
    ("IPDPS", "HPC", "ipps"),
    ("NDSS", "Sec", "ndss"),
    ("USENIX Security", "Sec", "uss"),
    ("S&P", "Sec", "sp"),
]
API = "https://dblp.org/search/publ/api"
SOURCE_URL = "https://dblp.org/"
USER_AGENT = "conference-kiise-dashboard/1.0 (https://github.com/leemgs/conference_kiise)"


class DblpBlocked(Exception):
    """DBLP 가 JSON 이 아닌 응답(봇 차단 등)을 계속 돌려줄 때."""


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
            delay = int(error.headers.get("Retry-After", 10 * (attempt + 1)))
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
    for abbr, field, stream in CONFERENCES:
        try:
            counts = []
            for year in YEARS:
                counts.append(fetch_count(stream, year))
                time.sleep(3)  # DBLP asks automated clients to keep request rates low
        except DblpBlocked as error:
            # 차단 상태에서는 나머지 학회도 모두 실패하므로 즉시 중단(이전 값 유지)
            print(f"DBLP 차단 감지 — 수집 중단 ({abbr}): {error}", flush=True)
            raise SystemExit("DBLP 가 요청을 차단했습니다. 기존 데이터를 유지합니다.")
        except Exception as error:  # noqa: BLE001 — 한 학회의 실패가 전체 수집을 막지 않게 한다
            print(f"WARNING {abbr}: {error}", flush=True)
            failed.append(abbr)
            if stream in previous:
                records.append(previous[stream])
            continue
        records.append({"abbr": abbr, "field": field, "stream": stream, "counts": counts})
        print(f"{abbr}: {counts}")
    if not any(r["stream"] not in previous or r["counts"] != previous[r["stream"]]["counts"] for r in records) \
            and len(failed) == len(CONFERENCES):
        raise SystemExit("DBLP 수집이 모두 실패했습니다")
    if failed:
        print(f"수집 실패(이전 값 유지 또는 제외): {', '.join(failed)}")

    today = datetime.date.today().isoformat()
    data = {
        "sample": False,
        "source": "DBLP Computer Science Bibliography",
        "sourceUrl": SOURCE_URL,
        "method": "DBLP Search API conference-stream record count",
        "retrieved": today,
        "years": YEARS,
        "records": records,
    }
    serialized = json.dumps(data, ensure_ascii=False, indent=2)
    DATA_OUT.write_text(serialized + "\n", encoding="utf-8")
    JS_OUT.write_text(
        "// DBLP에서 자동 수집한 실제 등재 레코드 수 — 직접 수정하지 마세요.\n"
        "window.KIISE_PUBLICATIONS = " + serialized + ";\n",
        encoding="utf-8",
    )
    print(f"updated {len(records)} conferences ({YEARS[0]}–{YEARS[-1]}) on {today}")


if __name__ == "__main__":
    main()
