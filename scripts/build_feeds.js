#!/usr/bin/env node
/*
 * 구독용 캘린더 파일(docs/ics/*.ics)을 만든다. 캘린더 앱이 이 주소를 주기적으로 다시 읽으므로
 * 마감일이 바뀌면 구독한 사람의 캘린더에도 자동으로 반영된다.
 *
 *   node scripts/build_feeds.js        (scripts/update_deadlines.py 가 끝에 자동으로 실행한다)
 *
 * 분류(전체·S·A·기타) × (예상 포함·확정만) = 8개. 화면의 ICS 버튼과 같은 ics.js 로 만든다.
 */
"use strict";

const fs = require("node:fs");
const path = require("node:path");

const root = path.join(__dirname, "..");
const { buildICS } = require(path.join(root, "docs", "assets", "ics.js"));

// "window.NAME = {…};" 형식의 자산 파일에서 JSON 을 읽는다
function readAsset(file, name) {
  const text = fs.readFileSync(path.join(root, "docs", "assets", file), "utf8");
  const mark = `window.${name} = `;
  const at = text.indexOf(mark);
  if (at < 0) throw new Error(`${file}: ${mark}… not found`);
  return JSON.parse(text.slice(at + mark.length).trim().replace(/;$/, ""));
}

const deadlines = readAsset("deadlines.js", "KIISE_DEADLINES");
const data = readAsset("data.js", "KIISE_DATA");

// 약칭 → 등급. 최근 조사 연도를 우선한다(화면·메일과 같은 규칙)
const grade = new Map();
[...data.years].sort((a, b) => b - a).forEach((year) => {
  data.records.forEach((r) => {
    if (r.year === year && r.grade !== "M" && !grade.has(r.abbr)) grade.set(r.abbr, r.grade);
  });
});
const catOf = (it) => (it.cat === "misc" ? "M" : grade.get(it.abbr) || "");

const LABEL = { all: "전체", s: "S 최우수", a: "A 우수", m: "기타" };
const out = path.join(root, "docs", "ics");
fs.mkdirSync(out, { recursive: true });
const withoutStamp = (s) => s.replace(/^DTSTAMP:.*$/gm, "");
let written = 0;
for (const [cat, label] of Object.entries(LABEL)) {
  for (const sure of [false, true]) {
    const items = deadlines.items.filter((it) =>
      (cat === "all" || catOf(it) === cat.toUpperCase()) && (!sure || it.status === "confirmed"));
    const text = buildICS(items, {
      now: Date.parse(deadlines.updated + "T00:00:00Z"),
      calName: `KIISE 학회 마감 (${label}${sure ? " · 확정만" : ""})`,
      refresh: "P1D",
    });
    const file = path.join(out, `${cat}${sure ? "-confirmed" : ""}.ics`);
    // 내용이 같으면 생성 시각만 바뀐 파일을 다시 쓰지 않는다
    if (fs.existsSync(file) && withoutStamp(fs.readFileSync(file, "utf8")) === withoutStamp(text)) continue;
    fs.writeFileSync(file, text);
    written += 1;
  }
}
console.log(`docs/ics: ${written} calendar feed(s) updated`);
