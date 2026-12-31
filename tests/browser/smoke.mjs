// 실제 Chrome 으로 모든 페이지를 열어 보는 점검. 추가 패키지 없이 Node 22 와 설치된 Chrome 만 쓴다.
//   node tests/browser/smoke.mjs            (Chrome 위치가 다르면 CHROME=/path/to/chrome)
// 인터넷에는 접속하지 않는다: 파일은 임시 로컬 서버가 주고, GitHub API 요청은 404 로 대신 답한다.
import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";

const DOCS = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../docs");
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".ics": "text/calendar" };
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const problems = [];
// GitHub 에서는 실패 이유를 실행 요약에도 남긴다(로그는 로그인해야 보인다)
const fail = (text) => console.log(`FAIL  ${text}` + (process.env.GITHUB_ACTIONS ? `\n::error title=Browser check::${text.replace(/\s+/g, " ")}` : ""));

/* ---------- local server ---------- */
const server = http.createServer((req, res) => {
  const name = decodeURIComponent(req.url.split("?")[0]).slice(1);
  const file = path.join(DOCS, name);
  const ok = file.startsWith(DOCS + path.sep) && fs.existsSync(file) && fs.statSync(file).isFile();
  if (!ok && name !== "favicon.ico") problems.push(`404 ${name}`);
  res.writeHead(ok ? 200 : 404, { "content-type": TYPES[path.extname(file)] || "application/octet-stream" });
  res.end(ok ? fs.readFileSync(file) : "");
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const BASE = `http://127.0.0.1:${server.address().port}/`;

/* ---------- Chrome over the DevTools protocol ---------- */
const profile = fs.mkdtempSync(path.join(os.tmpdir(), "kiise-smoke-"));
const chrome = spawn(process.env.CHROME || "google-chrome",
  ["--headless=new", "--no-sandbox", "--disable-gpu", "--no-proxy-server", "--no-first-run",
    "--disable-background-networking", "--disable-component-update", "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1",
    "--remote-debugging-port=0", `--user-data-dir=${profile}`, "--window-size=1200,1000", "about:blank"],
  // D-Bus 를 끄지 않으면 데스크톱 세션이 없는 서버에서 첫 페이지가 25초(버스 응답 대기) 늦게 열린다
  { stdio: ["ignore", "ignore", "pipe"], env: { ...process.env, DBUS_SESSION_BUS_ADDRESS: "/dev/null" } });
function finish(code) {
  chrome.once("exit", () => {
    // Chrome 의 자식 프로세스가 아직 파일을 쓰고 있을 수 있다. 임시 폴더가 남아도 점검 결과는 그대로 둔다
    try { fs.rmSync(profile, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 }); } catch (_) { /* temp */ }
    process.exit(code);
  });
  if (!chrome.kill()) process.exit(code);
}
chrome.once("error", (e) => { fail(`Chrome 을 실행하지 못했습니다: ${e.message}`); process.exit(1); });
setTimeout(() => { fail("180초 안에 끝나지 않았습니다"); finish(1); }, 180000).unref();

const endpoint = await new Promise((resolve) => {
  let log = "";
  chrome.stderr.on("data", (d) => {
    log += d;
    const m = log.match(/ws:\/\/\S+/);
    if (m) resolve(m[0]);
  });
});
const tabs = await (await fetch(`http://${new URL(endpoint).host}/json`)).json();
const socket = new WebSocket(tabs.find((t) => t.type === "page").webSocketDebuggerUrl);
await new Promise((r) => { socket.onopen = r; });
const pending = new Map();
let lastId = 0, current = "";
socket.onmessage = (e) => {
  const m = JSON.parse(e.data);
  if (m.id) { pending.get(m.id)(m.result || {}); pending.delete(m.id); return; }
  if (m.method === "Runtime.exceptionThrown") {
    const d = m.params.exceptionDetails;
    problems.push(`${current}: ${(d.exception && d.exception.description) || d.text}`);
  }
};
const send = (method, params = {}) => new Promise((r) => {
  pending.set(++lastId, r);
  socket.send(JSON.stringify({ id: lastId, method, params }));
});
async function evaluate(expression) {
  const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) return "ERROR " + ((r.exceptionDetails.exception || {}).description || r.exceptionDetails.text);
  return r.result && r.result.value;
}
await send("Runtime.enable");
await send("Page.enable");
await send("Page.addScriptToEvaluateOnNewDocument", { source: `
  const realFetch = window.fetch;
  window.fetch = (u, o) => /^https?:\\/\\/(?!127\\.0\\.0\\.1)/.test(String(u && u.url || u))
    ? Promise.resolve(new Response("{}", { status: 404 })) : realFetch(u, o);
  const realClick = HTMLAnchorElement.prototype.click;
  HTMLAnchorElement.prototype.click = function () {
    if (this.download) window.__download = this.download; else realClick.call(this);
  };
  const realInterval = window.setInterval;            // 1분마다 도는 갱신을 점검에서 바로 부른다
  window.__timers = [];
  window.setInterval = (f, ms) => { window.__timers.push(f); return realInterval(f, ms); };
  const shift = Number(localStorage.getItem("__shift")) || 0;       // 시계를 옮겨서 여는 점검용
  if (shift) {
    const RealDate = Date;
    window.Date = class extends RealDate {
      constructor(...a) { if (a.length) super(...a); else super(RealDate.now() + shift); }
      static now() { return RealDate.now() + shift; }
    };
  }
  const makeUrl = URL.createObjectURL;
  URL.createObjectURL = (b) => { window.__blob = b; return makeUrl.call(URL, b); };` });

