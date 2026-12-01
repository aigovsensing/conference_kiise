// docs/assets/ics.js 단위 테스트.  실행: node --test tests/
"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");

const { deadlineInstant, escapeText, foldLine, buildICS } =
  require(path.join(__dirname, "..", "docs", "assets", "ics.js"));

const octets = (s) => Buffer.byteLength(s, "utf8");

test("기본 마감 시각은 AoE 23:59 (UTC 다음 날 11:59)", () => {
  const ms = deadlineInstant({ date: "2026-10-01" });
  assert.equal(new Date(ms).toISOString(), "2026-10-02T11:59:00.000Z");
});

test("KST 로 적힌 마감은 UTC+9 를 빼서 계산", () => {
  const ms = deadlineInstant({ date: "2026-10-01", time: "23:59", tz: "KST" });
  assert.equal(new Date(ms).toISOString(), "2026-10-01T14:59:00.000Z");
});

test("TEXT 이스케이프: 쉼표·세미콜론·역슬래시·줄바꿈", () => {
  assert.equal(escapeText("a,b;c\\d\ne"), "a\\,b\\;c\\\\d\\ne");
});

test("긴 줄은 75 옥텟 이하로 접히고, 펼치면 원문과 같다", () => {
  const long = "마감 일정 ".repeat(40) + "ABC".repeat(30);
  const folded = foldLine(long);
  for (const line of folded.split("\r\n")) {
    assert.ok(octets(line.replace(/^ /, "")) <= 74, `too long: ${line}`);
  }
  assert.equal(folded.split("\r\n").map((l, i) => (i ? l.slice(1) : l)).join(""), long);
});

test("확정 항목과 예상 항목의 제목 표시가 다르다", () => {
  const ics = buildICS([
    { abbr: "AAA", edition: "2027", kind: "논문", date: "2026-10-01", status: "confirmed" },
    { abbr: "BBB", edition: "2027", kind: "논문", date: "2026-10-05" },
  ], { now: Date.UTC(2026, 11, 1) });
  assert.match(ics, /SUMMARY:AAA 2027 논문 마감\r\n/);
  assert.match(ics, /SUMMARY:\[예상\] BBB 2027 논문 마감\r\n/);
});

test("각 일정은 1시간짜리이며 하루 전 알림을 가진다", () => {
  const ics = buildICS([{ abbr: "AAA", edition: "2027", kind: "초록", date: "2026-10-01", status: "confirmed" }],
    { now: Date.UTC(2026, 11, 1) });
  assert.match(ics, /DTSTART:20261002T115900Z\r\n/);
  assert.match(ics, /DTEND:20261002T125900Z\r\n/);
  assert.match(ics, /TRIGGER:-P1D\r\n/);
});

test("기타(misc) 항목은 CATEGORIES 가 기타", () => {
  const ics = buildICS([{ abbr: "HRI", edition: "2027", kind: "논문", date: "2026-10-01", cat: "misc" }]);
  assert.match(ics, /CATEGORIES:기타\r\n/);
  assert.match(ics, /UID:misc-HRI-2027-논문-2026-10-01@kiise-dashboard\r\n/);
});

test("항목이 없어도 올바른 VCALENDAR 를 만든다", () => {
  const ics = buildICS([], { now: 0 });
  assert.ok(ics.startsWith("BEGIN:VCALENDAR\r\n"));
  assert.ok(ics.endsWith("END:VCALENDAR\r\n"));
  assert.equal(ics.includes("BEGIN:VEVENT"), false);
});

test("출력의 모든 줄은 75 옥텟 이하이고 CRLF 로 끝난다", () => {
  const items = Array.from({ length: 5 }, (_, i) => ({
    abbr: "学会" + i, edition: "2027", kind: "논문", date: "2026-10-0" + (i + 1),
    note: "아주 긴 비고 ".repeat(20), status: "confirmed",
  }));
  const ics = buildICS(items, { now: Date.UTC(2026, 11, 1) });
  assert.ok(ics.endsWith("\r\n"));
  for (const line of ics.split("\r\n")) {
    if (line === "") continue;
    assert.ok(octets(line) <= 75, `too long: ${line}`);
  }
});
