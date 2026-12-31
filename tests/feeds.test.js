// 구독용 캘린더 파일(docs/ics/*.ics) 테스트.  실행: node --test tests/*.test.js
"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const { buildICS } = require(path.join(__dirname, "..", "docs", "assets", "ics.js"));
const dir = path.join(__dirname, "..", "docs", "ics");
const read = (name) => fs.readFileSync(path.join(dir, name), "utf8").replace(/\r\n /g, "");
const uids = (name) => new Set(read(name).match(/^UID:.*$/gm) || []);

test("분류별 파일을 합치면 전체와 같다", () => {
  for (const suffix of ["", "-confirmed"]) {
    const parts = ["s", "a", "m"].map((c) => uids(c + suffix + ".ics"));
    const all = uids("all" + suffix + ".ics");
    assert.ok(all.size > 0);
    assert.deepEqual(new Set(parts.flatMap((p) => [...p])), all);
    assert.equal(parts.reduce((n, p) => n + p.size, 0), all.size, "한 학회가 두 분류에 들어갔다");
  }
});

test("확정만 파일에는 예상일이 없다", () => {
  for (const c of ["all", "s", "a", "m"]) {
    assert.doesNotMatch(read(c + "-confirmed.ics"), /^SUMMARY:\[예상\]/m);
  }
  assert.match(read("all.ics"), /^SUMMARY:\[예상\]/m);
});

test("구독 주기는 구독용 파일에만 들어간다", () => {
  assert.match(read("all.ics"), /^REFRESH-INTERVAL;VALUE=DURATION:P1D\r?$/m);
  assert.doesNotMatch(buildICS([], { now: 0 }), /REFRESH-INTERVAL|X-PUBLISHED-TTL/);
});