async function open(page) {
  current = page;
  await evaluate("window.__old = 1");
  await send("Page.navigate", { url: BASE + page });
  for (let i = 0; i < 400; i++) {
    if (await evaluate("!window.__old && document.readyState === 'complete'") === true) return;
    await wait(25);
  }
  problems.push(`${page}: 10초 안에 열리지 않았습니다`);
}

/* ---------- checks ---------- */
let failed = 0, passed = 0;
// 값이 맞을 때까지 최대 3초 기다린다(느린 실행 환경에서 시간 차로 실패하지 않게)
async function check(name, expression, ok) {
  let got;
  for (let i = 0; i < 60; i++) {
    got = await evaluate(expression);
    if (typeof got !== "string" || !got.startsWith("ERROR")) { if (ok(got)) { passed++; return; } }
    await wait(50);
  }
  failed++;
  fail(`${name}: ${JSON.stringify(got)}`);
}
const click = async (selector) => {
  const r = await evaluate(`document.querySelector(${JSON.stringify(selector)}).click()`);
  if (r) problems.push(`${current}: ${selector} 를 누르지 못했습니다 (${r})`);
};
const isTrue = (v) => v === true;
const pages = fs.readdirSync(DOCS).filter((f) => f.endsWith(".html")).sort();

// 1) 모든 페이지가 자기 화면 하나만 열고, 오류·없는 파일이 없다 (한국어 데스크톱 → 영어 다크 휴대폰)
await open("index.html");
await evaluate("localStorage.clear()");
for (const mode of ["ko", "en-dark-mobile"]) {
  if (mode !== "ko") {
    await evaluate(`localStorage.setItem("kiise-lang", "en"); localStorage.setItem("kiise-theme", "dark")`);
    await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 800, deviceScaleFactor: 1, mobile: true });
  }
  for (const page of pages) {
    await open(page);
    await check(`${mode} ${page} 화면 하나`,
      `document.querySelectorAll("main > [id^=view-]:not([hidden])").length + "/" + document.querySelectorAll(".view-tabs .active").length`,
      (v) => v === "1/1");
    await check(`${mode} ${page} 숨긴 요소`, `[...document.querySelectorAll("[hidden]")].filter((n) => getComputedStyle(n).display !== "none").map((n) => n.id || n.className)`,
      (v) => v.length === 0);
    // 휴대폰 흉내에서는 innerWidth 가 내용만큼 늘어나므로 실제 화면 폭과 비교한다
    await check(`${mode} ${page} 가로 스크롤 없음`, `document.documentElement.scrollWidth - ${mode === "ko" ? "window.innerWidth" : 390}`, (v) => v <= 0);
  }
}
// 더 좁은 휴대폰(360·320px): 폭을 넘는 요소가 있으면 이름까지 알려 준다
for (const lang of ["en", "ko"]) {
  await evaluate(`localStorage.setItem("kiise-lang", "${lang}")`);
  for (const page of ["conferences.html", "calendar.html", "upcoming.html", "dashboard.html", "korea.html", "email.html"]) {
    await send("Emulation.setDeviceMetricsOverride", { width: 360, height: 800, deviceScaleFactor: 1, mobile: true });
    await open(page);
    for (const width of [360, 320]) {
      await send("Emulation.setDeviceMetricsOverride", { width, height: 800, deviceScaleFactor: 1, mobile: true });
      await check(`${lang} ${width}px ${page} 가로 스크롤 없음`, `document.documentElement.scrollWidth <= ${width} ? "" :
        [...document.querySelectorAll("main *, body > header *")].filter((n) => n.getBoundingClientRect().right > ${width} + 1)
          .slice(0, 4).map((n) => n.tagName + "#" + n.id + "." + n.className).join(" ")`, (v) => v === "");
    }
  }
}
await evaluate(`localStorage.setItem("kiise-lang", "en")`);
await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 800, deviceScaleFactor: 1, mobile: true });
for (const page of ["conferences.html", "calendar.html", "korea.html", "dashboard.html", "email.html"]) {
  await open(page);
  await check(`en ${page} 설명·이름표에 한국어 없음`, `[...document.querySelectorAll("[title], [aria-label]")]
    .filter((n) => n.id !== "lang-toggle" && !n.closest("#korea-body"))
    .flatMap((n) => [n.title, n.getAttribute("aria-label")]).filter((s) => /[가-힣]/.test(s || "")).slice(0, 5)`, (v) => v.length === 0);
}
// 글자와 바탕의 명도 대비가 4.5:1 이상 (이번 달이 아닌 칸·그래프 막대 안 숫자는 제외). 큰 글자는 3:1
const lowContrast = `(() => {
  const ctx = document.createElement("canvas").getContext("2d", { willReadFrequently: true }), found = {};
  const rgba = (s) => { ctx.clearRect(0, 0, 1, 1); ctx.fillStyle = s; ctx.fillRect(0, 0, 1, 1); const d = ctx.getImageData(0, 0, 1, 1).data; return [d[0], d[1], d[2], d[3] / 255]; };
  const over = (a, b) => [0, 1, 2].map((i) => a[i] * a[3] + b[i] * (1 - a[3]));
  const lum = (c) => { const f = c.map((v) => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }); return .2126 * f[0] + .7152 * f[1] + .0722 * f[2]; };
  const texts = document.createTreeWalker(document.querySelector("main"), NodeFilter.SHOW_TEXT);
  while (texts.nextNode()) {
    const n = texts.currentNode.parentElement;
    if (!texts.currentNode.textContent.trim() || !n.getClientRects().length || n.closest("[disabled], svg, option, .cal-cell.out, .seg")) continue;
    const layers = []; let opacity = 1;
    for (let q = n; q; q = q.parentElement) { const s = getComputedStyle(q); opacity *= s.opacity; layers.unshift(rgba(s.backgroundColor)); }
    const bg = layers.reduce((below, l) => over(l, below), [255, 255, 255]);
    const s = getComputedStyle(n), ink = rgba(s.color); ink[3] *= opacity;
    const [a, b] = [lum(over(ink, bg)), lum(bg)], ratio = (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
    const size = parseFloat(s.fontSize), big = size >= 24 || size >= 18.6 && s.fontWeight >= 700;
    if (ratio < (big ? 3 : 4.5)) found[n.tagName + "." + n.className] = ratio.toFixed(2);
  }
  return Object.entries(found).slice(0, 5).map((x) => x.join(" ")).join(", ");
})()`;
for (const theme of ["light", "dark"]) {
  await evaluate(`localStorage.setItem("kiise-theme", "${theme}")`);
  for (const page of ["conferences.html", "calendar.html", "dashboard.html", "korea.html", "email.html"]) {
    await open(page);
    await check(`${theme} ${page} 글자 대비`, lowContrast, (v) => v === "");
    await check(`${theme} ${page} 입력칸 이름`, `[...document.querySelectorAll("input, select, textarea")].filter((n) => n.getClientRects().length && !n.labels.length && !n.getAttribute("aria-label")).map((n) => n.id).join()`, (v) => v === "");
  }
}
await open("calendar.html");
await click("#cal-ics");
await check("영어 ICS 제목", `(async () => ((await window.__blob.text()).match(/^SUMMARY:.*$/gm) || []).filter((s) => /[가-힣]/.test(s)).length)()`, (v) => v === 0);
await evaluate("localStorage.clear()");
await send("Emulation.clearDeviceMetricsOverride");

