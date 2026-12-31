# KIISE 우수 SW 국제학술대회 대시보드 (2014 ~ 2024)

한국정보과학회(KIISE)가 선정·발표한 **우수 SW 국제학술대회 목록**을 한눈에 볼 수 있는
정적 웹 대시보드입니다. **2014·2016·2018·2020·2024년** 목록을 연도별로 열람할 수 있으며,
S/A 등급 구성, 대분야(AI·CS)·소분야(16개)별 분포를 시각화하고,
전체 학회 목록을 검색·필터·정렬할 수 있습니다. (기본 화면은 최신 연도)

> **등급 의미** — **S 등급 = 최우수**, **A 등급 = 우수** 국제학술대회를 뜻합니다.
> 여기에 KIISE가 지정하지 않은 일반 해외 학회를 **기타**(참고용)로 함께 보여 주어,
> 대시보드는 **최우수(S) · 우수(A) · 기타** 3개 분류로 구성됩니다.

## 🔗 참고 사이트 (데이터 출처)

- **KIISE 우수 국제학술대회 목록 공식 안내**:
  <https://www.kiise.or.kr/academy/main/getContent.fa?content_no=86&MENU_ID=130500>

원본 데이터는 위 KIISE 공식 안내 페이지 및 연도별 PDF 목록을 정리한 것으로,
`data/excellent_sw_conferences_<연도>.csv` (2014·2016·2018·2020·2024) 파일에 담겨 있습니다.

> **연도별 데이터 안내** — 2014~2020년 원본 PDF에는 대분야(AI/CS)·소분야 분류가 없어,
> 2024년 목록을 기준으로 학회 약칭을 매칭해 분류를 복원했습니다. 2024년 목록에 없는
> 과거 학회는 도메인 지식으로 분류했습니다. 등급(S/A)·학회 목록은 원본 PDF 그대로입니다.

## ✨ 주요 기능

