/*
 * 마감 일정 계산 + iCalendar(.ics) 생성. DOM 에 의존하지 않는 순수 함수만 둔다
 * (브라우저에서는 window.KIISE_CAL, Node 에서는 module.exports 로 불러 테스트한다).
 */
(function (root) {
  "use strict";

  // 마감 시각(절대 시각) 계산. 항목에 time("HH:MM")·tz 가 없으면 학회 CFP 관례인
  // AoE(UTC-12) 23:59 로 간주한다.
  const TZ_OFFSET = { AoE: -12, UTC: 0, GMT: 0, KST: 9, JST: 9, CET: 1, CEST: 2,
                      EST: -5, EDT: -4, CST: -6, CDT: -5, MST: -7, MDT: -6, PST: -8, PDT: -7 };

  function deadlineInstant(it) {
    const [y, m, d] = it.date.split("-").map(Number);
    const [hh, mm] = (it.time || "23:59").split(":").map(Number);
    const off = TZ_OFFSET[it.tz || "AoE"];
    return Date.UTC(y, m - 1, d, hh, mm) - (off === undefined ? -12 : off) * 3600000;
  }

  // RFC 5545 TEXT 값 이스케이프
  function escapeText(s) {
    return String(s)
      .replace(/\\/g, "\\\\")
      .replace(/;/g, "\\;")
      .replace(/,/g, "\\,")
      .replace(/\r?\n/g, "\\n");
  }

  function utf8Len(ch) {
    const cp = ch.codePointAt(0);
    return cp < 0x80 ? 1 : cp < 0x800 ? 2 : cp < 0x10000 ? 3 : 4;
  }

  // RFC 5545 줄 접기: 한 줄은 75 옥텟 이하, 이어지는 줄은 공백으로 시작한다.
  // 글자(코드 포인트) 경계에서만 끊어 UTF-8 이 깨지지 않게 한다.
  function foldLine(line) {
    const out = [];
    let cur = "";
    let bytes = 0;
    for (const ch of line) {
      const b = utf8Len(ch);
      if (bytes + b > (out.length ? 74 : 75)) {
        out.push(cur);
        cur = "";
        bytes = 0;
      }
      cur += ch;
      bytes += b;
    }
    out.push(cur);
    return out.join("\r\n ");
  }

  // 밀리초 → UTC 형식 "YYYYMMDDTHHMMSSZ"
  function formatUTC(ms) {
    return new Date(ms).toISOString().replace(/[-:]/g, "").replace(/\.\d{3}Z$/, "Z");
  }

  const HOUR = 3600000;

  const KO_TEXT = {
    calName: "KIISE 학회 마감", misc: "기타",
    summary: (it, estimate) => (estimate ? "[예상] " : "") + `${it.abbr} ${it.edition} ${it.kind} 마감`,
    status: (estimate) => (estimate ? "예상일(직전 연도 일정 기준)입니다. 공식 홈페이지에서 확인하세요." : "확정된 마감일입니다."),
    original: (when) => `원본 마감: ${when}`,
    note: (note) => `비고: ${note}`,
  };

  /**
   * 마감 항목 배열을 VCALENDAR 문자열로 만든다.
   * 각 항목은 마감 시각부터 1시간짜리 일정이며, 하루 전 알림(VALARM)을 단다.
   * 확정이 아닌 항목(status !== "confirmed")은 제목에 [예상]을 붙인다.
   * opts.now: DTSTAMP 기준 시각(ms), opts.calName: 캘린더 이름
   * opts.text: 다른 언어의 문구(KO_TEXT 와 같은 모양). 기본은 한국어
   * opts.refresh: 구독용일 때 다시 읽을 주기(예: "P1D")
   */
  function buildICS(items, opts) {
    opts = opts || {};
    const text = opts.text || KO_TEXT;
    const now = opts.now != null ? opts.now : Date.now();
    const stamp = formatUTC(now);
    const lines = [
      "BEGIN:VCALENDAR",
      "VERSION:2.0",
      "PRODID:-//KIISE dashboard//Paper deadlines//KO",
      "CALSCALE:GREGORIAN",
      "METHOD:PUBLISH",
      "X-WR-CALNAME:" + escapeText(opts.calName || text.calName),
    ];
    if (opts.refresh) {
      lines.push("REFRESH-INTERVAL;VALUE=DURATION:" + opts.refresh, "X-PUBLISHED-TTL:" + opts.refresh);
    }

    (items || []).forEach((it) => {
      const start = deadlineInstant(it);
      const estimate = it.status !== "confirmed";
      const summary = text.summary(it, estimate);
      const desc = [
        text.status(estimate),
        text.original(`${it.date} ${it.time || "23:59"} ${it.tz || "AoE"}`),
        it.note ? text.note(it.note) : "",
      ].filter(Boolean).join("\n");
      const uid = `${it.cat === "misc" ? "misc" : "kiise"}-${it.abbr}-${it.edition}-${it.kind}-${it.date}@kiise-dashboard`;

      lines.push(
        "BEGIN:VEVENT",
        "UID:" + escapeText(uid),
        "DTSTAMP:" + stamp,
        "DTSTART:" + formatUTC(start),
        "DTEND:" + formatUTC(start + HOUR),
        "SUMMARY:" + escapeText(summary),
        "DESCRIPTION:" + escapeText(desc),
        "CATEGORIES:" + escapeText(it.cat === "misc" ? text.misc : "KIISE"),
        "TRANSP:TRANSPARENT",
        "BEGIN:VALARM",
        "ACTION:DISPLAY",
        "DESCRIPTION:" + escapeText(summary),
        "TRIGGER:-P1D",
        "END:VALARM",
        "END:VEVENT",
      );
    });

    lines.push("END:VCALENDAR");
    return lines.map(foldLine).join("\r\n") + "\r\n";
  }

  const api = { TZ_OFFSET, deadlineInstant, escapeText, foldLine, formatUTC, buildICS };
  root.KIISE_CAL = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