// 2) 목록: 필터가 주소에 담기고, 다음 마감 순 정렬과 관심 학회 저장이 된다
await open("conferences.html?grade=S");
await check("등급 필터 주소", `[...document.querySelectorAll("#conf-tbody .pill[class*=grade-]")].every((p) => p.textContent === "S") && document.querySelectorAll("#conf-tbody tr").length > 5`, isTrue);
await click('#conf-table th[data-sort="next"]');
await check("다음 마감 순 정렬", `(() => { const d = [...document.querySelectorAll("#conf-tbody .nx-date")].map((x) => x.textContent); return d.length > 5 && String(d) === String([...d].sort()); })()`, isTrue);
await click("#conf-tbody .fav-btn");
await check("관심 학회 저장", `JSON.parse(localStorage.getItem("kiise-fav")).length`, (v) => v === 1);
await click("#list-csv");
await check("목록 CSV", `window.__download + (window.__blob.size > 1000)`, (v) => /^kiise-conferences-.*\.csvtrue$/.test(v));

// 학회 검색 패널: 열고 닫으면 완전히 사라지고, 누르던 자리로 키보드 위치가 돌아온다
await evaluate(`window.__link = document.querySelector("#conf-tbody a.conf-link"); window.__link.focus(); window.__link.click()`);
await check("검색 패널 열림", `document.querySelector("#search-panel").classList.contains("open") && document.activeElement.id === "search-panel-close"`, isTrue);
await evaluate(`document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }))`);
await check("검색 패널 닫힘", `getComputedStyle(document.querySelector("#search-panel")).display === "none" && document.querySelector("#search-backdrop").hidden && document.activeElement === window.__link`, isTrue);