- **요약 통계 타일** — 전체 학회 수, S/A 등급 수, 대분야·소분야 수
- **대분야별 등급 분포** — AI·CS 두 대분야를 S/A 등급으로 나눈 누적 막대 (**호버 툴팁**)
- **등급 구성 도넛** — 전체 학회의 S/A 등급 비율 (**세그먼트 호버 툴팁**)
- **소분야별 학회 수** — 16개 소분야를 대분야(AI/CS) 색상으로 구분한 가로 막대 (내림차순, **호버 툴팁**으로 S/A 내역 표시)
- **연도별 학회 논문 출판 현황** — 연도·연구 분야 필터, 총 논문 수·최다 학회·전년 대비
  요약 카드, 전체 흐름을 비교하는 히트맵과 선택 연도의 상위 10개 학회 가로 막대그래프
  ([DBLP](https://dblp.org/) 학회 스트림의 실제 등재 레코드 수를 매월 자동 갱신하며
  KIISE의 16개 소분야를 모두 지원). 분야 선택 시 요약 카드는 해당 분야만 집계하고,
  히트맵·상위 10개 그래프는 전체 비교를 유지하면서 선택 분야를 강조
- **섹션별 고유 주소** — 대시보드 서브 메뉴가 `#major-card`, `#publication-card` 같은
  주소를 사용하므로 원하는 그래프를 바로 열거나 공유 가능
- **화면별 고유 주소** — 대시보드·개최지별·달력·목록 화면도 각각 `#dashboard`,
  `#korea`, `#calendar`, `#list` 주소로 바로 열거나 공유 가능
- **모든 세부 메뉴 고유 주소** — 한국·일본 개최 현황(`#kr-country-KR`, `#kr-country-JP`),
  마감 캘린더·다가오는 마감(`#deadline-card`, `#upcoming-card`), 학회·삭제 목록
  (`#list-card`, `#deleted-card`)도 주소로 직접 접근 가능
- **🌏 개최지별(한국·일본) 학회 현황** — 개최 장소가 **한국 또는 일본**인 탑티어
  학회를 나라별·연도별로 정리 (학회명·제출마감일·개최지·학회 일정·공식 사이트).
  일본은 한국에서 비행기로 평균 2시간 내외라 가까워, 국내·근거리 개최 학회에
  논문을 제출하면 해외 출장비·이동 부담을 줄일 수 있습니다. ICML·ICLR·AAAI·
  NeurIPS·IJCAI·CVPR·ICCV·ECCV·ACL·EMNLP·NAACL·ICASSP·INTERSPEECH 등 **특별 관리
  대상 13개 학회**는 한국·일본 개최 시 **빨간색**으로 표기
- **학회 목록 표** — 약칭·학회명 검색, **연도**/대분야/등급/소분야 필터, 열 정렬
  - 기본 정렬은 **S 등급 우선**(그다음 번호순)
- **연도 지원** — 여러 연도 CSV를 자동 병합하고 연도 필터 제공 (아래 *데이터 갱신* 참고)
- **제외(삭제) 학회** — 목록에서 빠진 학회를 접이식으로 별도 표시
- **기타(참고용) 학회** — KIISE 비지정 일반 해외 학회·워크숍(`data/misc_sw_conferences_2024.csv`)을
  회색 "기타" 등급으로 표시. 요약 타일·등급 구성·대분야/소분야 차트, 목록(등급 필터 **기타**, 공식 사이트 🔗 링크),
  **달력**(논문 제출 마감 캘린더 · 다가오는 마감, 회색 점선 칩 + S/A/기타 분류 필터)에 반영.
  *이전 대비 변동*과 대시보드 *월별 학회 현황*은 KIISE 지정(S/A) 학회만 집계
- **📅 캘린더 파일(ICS) 내보내기** — 달력의 **📅 ICS** 버튼으로 현재 분류 필터(전체/S/A/기타)에
  맞는 마감 일정을 `.ics` 파일로 저장해 구글·애플·아웃룩 캘린더에 가져올 수 있습니다.
  일정은 마감 시각(1시간)이며 하루 전 알림이 붙고, 예상일은 제목에 `[예상]`이 붙습니다.
- **🔔 캘린더 구독** — **🔔 구독** 버튼의 주소를 구글·애플·아웃룩 캘린더에 등록하면 마감일이 바뀌거나 확정될 때 자동으로 반영됩니다.
  `docs/ics/` 의 분류별 파일(전체·S·A·기타 × 예상 포함·확정만)이며 마감 데이터가 갱신될 때 함께 만들어집니다.
- **🔔 최근 확정·변경된 마감** — 다가오는 마감 위에서 최근 90일 동안 확정되거나 날짜가 바뀐 마감을 볼 수 있고, 최근 7일분은 알림 메일에도 실립니다.
- **⭐ 관심 학회** — 목록·다가오는 마감에서 학회 이름 옆 ☆ 를 누르면 관심 학회로 저장됩니다(이 브라우저에만 저장).
  목록·달력·다가오는 마감을 **⭐ 관심**만 모아 볼 수 있고, 그 상태로 ICS 를 받으면 관심 학회 일정만 담깁니다.
- **✅ 확정만 보기 · 소분야 필터 · 다가오는 마감 검색** — 공식 확인된 마감만 추리거나 소분야·학회명으로 바로 찾기.
  달력에서 **꽉 찬 색 칩은 확정**, **옅은 색 칩은 예상일**입니다. 다가오는 마감도 **⬇️ CSV** 로 저장할 수 있습니다.
- **⏳ 목록의 "다음 마감"** — 학회 목록에서 각 학회의 가장 가까운 마감일·D-day·확정 여부를 바로 보고, 열 제목을 눌러 임박한 순으로 정렬
- **🔗 필터 주소 공유 · ⬇️ CSV** — 필터가 주소에 담겨(예: `conferences.html?grade=S&q=Vision`) 그대로 공유되고,
  지금 보이는 학회 목록 전체를 CSV 로 저장할 수 있습니다.
- **데이터 갱신일 표시** — 마감 데이터가 10일 넘게 갱신되지 않으면 화면에 경고가 나타납니다.
- **📧 다가오는 마감 이메일 알림** — GitHub Actions가 매주 월요일 07:00(KST)에
  ⏳ 다가오는 마감(D-7 이내) 정보를 이메일로 발송. 발송 요일·시각, 수신자, 수신자별
  D-day는 웹페이지 **📧 이메일 발송관리** 메뉴에서 편집하고 GitHub Token으로 바로 커밋
  (아래 *이메일 알림* 참고)
- **라이트/다크 테마**, 반응형(모바일) 지원, 외부 라이브러리 의존성 없음

## 📊 데이터 개요 (연도별)

| 연도 | 전체 | S 등급 (최우수) | A 등급 (우수) |
|------|------|------|------|
| 2014 | 273 | 65 | 208 |
| 2016 | 199 | 65 | 134 |
| 2018 | 196 | 66 | 130 |
| 2020 | 199 | 69 | 130 |
| 2024 | 216 | 73 | 143 |

- 대분야: 2 (AI, CS) · 소분야: 16 · 2024년 제외(삭제): 7
- 기타(참고용, KIISE 비지정): 98개 — `misc_sw_conferences_2024.csv` (2024년 범위로 표시)

`번호(No.)`가 없는 행(제외/연속행)은 활성 목록에서 제외하며, `비고`에 `삭제`가 표시된 학회는
"제외(삭제) 학회" 섹션에 따로 모읍니다.

## 📁 디렉터리 구조

```
.
├── data/
│   ├── excellent_sw_conferences_<연도>.csv # 원본 데이터 (KIISE, 2014·2016·2018·2020·2024)
│   ├── misc_sw_conferences_2024.csv        # 기타(참고용) — KIISE 비지정 해외 학회
│   ├── email.json                          # 마감 알림 메일 설정 (일정·D-day)
│   └── email_state.json                    # 마지막 발송 회차 (Actions 가 자동 기록)
├── scripts/
│   ├── build_data.py                        # CSV → docs/assets/data.js 생성기
│   ├── send_upcoming_email.py               # 다가오는 마감 이메일 발송
│   ├── precheck_deadlines.py                # 발송 전날 예상일 점검 이슈 생성
│   └── validate_site.py                     # 게시 전 데이터 검증 (자동 커밋 직전·CI)
├── .github/scripts/                         # 워크플로 공용 스크립트 (커밋·푸시, 이슈 알림, 개최지 후보 PR)
├── docs/                                     # GitHub Pages 배포 폴더
│   ├── index.html                            # 대시보드 페이지
│   ├── dashboard.html · korea.html · …       # 메뉴별 페이지 20개 (index.html 에서 자동 생성)
│   ├── data/
│   │   └── excellent_sw_conferences_2024.csv # 원본 사본(참고용)
│   └── assets/
│       ├── style.css                         # 스타일 (라이트/다크)
│       ├── ics.js                            # 마감 일정 계산 · .ics 생성 (순수 함수)
│       ├── share.js                          # 관심 학회 · 필터 주소 · CSV (순수 함수)
│       ├── app.js                            # 차트·표·필터 로직 (vanilla JS)
│       ├── email-admin.js                    # 📧 이메일 발송관리 (email.json 편집·커밋)
│       └── data.js                           # 자동 생성 (window.KIISE_DATA)
├── tests/                                   # 단위 테스트 (아래 *테스트* 참고)
└── README.md
```

## 🧪 테스트

`main` 푸시와 PR마다, 그리고 매주 수요일에 GitHub Actions(`tests.yml`)가 자동으로 실행합니다.

```bash
python3 -m unittest discover -s tests -v
node --test tests/*.test.js
python3 scripts/validate_site.py
node tests/browser/smoke.mjs      # Chrome 필요 (다른 위치면 CHROME=/path/to/chrome)
```

- `test_scheduled_scripts.py` — 예약 실행되는 스크립트를 저장소 사본에서 네트워크 없이 실제로 돌립니다. 마감 갱신은 날짜를 2년 뒤까지 옮겨 가며 확인
- `browser/smoke.mjs` — 실제 Chrome 으로 모든 페이지를 한국어 데스크톱과 영어 다크 휴대폰 화면(390·360·320px)으로 열어 스크립트 오류, 없는 파일,
  가로 스크롤, 글자와 바탕의 명도 대비(4.5:1), 입력칸 이름, 필터·정렬·ICS·CSV·구독 동작을 확인합니다. 인터넷에는 접속하지 않습니다
- `test_workflows.py` — 실행 일정이 바뀌지 않았는지 확인하고, 커밋·푸시 충돌, Issues 꺼짐, PR 생성 실패 상황을 재현

## 🤖 자동 실행 (GitHub Actions)

| 워크플로 | 실행 시각 (KST) | 하는 일 |
|---|---|---|
| `update-deadlines.yml` | 매주 월 03:00 · 정정 파일 커밋 시 | 마감 달력 갱신 |
| `upcoming-deadline-email.yml` | 매시 점검 (기본 발송: 월 07:00) | 마감 알림 메일 |
| `deadline-precheck.yml` | 매일 09:17 · 15:17 · 21:17 | 발송 전날 예상일·메일 로그인 점검 |
| `korea-scan.yml` | 매주 화 05:00 | 한국·일본 개최 후보 스캔 |
| `korea-monthly-check.yml` | 매월 2일 04:00 | 지난 학회 보관 · 점검 목록 |
| `update-publications.yml` | 매월 2일 03:30 | 등재 논문수 갱신 |
| `tests.yml` | 푸시 · PR · 매주 수 10:40 | 테스트 · 브라우저 점검 · 데이터 검증 · 자동 갱신이 멈췄는지 확인 |

- **깨진 데이터는 게시되지 않습니다.** 데이터를 갱신하는 워크플로는 커밋 직전에 `validate_site.py` 로 형식 오류와
  항목 급감(30% 초과)을 확인합니다. 실패하면 라이브 사이트는 직전 정상 상태로 남고 GitHub 가 실패 메일을 보냅니다.
- **동시에 푸시해도 결과를 잃지 않습니다.** 그사이 `main` 이 바뀌면 다시 맞춰 최대 6회 푸시합니다. 같은 줄을 고쳐 충돌하면
  덮어쓰지 않고 실패로 끝나므로, 해당 워크플로를 다시 실행하면 됩니다.
- **Issues 가 꺼져 있으면** 점검 내용은 해당 실행의 *Summary* 에만 남습니다. 알림을 받으려면 *Settings → General → Features* 에서 켜세요.
- Actions 버전은 Dependabot 이 매월 확인해 PR 로 제안합니다.

## 🚀 로컬 실행

정적 사이트이므로 별도 빌드 없이 바로 열 수 있습니다.

```bash
# 방법 1) 로컬 서버로 실행
python3 -m http.server 8000 --directory docs
# 브라우저에서 http://localhost:8000 접속

# 방법 2) 파일로 바로 열기 (data.js를 script로 로드하므로 file:// 도 동작)
open docs/index.html      # macOS
xdg-open docs/index.html  # Linux
```

## 🔄 데이터 갱신 · 연도 추가

원본 CSV를 수정한 뒤 빌드 스크립트를 실행하면 대시보드가 읽는 `docs/assets/data.js`가
다시 생성됩니다.

```bash
python3 scripts/build_data.py
# → docs/assets/data.js 갱신
```

**기타(참고용) 학회 갱신**: `data/misc_sw_conferences_2024.csv` 에 행을 추가·수정한 뒤
`python3 scripts/build_data.py && python3 scripts/update_deadlines.py` 를 실행합니다.

| 컬럼 | 설명 |
|---|---|
| `번호` | `2024-M-001` 형식 (연도는 번호 → 파일명 순으로 추출) |
| `대분야`, `소분야` | KIISE 목록과 같은 코드 (AI/CS, ML·NLP·CV·Net·SE …) |
| `약칭`, `학회명`, `공식사이트` | 약칭은 KIISE 학회 약칭과 겹치지 않게 (예: `CVPR Workshops`) |
| `등급` | 항상 `기타` (대시보드 내부 코드 `M`) |
| `회차`, `초록마감`, `논문마감` | 직전 회차와 그 마감일(YYYY-MM-DD). 비워 두면 달력에 표시되지 않음 |
| `주기` | 개최 주기(년). 비우면 매년, 격년 학회는 `2` (예: ASRU, ICCV Workshops) |
| `비고` | 워크숍 소속 등 메모 |

마감일은 `update_deadlines.py` 가 KIISE 마감과 같은 방식으로 매년(또는 `주기`마다) 앞으로 투영해
`docs/assets/deadlines.js` 에만 `"cat": "misc"` 로 합칩니다 (`data/deadlines.json` 은 KIISE 전용 유지).
주간 GitHub Actions(`update-deadlines.yml`)가 자동으로 같은 작업을 수행합니다.

**마감일이 실제 공지와 다를 때 (확정 날짜 정정)**: 달력의 마감일은 직전 연도 일정을 +1년 밀어 만든
**예상일**(화면의 "예상" 표시)입니다. 실제 마감은 해마다 달라지므로(예: MobiSys 12/1 → 12/4,
ICME 12/5 → 12/30) 어긋날 수 있고, 시드(`data/deadlines.json`)의 `status: "confirmed"` 항목만 확정입니다.
`deadlines.json` 의 한 항목만 고치면 매주 자동 갱신이 이전 예상일에서 파생된 **다음 회차 항목을 다시 만들어**
같은 학회가 두 번 나타나므로, 정정은 `data/deadline_overrides.json` 에 적으세요.

```json
{ "items": [ { "abbr": "MobiSys", "edition": "2027", "kind": "논문", "date": "2026-12-04" } ] }
```

격년 학회는 `"every": 2` 를 함께 적습니다. 지난 회차의 항목은 다음 예상일의 기준이 되므로 지우지 않아도 됩니다.
공식 사이트가 "잠정(tentative)"이라고 밝힌 날짜는 `"tentative": true` 를 적으면 날짜는 반영하되 계속 **예상**으로 표시합니다.
나중에 확정되면 `tentative` 를 지우고 날짜를 고치거나, 확정 항목을 새로 추가하세요(잠정 항목은 자동으로 빠집니다).
이미 반영된 항목의 `date` 를 다시 고치거나 항목을 지워도 됩니다. 고치면 옛 날짜가 바뀌고, 지우면 **예상**으로 돌아갑니다.
`python3 scripts/update_deadlines.py` (또는 주간 Actions)가 해당 항목과 그 오래된 후속 예상일을 지우고,
이 날짜를 **확정**으로 표시하며, 내년 예상일도 이 날짜에서 다시 계산합니다. 기타(참고용) 학회도 같은 파일을
씁니다. 한 회차에 라운드가 여러 개(VLDB 등)면 바꿀 기존 날짜를 `"replaces": "2026-12-01"` 로 지정해야 하며,
지정하지 않으면 에러로 알려 줍니다. 마감 시각이 AoE 23:59 가 아니면 `"time": "22:00", "tz": "UTC"` 를 함께 적으세요.

**메일의 예상일 표시와 일요일 사전 점검**: 알림 메일은 마감을 **✅ 확정**과 **⚠️ 예상일(공식 사이트 확인 필요)**
두 구역으로 나눠 보여주고, 예상일에는 경고 배너와 항목별 **공식 CFP 확인** 링크를 붙입니다.
또한 `deadline-precheck.yml` 이 발송 전날(기본: 일요일 09:17 KST, 지연에 대비해 15:17·21:17에도 재시도)
`scripts/precheck_deadlines.py` 로 **다음 메일에 들어갈 예상일과 30일 이내의 예상일 목록**을 `deadline-check` 라벨의 GitHub 이슈로
올립니다(GitHub 가 소유자에게 알림 메일을 보냄. 저장소 *Settings → General → Features* 의 **Issues** 가 켜져 있어야 합니다). 이슈의 CFP 링크로 실제 날짜를 확인하고, 함께 올라온 JSON 초안을
`data/deadline_overrides.json` 에 붙여 커밋하면 달력 데이터가 즉시(`update-deadlines.yml` push 트리거) 다시 만들어져
월요일 메일에 **확정**으로 나갑니다. 예상일이 없는 주에는 이슈를 만들지 않고, 같은 회차는 한 번만 만들며,
이전 회차의 열린 이슈는 자동으로 닫습니다. 발송 요일·시각은 `data/email.json` 을 따릅니다.

```bash
# 로컬 미리보기 (이슈를 만들지 않고 파일만 씁니다)
python3 scripts/precheck_deadlines.py --force --out-dir /tmp/precheck
```

**한국·일본 개최 학회 갱신**: 새 학회의 한국·일본 개최가 발표되면
`data/korea_conferences.json` 의 `items` 에 항목을 추가(개최 국가는
`"country": "KR"` 또는 `"JP"`)한 뒤 `python3 scripts/build_korea.py` 를 실행하면
대시보드가 읽는 `docs/assets/korea.js` 가 다시 생성됩니다. (특별 관리 대상 학회
목록은 같은 파일의 `specialWatch` 에서 관리하며, 두 나라 공통으로 적용됩니다.)

한국·일본 개최 데이터는 GitHub Actions 두 개가 **반자동**으로 관리합니다. 스캔이
새 학회를 감지하면 후보 항목을 채운 PR 을 자동으로 열고, 관리자는 **PR 을
검토한 뒤 머지만 하면** 라이브 대시보드에 반영됩니다. (검증 안 된 정보가 곧바로
게시되지 않도록 PR 이 검수 게이트 역할을 합니다.)

| 워크플로 | 주기 | 하는 일 |
|---|---|---|
| `korea-scan.yml` | 매주 화요일(KST) | 연도별 URL 을 가진 15개 학회 공식 사이트를 스캔해 한국·일본 개최 신호(Seoul·COEX·Tokyo·Osaka 등)를 감지하면, 개최지·개최일·**국가**를 최선을 다해 추출한 후보 항목을 만들어 `korea-auto` 라벨 **PR** 을 자동 생성. 머지하면 반영, 오탐이면 PR 을 닫으면 됨(다시 제안되지 않음) |
| `korea-monthly-check.yml` | 매월 2일(KST) | 종료 후 60일 지난 학회를 `past` 로 보관하고, 특별 관리 13개 학회(단일 랜딩 페이지라 스캔이 어려운 AAAI·IJCAI 포함)의 개최지(한국/일본) 발표 확인 체크리스트를 `korea-check` 라벨 이슈로 생성 |

자동 감지된 항목은 개최지·개최일이 부정확할 수 있어 대시보드에서 **`🔎 검토중`**
배지로 표시됩니다. 머지 후 공식 정보를 최종 확인했으면 `data/korea_conferences.json`
에서 해당 항목의 `needsReview` 를 `false` 로 바꾸고 마감일을 채운 뒤 다시 빌드하세요.

**다른 연도 추가**: `data/` 폴더에 동일한 컬럼 형식의
`excellent_sw_conferences_2025.csv` 같은 파일을 넣고 위 스크립트를 다시 실행하면 됩니다.
빌드 스크립트가 `data/excellent_sw_conferences_*.csv` 를 모두 자동 병합하고, 각 학회의
연도는 `번호`(예: `2025-S-001`) 또는 파일명에서 추출합니다. 대시보드 상단 필터에
**연도 선택**이 자동으로 나타납니다.

## 🔗 메뉴별 페이지 주소

상단 메인 메뉴와 각 화면의 서브 메뉴는 모두 고유한 페이지 주소를 가집니다.

| 메인 메뉴 | 주소 | 서브 메뉴 → 주소 |
|---|---|---|
| 📊 대시보드 | `dashboard.html` | 📊 대분야별 등급 분포 `major.html` · 🍩 등급 구성 `grade.html` · 📶 소분야별 학회 수 `subfield.html` · 📚 연도별 논문 출판 현황 `publications.html` · 📅 월별 학회 현황 `monthly.html` · 🔄 이전 대비 변동 `changes.html` |
| 🌏 개최지별(한국/일본) | `korea.html` | 🇰🇷 한국 개최 학회 현황 `hosted-korea.html` · 🇯🇵 일본 개최 학회 현황 `hosted-japan.html` |
| 📅 달력 | `calendar.html` | 📅 논문 제출 마감 캘린더 `deadlines.html` · ⏳ 다가오는 마감 `upcoming.html` |
| 📋 목록 | `list.html` | 📋 학회 목록 `conferences.html` · 🗑️ 제외(삭제)된 학회 `removed.html` |
| 📧 이메일 발송관리 | `email.html` | ⏰ 발송 일정 · D-day `email-schedule.html` · 👥 수신자 관리 `email-recipients.html` · ⚙️ GitHub Token 관리 `email-github.html` |

이 페이지들은 `docs/index.html` 에서 자동 생성되므로 직접 수정하지 말고,
`index.html` 을 고친 뒤 아래 스크립트를 실행하세요. (기존 `#korea`, `#major-card` 형식 링크도 새 주소로 자동 전환됩니다.)

```bash
python3 scripts/build_section_pages.py
```

이 스크립트는 `docs/assets` 의 스크립트·스타일 주소에 붙는 `?v=` 값도 파일 내용으로 자동 계산합니다.
`docs/assets` 의 코드를 고친 뒤에도 실행해야 방문자가 옛 파일을 보지 않습니다(누락하면 Tests 가 실패합니다).

## 📧 다가오는 마감 이메일 알림

[⏳ 다가오는 마감](https://aigovsensing.github.io/conference_kiise/upcoming.html) 정보를
GitHub Actions(`.github/workflows/upcoming-deadline-email.yml`)가 Gmail SMTP로 발송합니다
(발송 방식은 [leemgs/stock-alert](https://github.com/leemgs/stock-alert) 와 동일).
기본 설정은 **매주 월요일 07:00 KST, D-7 이내 마감**입니다.

1. **Secret 등록** — 저장소 *Settings → Secrets and variables → Actions* 에
   아래 세 개를 추가합니다. 저장소가 공개이므로 주소는 파일이 아니라 Secret에 둡니다.

   | Secret | 값 |
   | --- | --- |
   | `GMAIL_APP_PASSWORD` | Gmail [앱 비밀번호](https://myaccount.google.com/apppasswords) |
   | `SMTP_USER` | 발신 Gmail 주소 |
   | `EMAIL_TO` | 수신자 목록. `a@example.com, b@example.com`(쉼표·세미콜론·줄바꿈으로 구분) 또는 `[{"email": "a@example.com", "name": "홍길동", "dday": 14}]` |
2. **설정** — `data/email.json` (stock-alert 의 `data/email.json` 형식 + 일정/D-day 확장)

   ```json
   {
     "enabled": true,
     "smtp_host": "smtp.gmail.com", "smtp_port": 587,
     "schedule": { "timezone": "Asia/Seoul", "days": ["MON"], "time": "07:00" },
     "dday": 7,
     "categories": ["S", "A", "M"],
     "send_if_empty": true,
     "page_url": "https://aigovsensing.github.io/conference_kiise/upcoming.html"
   }
   ```

   - `dday` — 오늘(D-Day)부터 D-N일 이내 마감을 메일에 포함. 수신자별 `dday` 가 있으면 우선
   - 수신자마다 메일을 따로 보내므로 서로의 주소가 노출되지 않습니다
   - Secret `EMAIL_TO`·`SMTP_USER` 가 없으면 이 파일의 `receivers`·`smtp_user` 를 대신 읽습니다(이전 방식, 주소가 공개됨).
     어느 쪽을 썼는지는 `data/email_state.json` 의 `address_source` 에 남고, 실행 로그의 주소는 가려서 출력합니다
3. **웹에서 관리** — 상단 메뉴 **📧 이메일 발송관리**(`email.html`)에서 발송 요일·시각,
   기본 D-day 등을 편집하고, *⚙️ GitHub Token 관리*의
   Personal Access Token으로 `data/email.json` 에 바로 커밋합니다. 토큰은
   [Fine-grained](https://github.com/settings/personal-access-tokens/new) 로 이 저장소만 선택하고
   **Contents: Read and write** 를 부여하세요(🧪 *지금 로그인 테스트* 버튼으로 토큰 로그인·저장소 쓰기 권한을 바로 확인할 수 있습니다).
   토큰은 서버로 보내지 않고 GitHub API 호출에만 쓰이며, “기억하기”를 켠 경우에만 이 브라우저에 저장됩니다.
   수신자는 *👥 수신자 관리*에서 편집한 뒤 📋 *EMAIL_TO 값 복사* 로 Secret에 붙여 넣습니다. Secret은 다시 읽을 수
   없으므로 목록은 편집한 브라우저에만 남습니다.

일정을 워크플로 파일에 고정하지 않도록 워크플로는 **매시 5분**에 실행되고,
스크립트가 `email.json` 의 일정 시각이 지났고(**최대 18시간 이내**) 아직 보내지 않은 회차일 때만
발송한 뒤 `data/email_state.json` 에 기록합니다. GitHub 는 스케줄 실행을 수 시간 늦추거나
건너뛰는 일이 잦아(실측: 4~11시간 간격), 기본 일정(월 07:00 KST) 직후인 **월 07:05 · 07:35 · 08:05 KST**
에 추가 실행도 걸어 두었습니다. 같은 회차는 한 번만 발송되며, 지연되면 월요일 낮에 도착할 수 있습니다.

발송에 실패하면 한 번의 실행 안에서 3번까지 다시 접속하고, 그래도 안 되면 이후 실행이 같은 회차를
**못 받은 수신자에게만** 재시도합니다(45분 이상 간격, 회차당 최대 4회 실행, 18시간 이내).
처음 실패했을 때와 재시도를 모두 소진했을 때 이슈가 자동 등록되며,
Actions 탭에서 *Run workflow* 로 수동 실행하면 일정과 관계없이 즉시 발송합니다.
재시도할 때마다 Gmail 포트를 587 ↔ 465 로 바꿔 보고, 실패 기록에는 어느 단계(연결·STARTTLS·로그인·발송)에서 끊겼는지 남습니다.

**발송 전날 로그인 점검**: `deadline-precheck.yml` 이 발송 30시간 이내에 수신자 설정과 Gmail 로그인을 미리 확인합니다(메일은 보내지 않음).
비밀번호가 만료됐거나 Secret 이 없으면 `email-login` 이슈를 만들고 실행을 실패로 끝내므로 월요일 전에 고칠 수 있습니다.
직접 확인하려면 *Run workflow* 에서 **로그인만 점검**을 켜고 실행하세요.

```bash
# 로컬 미리보기 (메일을 보내지 않음)
python3 scripts/send_upcoming_email.py --force --dry-run --preview /tmp/mail.html
```

> ⚠️ `data/email.json` 은 공개 파일입니다. 수신자·발신 주소를 적지 말고 Secret을 사용하세요.

## 🌐 GitHub Pages 배포

저장소 **Settings → Pages** 에서 소스를 `main` 브랜치의 `/docs` 폴더로 지정하면
`https://<user>.github.io/<repo>/` 주소로 대시보드가 게시됩니다.

## 🎨 색상 팔레트

접근성(색각 이상 안전)을 고려한 팔레트를 사용합니다.

- CS = 파랑 `#2a78d6`, AI = 초록 `#008300`
- S 등급(최우수) = 진한 파랑, A 등급(우수) = 옅은 파랑 (등급 서열을 명도로 표현)
- 라이트/다크 테마 각각 별도 스텝으로 검증된 값을 사용

## 📄 라이선스 · 고지

본 대시보드는 **비공식 참고용**입니다. 등급·목록의 최종 기준은 반드시
[KIISE 공식 자료](https://www.kiise.or.kr/academy/main/getContent.fa?content_no=86&MENU_ID=130500)를
확인하시기 바랍니다.
