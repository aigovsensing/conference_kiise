/*
 * 관심 학회(⭐)·필터 주소·CSV·데이터 갱신일 계산. DOM 에 의존하지 않는 순수 함수만 둔다
 * (브라우저에서는 window.KIISE_SHARE, Node 에서는 module.exports 로 불러 테스트한다).
 */
(function (root) {
  "use strict";

  /** localStorage 값 → 관심 학회 키 Set. 값이 깨져 있으면 빈 Set. */
  function parseFavs(text) {
    try {
      const list = JSON.parse(text);
      return new Set(Array.isArray(list) ? list.filter((x) => typeof x === "string" && x) : []);
    } catch (_) {
      return new Set();
    }
  }
  /** 기타(misc) 학회는 KIISE 학회와 약칭이 같아도 다른 학회다. */
  const favKey = (abbr, misc) => (misc ? "m:" : "k:") + abbr;

  /**
   * 주소의 ?쿼리에서 필터 값을 읽는다. spec: {이름: 허용 값 배열 | "text" | "flag"}.
   * 허용되지 않은 값은 무시한다(오래된 링크나 잘못된 주소가 빈 화면을 만들지 않게).
   */
  function readQuery(search, spec) {
    const p = new URLSearchParams(search);
    const out = {};
    Object.entries(spec).forEach(([k, rule]) => {
      if (!p.has(k)) return;
      const v = p.get(k);
      if (rule === "flag") { if (v === "1") out[k] = true; }
      else if (rule === "text") { if (v.trim()) out[k] = v.trim().slice(0, 100); }
      else if (rule.includes(v)) out[k] = v;
    });
    return out;
  }

  /** 기본값과 다른 필터만 담은 쿼리 문자열("" 또는 "?a=1&b=2"). 다른 쿼리는 그대로 둔다. */
  function writeQuery(search, values, defaults) {
    const p = new URLSearchParams(search);
    Object.entries(values).forEach(([k, v]) => {
      if (v === defaults[k] || v === "" || v === false || v == null) p.delete(k);
      else p.set(k, v === true ? "1" : v);
    });
    const s = p.toString();
    return s ? "?" + s : "";
  }

  /** 표 → CSV. 엑셀이 한글을 바로 읽도록 BOM 을 붙이고, 수식으로 실행될 수 있는 값은 막는다. */
  function toCSV(rows) {
    const cell = (v) => {
      let s = v == null ? "" : String(v);
      if (/^[=+\-@\t\r]/.test(s)) s = "'" + s;
      return /[",\r\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
    };
    return "\ufeff" + rows.map((r) => r.map(cell).join(",")).join("\r\n") + "\r\n";
  }

  /** 갱신일("YYYY-MM-DD")로부터 지난 일수. 날짜가 아니면 null. */
  function daysSince(date, now) {
    const t = Date.parse(date + "T00:00:00Z");
    return isNaN(t) ? null : Math.max(0, Math.floor((now - t) / 86400000));
  }

  const api = { parseFavs, favKey, readQuery, writeQuery, toCSV, daysSince };
  root.KIISE_SHARE = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