// 약칭이 같은 두 학회(FSE)는 마감과 관심 표시를 나눠 갖지 않는다
await evaluate("localStorage.clear()");
await open("conferences.html?q=FSE");
await click("#conf-tbody .fav-btn");
await check("약칭이 같은 학회 구분", `(() => {
  const rows = [...document.querySelectorAll("#conf-tbody tr")];
  const of = (name) => rows.find((r) => r.textContent.includes(name));
  const se = of("Foundations of Software Engineering"), enc = of("Fast Software Encryption");
  return !enc.querySelector(".nx-date") && document.querySelectorAll('#conf-tbody .fav-btn[aria-pressed="true"]').length === 1 && !!se;
})()`, isTrue);
// 다른 화면에서 새로고침한 뒤 뒤로 가도 주소에 담긴 필터가 살아난다
await open("conferences.html?grade=S&q=vision");
const before = await evaluate(`document.querySelector("#table-count").textContent`);
await click('.view-tabs [data-view="calendar"]');
await evaluate("window.__old = 1; location.reload()");
await check("새로고침", "!window.__old && document.readyState === 'complete'", isTrue);
await evaluate("history.back()");
await check("뒤로 가기 후 필터", `[location.search, document.querySelector("#table-count").textContent, document.querySelector("#search").value].join("|")`,
  (v) => v === `?grade=S&q=vision|${before}|vision`);
