// docs/assets/share.js 단위 테스트.  실행: node --test tests/share.test.js
"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");

const { parseFavs, favKey, readQuery, writeQuery, toCSV, daysSince } =
  require(path.join(__dirname, "..", "docs", "assets", "share.js"));

test("관심 학회: 저장값이 없거나 깨져도 빈 목록으로 시작한다", () => {
  for (const bad of [null, undefined, "", "{", "{}", "3"]) assert.equal(parseFavs(bad).size, 0);
  assert.deepEqual([...parseFavs('["k:CVPR", 1, "", "m:X"]')], ["k:CVPR", "m:X"]);
});

test("관심 학회: 기타 학회와 KIISE 학회는 약칭이 같아도 구분한다", () => {
  assert.notEqual(favKey("X", true), favKey("X", false));
});

test("필터 주소: 허용된 값만 읽는다", () => {
  const spec = { grade: ["S", "A"], q: "text", fav: "flag" };
  assert.deepEqual(readQuery("?grade=S&q=%20vision%20&fav=1&x=1", spec), { grade: "S", q: "vision", fav: true });
  assert.deepEqual(readQuery("?grade=Z&q=&fav=yes", spec), {});
});

test("필터 주소: 기본값은 빼고 쓰며, 다시 읽으면 같다", () => {
  const defaults = { grade: "ALL", q: "", fav: false };
  assert.equal(writeQuery("", defaults, defaults), "");
  assert.equal(writeQuery("?grade=S", defaults, defaults), "");
  const s = writeQuery("?utm=a", { grade: "S", q: "보안 & AI", fav: true }, defaults);
  assert.deepEqual(readQuery(s, { grade: ["S"], q: "text", fav: "flag", utm: "text" }),
    { grade: "S", q: "보안 & AI", fav: true, utm: "a" });
});

test("CSV: 따옴표·쉼표·줄바꿈을 감싸고 수식 실행을 막는다", () => {
  assert.equal(toCSV([["약칭", "이름"], ["A,B", 'say "hi"'], ["=1+1", null]]),
    '\ufeff약칭,이름\r\n"A,B","say ""hi"""\r\n\'=1+1,\r\n');
});

test("데이터 갱신일로부터 지난 일수", () => {
  const now = Date.UTC(2027, 0, 11, 5);
  assert.equal(daysSince("2027-01-01", now), 10);
  assert.equal(daysSince("2027-01-12", now), 0);     // 시간대 차이로 하루 앞서도 음수가 되지 않는다
  assert.equal(daysSince(undefined, now), null);
});