// 섹션 주소로 열면 방문 기록이 늘지 않는다
await open("removed.html");
const visits = await evaluate("history.length");
await wait(400);
await check("섹션 이동은 기록을 남기지 않음", "history.length", (v) => v === visits);
// 마감이 지나도록 목록을 열어 두어도 지난 마감이 남지 않는다
await evaluate(`localStorage.setItem("__shift", String(40 * 86400000))`);
await open("conferences.html");
await click('#conf-table th[data-sort="next"]');
await check("40일 뒤 목록의 다음 마감", `[...document.querySelectorAll("#conf-tbody .nx-dday")].every((x) => /^D-(\\d+|Day)$/.test(x.textContent))`, isTrue);
await evaluate("localStorage.clear()");

// 3) 달력·다가오는 마감: 일정이 그려지고 필터·내보내기가 된다
await open("calendar.html");
await check("다가오는 마감 표시", `document.querySelectorAll("#upcoming-list .up-item").length > 5`, isTrue);
await click("#cal-ics");
await check("ICS 전체", `(async () => ((await window.__blob.text()).match(/BEGIN:VEVENT/g) || []).length === KIISE_DEADLINES.items.length)()`, isTrue);
await click('#cal-filter [data-val="S"]');
await check("S 필터", `location.search === "?cal=S" && [...document.querySelectorAll("#upcoming-list .up-item")].every((x) => x.querySelector(".grade-s"))`, isTrue);
await click("#cal-sub");
await check("구독 주소", `(async () => { const u = document.querySelector("#cal-sub-url").value; const t = await (await fetch(u)).text(); return u.endsWith("/ics/s.ics") && t.startsWith("BEGIN:VCALENDAR"); })()`, isTrue);

// 1분마다 목록을 다시 그려도 키보드 위치를 잃지 않는다
await open("upcoming.html");
await evaluate(`document.querySelectorAll("#upcoming-list .fav-btn")[2].focus(); window.__timers.forEach((f) => f())`);
await check("다시 그린 뒤 포커스(이름)", `(() => { const all = () => [...document.querySelectorAll("#upcoming-list .up-open")]; all()[4].focus(); window.__timers.forEach((f) => f()); const at = all().indexOf(document.activeElement); document.querySelectorAll("#upcoming-list .fav-btn")[2].focus(); return at; })()`, (v) => v === 4);
await check("다시 그린 뒤 포커스", `[...document.querySelectorAll("#upcoming-list .fav-btn")].indexOf(document.activeElement)`, (v) => v === 2);
// 한국·일본 개최: AoE 마감은 한국 시간 다음 날 저녁까지 열려 있다
await open("korea.html");
const aoe = await evaluate(`(() => { const d = KIISE_KOREA.items.flatMap((i) => i.deadlines || []).find((x) => !x.tz && !x.time); return d ? d.date : ""; })()`);
if (aoe) {
  await evaluate(`localStorage.setItem("__shift", String(Date.parse("${aoe}T00:00:00Z") + 25 * 3600000 - Date.now()))`);
  await open("korea.html");
  await check("AoE 마감 당일", `[...document.querySelectorAll(".kr-dl")].filter((n) => n.textContent.includes("${aoe.replace(/-/g, ".")}")).every((n) => n.textContent.includes("D-Day"))`, isTrue);
  await evaluate("localStorage.clear()");
}

// 4) 이메일 관리: GitHub 에 연결되지 않아도 화면이 깨지지 않고, 기본값을 "수정한 설정"으로 저장하지 않는다
await open("email.html");
await check("설정을 못 불러온 상태 표시", `document.querySelector("#em-status").className.includes("err") && !Object.keys(localStorage).some((k) => /draft/i.test(k))`, isTrue);
await check("이메일 화면", `document.querySelector("#email-schedule-card").textContent.trim().length > 50`, isTrue);

problems.forEach(fail);
console.log(`${passed} passed, ${failed + problems.length} failed`);
finish(failed + problems.length ? 1 : 0);
