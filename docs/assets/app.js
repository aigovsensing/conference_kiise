/* KIISE 우수 SW 국제학술대회 대시보드 — app logic (vanilla JS, no dependencies) */
(function () {
  "use strict";

  const DATA = window.KIISE_DATA;
  if (!DATA) { console.error("KIISE_DATA not loaded"); return; }

  const allRecords = DATA.records;
  const deleted = DATA.deleted || [];
  const majorNames = DATA.majorNames || {};
  const years = DATA.years || [];
  // S = 최우수, A = 우수 (KIISE 지정), M = 기타 (KIISE 비지정 일반 해외 학회, 참고용)
  const GRADE_RANK = { S: 0, A: 1, M: 2 };
  const isMisc = (r) => r.grade === "M";

  /* ---------------- language (KO/EN) ---------------- */
  const LANG = localStorage.getItem("kiise-lang") === "en" ? "en" : "ko";
  const T = (window.KIISE_I18N && window.KIISE_I18N[LANG]) || window.KIISE_I18N.ko;

  const CSS = getComputedStyle(document.documentElement);
  const color = (name) => CSS.getPropertyValue(name).trim();
  const majorColor = (m) => (m === "AI" ? color("--ai") : color("--cs"));

  const $ = (sel) => document.querySelector(sel);
  const el = (tag, cls, html) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (html != null) n.innerHTML = html;
    return n;
  };
  const count = (arr, fn) => arr.filter(fn).length;
  // 마감일 항목의 확정 여부: status 가 "confirmed" 일 때만 확정, 그 외(미지정 포함)는 예상치
  const isConfirmed = (it) => it.status === "confirmed";

  // 마감 시각(절대 시각) 계산은 ics.js 와 공유한다 (AoE 23:59 기본값).
  // 화면에는 항상 KST(UTC+9)로 환산해 표시한다.
  const { deadlineInstant } = window.KIISE_CAL;
  // KST 벽시계 값 (UTC getter 로 읽는다)
  const kstParts = (ms) => new Date(ms + 9 * 3600000);

  /* ---------------- favorites (⭐ 관심 학회, this browser only) ---------------- */
  const { parseFavs, favKey, readQuery, writeQuery, toCSV, daysSince } = window.KIISE_SHARE;
  const LS_FAV = "kiise-fav";
  let favs = parseFavs(localStorage.getItem(LS_FAV));
  const onFavChange = [];      // re-render hooks of the list and the calendar
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  // Two different conferences in one survey may share an abbreviation (FSE: software engineering and
  // Fast Software Encryption). Deadlines belong to the first one; the others get a key of their own.
  const abbrOwner = new Map();
  years.slice().reverse().forEach((y) => {
    const seen = new Map();
    allRecords.forEach((r) => {
      if (r.year !== y || isMisc(r)) return;
      if (!seen.has(r.abbr)) seen.set(r.abbr, r.sub);
      else if (seen.get(r.abbr) !== r.sub && !abbrOwner.has(r.abbr)) abbrOwner.set(r.abbr, seen.get(r.abbr));
    });
  });
  const recKey = (r) => favKey(r.abbr, isMisc(r)) +
    (!isMisc(r) && abbrOwner.has(r.abbr) && abbrOwner.get(r.abbr) !== r.sub ? "#" + r.sub : "");
  function favBtn(abbr, key) {
    const on = favs.has(key);
    const label = esc(on ? T.favDel(abbr) : T.favAdd(abbr));
    return `<button type="button" class="fav-btn" data-fav="${esc(key)}" aria-pressed="${on}" ` +
      `title="${label}" aria-label="${label}">${on ? "★" : "☆"}</button>`;
  }
  function initFavs() {
    // capture phase: the star sits inside rows that open the search panel when clicked
    document.addEventListener("click", (e) => {
      const b = e.target.closest && e.target.closest(".fav-btn");
      if (!b) return;
      e.preventDefault(); e.stopPropagation();
      const key = b.dataset.fav;
      if (favs.has(key)) favs.delete(key); else favs.add(key);
      try { localStorage.setItem(LS_FAV, JSON.stringify([...favs].sort())); } catch (_) { /* this page only */ }
      onFavChange.forEach((f) => f());
      // the clicked button was re-rendered: keep keyboard focus on its replacement in the same list
      const host = b.dataset.host && document.getElementById(b.dataset.host);
      const again = host && [...host.querySelectorAll(".fav-btn")].find((x) => x.dataset.fav === key);
      if (again) again.focus({ preventScroll: true });
    }, true);
    window.addEventListener("storage", (e) => {      // changed in another tab
      if (e.key !== LS_FAV) return;
      favs = parseFavs(e.newValue);
      onFavChange.forEach((f) => f());
    });
  }
  // toggle chip (on/off) used by the ⭐ and ✅ filters
  function toggleChip(host, onToggle) {
    const b = el("button", "chip");
    b.type = "button";
    b.onclick = () => onToggle();
    host.appendChild(b);
    return (label, pressed) => { b.textContent = label; b.setAttribute("aria-pressed", String(pressed)); };
  }
  function download(text, name, type) {
    const url = URL.createObjectURL(new Blob([text], { type }));
    const a = document.createElement("a");
    a.href = url;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  // conference identity for year-over-year diff: abbr sans parenthetical qualifier
  const confKey = (r) =>
    (r.abbr || r.name).replace(/\(.*?\)/g, "").toLowerCase().replace(/[^a-z0-9]/g, "");
  // year -> Map(confKey -> record), for computing 신규/삭제 vs the previous year
  const yearKeys = {};
  years.forEach((y) => {
    const m = new Map();
    allRecords.forEach((r) => {
      if (r.year === y && !isMisc(r) && !m.has(confKey(r))) m.set(confKey(r), r);
    });
    yearKeys[y] = m;
  });

  /* ---------------- conference Google search side panel ---------------- */
  // build a Google search query string (HTML-attribute safe) for a record
  function confQuery(r) {
    const parts = [r.name, r.abbr, "conference"].filter(Boolean);
    return encodeURIComponent(parts.join(" "))
      .replace(/'/g, "%27").replace(/"/g, "%22");
  }
  // open web search results for a record in the slide-in side panel.
  // Bing serves without X-Frame-Options/frame-ancestors so it embeds in an
  // iframe without tripping bot detection (Google's igu=1 trick triggers
  // frequent reCAPTCHA challenges). The ↗ button still opens Google in a tab.
  let searchOpener = null;                 // gets the keyboard focus back when the panel closes
  function openConfSearch(query, title) {
    if (!document.body.classList.contains("panel-open")) searchOpener = document.activeElement;
    const panel = $("#search-panel"), backdrop = $("#search-backdrop");
    $("#search-panel-title").textContent = title;
    $("#search-panel-open").href = "https://www.google.com/search?q=" + query;
    $("#search-frame").src = "https://www.bing.com/search?q=" + query;
    backdrop.hidden = false; panel.hidden = false;
    void panel.offsetWidth;                // lay it out off-screen first, so that it slides in
    backdrop.classList.add("open"); panel.classList.add("open");
    document.body.classList.add("panel-open");
    $("#search-panel-close").focus();
  }
  function closeConfSearch() {
    const panel = $("#search-panel"), backdrop = $("#search-backdrop");
    panel.classList.remove("open"); backdrop.classList.remove("open");
    document.body.classList.remove("panel-open");
    if (searchOpener && searchOpener.isConnected) searchOpener.focus();
    searchOpener = null;
    setTimeout(() => {                     // after the slide-out; no transition event comes if motion is off
      if (panel.classList.contains("open")) return;   // opened again meanwhile
      panel.hidden = true; backdrop.hidden = true;
      $("#search-frame").src = "about:blank"; // stop the framed page
    }, 320);
  }

  /* ---------------- tooltip ---------------- */
  const tip = $("#tooltip");
  function showTip(html, x, y) {
    tip.innerHTML = html;
    tip.hidden = false;
    moveTip(x, y);
  }
  function moveTip(x, y) {
    const pad = 10;
    tip.style.left = Math.max(pad, Math.min(x, innerWidth - pad)) + "px";
    tip.style.top = Math.max(28, y - 12) + "px";
  }
  function hideTip() { tip.hidden = true; }
  function bindTip(node, htmlFn) {
    node.addEventListener("mousemove", (e) => showTip(htmlFn(), e.clientX, e.clientY));
    node.addEventListener("mouseleave", hideTip);
  }

  /* ---------------- summary tiles ---------------- */
  function renderTiles(records) {
    const majors = [...new Set(records.map((r) => r.major))];
    const subs = [...new Set(records.map((r) => r.sub))];
    const tiles = [
      { val: records.length, lbl: T.tileAll, dot: null },
      { val: count(records, (r) => r.grade === "S"), lbl: T.tileS, dot: color("--grade-s") },
      { val: count(records, (r) => r.grade === "A"), lbl: T.tileA, dot: color("--grade-a") },
      { val: count(records, isMisc), lbl: T.tileM, dot: color("--grade-m") },
      { val: majors.length, lbl: T.tileMajor, dot: null },
      { val: subs.length, lbl: T.tileSub, dot: null },
    ];
    // 이번 달 마감 건수 (확정/예상 구분) — 마감 데이터가 있을 때만
    if (window.KIISE_DEADLINES) {
      const cur = monthStats()[0];
      tiles.push({ val: T.mcCase(cur.count), lbl: T.tileThisMonth(T.month[cur.month - 1]),
                   sub: T.tileConfEst(cur.confirmed, cur.estimated), dot: null, hl: true });
    }
    const box = $("#tiles");
    box.innerHTML = "";
    tiles.forEach((t) => {
      const dot = t.dot ? `<span class="dot" style="background:${t.dot}"></span>` : "";
      box.appendChild(el("div", "tile" + (t.hl ? " hl" : ""),
        `<div class="val">${dot}${t.val}</div><div class="lbl">${t.lbl}</div>` +
        (t.sub ? `<div class="sub">${t.sub}</div>` : "")));
    });
  }

  /* ---------------- major × grade stacked ---------------- */
  function renderMajor(records) {
    const host = $("#chart-major");
    host.innerHTML = "";
    const majors = ["CS", "AI"].filter((m) => records.some((r) => r.major === m));
    const max = Math.max(1, ...majors.map((m) => count(records, (r) => r.major === m)));
    majors.forEach((m) => {
      const s = count(records, (r) => r.major === m && r.grade === "S");
      const a = count(records, (r) => r.major === m && r.grade === "A");
      const o = count(records, (r) => r.major === m && isMisc(r));
      const total = s + a + o;
      const row = el("div", "mrow");
      row.appendChild(el("div", "mk",
        `<b>${m}</b> <small>${majorNames[m] || ""}</small>`));
      const stack = el("div", "stack");
      stack.style.width = (total / max * 100) + "%";
      const mkSeg = (val, bg, dark, gradeLabel) => {
        const seg = el("div", "seg", val > 0 ? String(val) : "");
        seg.style.background = bg;
        seg.style.flexBasis = (val / total * 100) + "%";
        if (dark) { seg.style.color = "#0b0b0b"; seg.style.textShadow = "none"; }
        bindTip(seg, () =>
          `<b>${m} · ${T.gradeFull(gradeLabel)}</b><br>${T.cnt(val)} ` +
          `<span class="tt-sub">${T.inMajorPct(m, (val / total * 100).toFixed(0))}</span>`);
        return seg;
      };
      stack.append(
        mkSeg(s, color("--grade-s"), false, "S"),
        mkSeg(a, color("--grade-a"), true, "A"),
        mkSeg(o, color("--grade-m"), true, "M"));
      row.appendChild(stack);
      host.appendChild(row);
    });
    $("#legend-grade").innerHTML =
      `<span><i style="background:${color("--grade-s")}"></i> ${T.gradeSFull}</span>` +
      `<span><i style="background:${color("--grade-a")}"></i> ${T.gradeAFull}</span>` +
      `<span><i style="background:${color("--grade-m")}"></i> ${T.gradeMFull}</span>`;
  }

  /* ---------------- grade donut (with tooltip) ---------------- */
  function renderGrade(records) {
    const host = $("#chart-grade");
    host.innerHTML = "";
    // S → A → 기타 순서로 시계 방향 세그먼트
    const segs = [
      { g: "S", n: count(records, (r) => r.grade === "S"), c: color("--grade-s") },
      { g: "A", n: count(records, (r) => r.grade === "A"), c: color("--grade-a") },
      { g: "M", n: count(records, isMisc), c: color("--grade-m") },
    ];
    const total = records.length || 1;
    let acc = 0;
    segs.forEach((sg) => { sg.from = acc; acc += sg.n / total * 100; sg.to = acc; });

    const donut = el("div", "donut");
    donut.style.background = "conic-gradient(" +
      segs.map((sg) => `${sg.c} ${sg.from}% ${sg.to}%`).join(", ") + ")";
    donut.appendChild(el("div", "donut-center", `<b>${records.length}</b><small>${T.donutUnit}</small>`));

    // segment detection by angle (clockwise from 12 o'clock)
    donut.addEventListener("mousemove", (e) => {
      const rect = donut.getBoundingClientRect();
      const cx = rect.left + rect.width / 2, cy = rect.top + rect.height / 2;
      const dx = e.clientX - cx, dy = e.clientY - cy;
      const r = Math.hypot(dx, dy);
      if (r > rect.width / 2 || r < rect.width / 2 - 26) { hideTip(); return; }
      let ang = Math.atan2(dx, -dy) * 180 / Math.PI; // 0=top, cw+
      if (ang < 0) ang += 360;
      const pct = ang / 360 * 100;
      const sg = segs.find((x) => pct < x.to) || segs[segs.length - 1];
      showTip(
        `<b>${T.gradeFull(sg.g)}</b><br>${T.cnt(sg.n)} ` +
        `<span class="tt-sub">(${(sg.n / total * 100).toFixed(0)}%)</span>`,
        e.clientX, e.clientY);
    });
    donut.addEventListener("mouseleave", hideTip);

    const legend = el("div", "donut-legend", segs.map((sg) =>
      `<span><i style="background:${sg.c}"></i> ${T.gradeFull(sg.g)} &nbsp; ` +
      `<b>${sg.n}</b> (${(sg.n / total * 100).toFixed(0)}%)</span>`).join(""));
    host.append(donut, legend);
  }

  /* ---------------- sub-field bars (with tooltip) ---------------- */
  function renderSub(records) {
    const host = $("#chart-sub");
    host.innerHTML = "";
    const map = new Map();
    records.forEach((r) => {
      if (!map.has(r.sub)) map.set(r.sub, { sub: r.sub, subName: r.subName, major: r.major, n: 0, s: 0, a: 0, m: 0 });
      const o = map.get(r.sub);
      o.n++; o[r.grade === "S" ? "s" : r.grade === "A" ? "a" : "m"]++;
    });
    const rows = [...map.values()].sort((x, y) => y.n - x.n);
    const max = Math.max(1, ...rows.map((r) => r.n));
    rows.forEach((r) => {
      const row = el("div", "bar-row");
      row.appendChild(el("div", "k", `<b>${r.sub}</b> · ${r.subName}`));
      const track = el("div", "bar-track");
      const fill = el("div", "bar-fill");
      fill.style.width = (r.n / max * 100) + "%";
      fill.style.background = majorColor(r.major);
      track.appendChild(fill);
      row.appendChild(track);
      row.appendChild(el("div", "v", String(r.n)));
      bindTip(track, () =>
        `<b>${r.sub} · ${r.subName}</b><br>` +
        `${T.totalCnt(r.n)} <span class="tt-sub">(${r.major})</span><br>` +
        `<span class="tt-sub">S ${r.s} · A ${r.a}` + (r.m ? ` · ${T.mShort} ${r.m}` : "") + `</span>`);
      host.appendChild(row);
    });
    $("#legend-major").innerHTML =
      `<span><i style="background:${color("--cs")}"></i> CS (Computer Science)</span>` +
      `<span><i style="background:${color("--ai")}"></i> AI (Artificial Intelligence)</span>`;
  }

  /* ---------------- filters + table ---------------- */
  // Default: 가장 최근 연도, S 등급 우선 정렬, 페이지당 15개
  const state = { q: "", year: years.length ? years[years.length - 1] : "ALL",
                  major: "ALL", grade: "ALL", sub: "ALL",
                  fav: false, sortKey: "grade", sortDir: 1, page: 1, pageSize: 15 };
  // filters carried by the page URL (conferences.html?grade=S&q=vision), so a filtered list can be shared
  const LIST_DEFAULTS = { q: "", year: state.year, major: "ALL", grade: "ALL", sub: "ALL", fav: false };
  const calState = { cat: "ALL", sub: "ALL", fav: false, sure: false, q: "" };     // calendar + upcoming list
  const CAL_DEFAULTS = Object.assign({}, calState);
  const LIST_SPEC = {
    q: "text", year: ["ALL", ...years], major: ["CS", "AI"], grade: ["S", "A", "M"],
    sub: [...new Set(allRecords.map((r) => r.sub))], fav: "flag",
  };
  Object.assign(state, readQuery(location.search, LIST_SPEC));
  // calendar filters use their own names, so a list link never filters the calendar and vice versa
  const CAL_KEYS = { cat: "cal", sub: "calsub", fav: "calfav", sure: "calsure", q: "calq" };
  const calQuery = (values) => Object.fromEntries(Object.entries(CAL_KEYS).map(([k, name]) => [name, values[k]]));
  const CAL_SPEC = { cal: ["S", "A", "M"], calsub: [...new Set(allRecords.map((r) => r.sub))], calfav: "flag", calsure: "flag", calq: "text" };
  const calFromUrl = readQuery(location.search, CAL_SPEC);
  Object.entries(CAL_KEYS).forEach(([k, name]) => { if (name in calFromUrl) calState[k] = calFromUrl[name]; });
  const listFilters = () => Object.fromEntries(Object.keys(LIST_DEFAULTS).map((k) => [k, state[k]]));

  // write the filters of the visible view into the address bar (no new history entry)
  function syncUrl() {
    const shown = (id) => { const v = document.getElementById(id); return v && !v.hidden; };
    let q = location.search;
    q = writeQuery(q, shown("view-list") ? listFilters() : LIST_DEFAULTS, LIST_DEFAULTS);
    q = writeQuery(q, calQuery(shown("view-calendar") ? calState : CAL_DEFAULTS), calQuery(CAL_DEFAULTS));
    if (q !== location.search) history.replaceState(history.state, "", location.pathname + q + location.hash);
  }

  // back/forward: the address decides which filters the opened view has
  const redrawFilters = {};                    // view -> redraw its controls and rows
  function restoreFilters() {
    const shown = (id) => { const v = document.getElementById(id); return v && !v.hidden; };
    if (shown("view-list") && redrawFilters.list) {
      Object.assign(state, LIST_DEFAULTS, readQuery(location.search, LIST_SPEC));
      redrawFilters.list();
    } else if (shown("view-calendar") && redrawFilters.calendar) {
      const got = readQuery(location.search, CAL_SPEC);
      Object.entries(CAL_KEYS).forEach(([k, name]) => { calState[k] = name in got ? got[name] : CAL_DEFAULTS[k]; });
      redrawFilters.calendar();
    }
  }

  // reset to first page whenever the result set changes, then re-render
  function resetAndRender() { state.page = 1; renderTable(); syncUrl(); }

  function scoped() {
    return state.year === "ALL" ? allRecords : allRecords.filter((r) => r.year === state.year);
  }

  function buildFilters() {
    // year select
    const ys = $("#filter-year");
    ys.appendChild(new Option(years.length > 1 ? T.allYears : T.yearOpt(years[0]), "ALL"));
    if (years.length > 1) years.forEach((y) => ys.appendChild(new Option(T.yearOpt(y), y)));
    ys.onchange = () => { state.year = ys.value; refresh(); syncUrl(); };
    ys.value = state.year;               // reflect the default (latest year)
    if (years.length <= 1) ys.disabled = true;

    // major chips
    const mg = $("#filter-major");
    [["ALL", T.all], ["CS", "CS"], ["AI", "AI"]].forEach(([v, label]) => {
      const b = el("button", "chip", label);
      b.dataset.val = v;
      b.setAttribute("aria-pressed", v === state.major);
      b.onclick = () => { state.major = v; setPressed(mg, v); resetAndRender(); };
      mg.appendChild(b);
    });
    // grade chips
    const gg = $("#filter-grade");
    [["ALL", T.all], ["S", T.sChip], ["A", T.aChip], ["M", T.mChip]].forEach(([v, label]) => {
      const b = el("button", "chip", label);
      b.dataset.val = v;
      b.setAttribute("aria-pressed", v === state.grade);
      b.onclick = () => { state.grade = v; setPressed(gg, v); resetAndRender(); };
      gg.appendChild(b);
    });
    // sub select
    const sel = $("#filter-sub");
    sel.appendChild(new Option(T.allSubs, "ALL"));
    [...new Set(allRecords.map((r) => r.sub))].sort().forEach((s) => {
      const rec = allRecords.find((r) => r.sub === s);
      sel.appendChild(new Option(`${s} · ${rec.subName}`, s));
    });
    sel.value = state.sub;
    sel.onchange = () => { state.sub = sel.value; resetAndRender(); };
    // page size
    const ps = $("#page-size");
    ps.onchange = () => { state.pageSize = parseInt(ps.value, 10) || 15; resetAndRender(); };
    // search
    $("#search").value = state.q;
    $("#search").addEventListener("input", (e) => {
      state.q = e.target.value.trim();
      resetAndRender();
    });
    // ⭐ favorites only
    const setFavChip = toggleChip($("#filter-fav"), () => { state.fav = !state.fav; drawFav(); resetAndRender(); });
    const drawFav = () => setFavChip(T.favChip(favs.size), state.fav);
    drawFav();
    onFavChange.push(() => { drawFav(); renderTable(); });
    // reset · share · export
    $("#filter-reset").onclick = () => {
      Object.assign(state, LIST_DEFAULTS);
      redrawFilters.list(); syncUrl();
    };
    redrawFilters.list = () => {
      ys.value = state.year; sel.value = state.sub; $("#search").value = state.q;
      setPressed(mg, state.major); setPressed(gg, state.grade); drawFav();
      refresh();
    };
    $("#list-link").onclick = async (e) => {
      const b = e.currentTarget, label = b.textContent;
      syncUrl();
      let ok = true;
      try { await navigator.clipboard.writeText(location.href); } catch (_) { ok = false; }
      b.textContent = ok ? T.linkCopied : T.linkFailed;
      b.disabled = true;
      setTimeout(() => { b.textContent = label; b.disabled = false; }, 1600);
    };
    $("#list-csv").onclick = () => {
      const rows = filtered().sort(compare).map((r) =>
        [r.no, r.year, r.major, r.sub, r.abbr, r.name, T.gradeShort(r.grade), ...nextCsv(r), r.note, r.url]);
      download(toCSV([T.csvHead, ...rows]), `kiise-conferences-${state.year.toLowerCase()}.csv`, "text/csv;charset=utf-8");
    };
    // sortable headers
    document.querySelectorAll("thead th[data-sort]").forEach((th) => {
      th.onclick = () => {
        const k = th.dataset.sort;
        if (state.sortKey === k) state.sortDir *= -1;
        else { state.sortKey = k; state.sortDir = 1; }
        resetAndRender();
      };
      th.tabIndex = 0;                       // sortable with the keyboard too
      th.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); th.onclick(); } };
    });
  }
  function setPressed(group, val) {
    group.querySelectorAll(".chip").forEach((c) =>
      c.setAttribute("aria-pressed", c.dataset.val === val));
  }

  // conference -> its deadlines in time order; the list shows the first one still ahead
  const deadlinesOf = new Map();
  ((window.KIISE_DEADLINES && window.KIISE_DEADLINES.items) || []).forEach((it) => {
    const key = favKey(it.abbr, it.cat === "misc");
    if (!deadlinesOf.has(key)) deadlinesOf.set(key, []);
    deadlinesOf.get(key).push({ t: deadlineInstant(it), it });
  });
  deadlinesOf.forEach((list) => list.sort((a, b) => a.t - b.t));
  const nextOf = (r) => { const now = Date.now(); return (deadlinesOf.get(recKey(r)) || []).find((n) => n.t >= now); };
  const deadlineCsv = (it) => [it.date, `${it.time || "23:59"} ${it.tz || "AoE"}`, T.kind(it.kind), isConfirmed(it) ? T.sureWord : T.estWord];
  const nextCsv = (r) => { const n = nextOf(r); return n ? deadlineCsv(n.it) : ["", "", "", ""]; };
  function nextCell(r) {
    const n = nextOf(r);
    if (!n) return `<span class="muted" title="${T.nextNone}">–</span>`;
    const days = Math.max(0, Math.floor((n.t - Date.now()) / 86400000));
    return `<span class="nx-date">${n.it.date}</span> <span class="nx-dday${days <= 7 ? " near" : ""}">${days ? "D-" + days : "D-Day"}</span>` +
      `<span class="nx-kind">${T.kind(n.it.kind)} · ${isConfirmed(n.it) ? T.sureWord : T.estWord}</span>`;
  }

  function filtered() {
    const q = state.q.toLowerCase();
    return scoped().filter((r) => {
      if (state.fav && !favs.has(recKey(r))) return false;
      if (state.major !== "ALL" && r.major !== state.major) return false;
      if (state.grade !== "ALL" && r.grade !== state.grade) return false;
      if (state.sub !== "ALL" && r.sub !== state.sub) return false;
      if (q) {
        const hay = (r.abbr + " " + r.name + " " + r.subName).toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function compare(a, b) {
    const k = state.sortKey;
    if (k === "grade") {
      const d = (GRADE_RANK[a.grade] - GRADE_RANK[b.grade]) * state.sortDir;
      return d || a.no.localeCompare(b.no, "en", { numeric: true });
    }
    if (k === "next") {                      // conferences without a deadline stay at the end
      const x = nextOf(a), y = nextOf(b);
      return x && y ? (x.t - y.t) * state.sortDir : (x ? -1 : 0) + (y ? 1 : 0);
    }
    const av = (a[k] || "").toString(), bv = (b[k] || "").toString();
    return av.localeCompare(bv, "en", { numeric: true }) * state.sortDir;
  }

  function renderTable() {
    const rows = filtered().sort(compare);
    const total = rows.length;
    const pageSize = state.pageSize;
    const pages = Math.max(1, Math.ceil(total / pageSize));
    if (state.page > pages) state.page = pages;
    if (state.page < 1) state.page = 1;
    const start = (state.page - 1) * pageSize;
    const pageRows = rows.slice(start, start + pageSize);

    document.querySelectorAll("#conf-table th[data-sort]").forEach((th) => {
      if (th.dataset.sort === state.sortKey) th.setAttribute("aria-sort", state.sortDir > 0 ? "ascending" : "descending");
      else th.removeAttribute("aria-sort");
    });
    const tbody = $("#conf-tbody");
    tbody.innerHTML = "";
    pageRows.forEach((r) => {
      const tr = document.createElement("tr");
      const note = r.note ? `<span class="note-tag">${r.note}</span>` : "";
      const site = r.url
        ? ` <a class="conf-site" href="${r.url}" target="_blank" rel="noopener" title="${T.siteTitle}" aria-label="${T.siteTitle}">🔗</a>` : "";
      if (isMisc(r)) tr.className = "misc-row";
      tr.innerHTML =
        `<td class="no">${r.no}</td>` +
        `<td><span class="pill ${r.major.toLowerCase()}">${r.major}</span></td>` +
        `<td>${r.sub}</td>` +
        `<td class="abbr">${favBtn(r.abbr, recKey(r))}<b>${r.abbr}</b></td>` +
        `<td class="name"><a href="#" class="conf-link" data-q="${confQuery(r)}" title="${T.confLinkTitle}">${r.name}</a>${site}</td>` +
        `<td><span class="pill grade-${r.grade.toLowerCase()}">${T.gradeShort(r.grade)}</span></td>` +
        `<td class="next">${nextCell(r)}</td>` +
        `<td>${note}</td>`;
      tbody.appendChild(tr);
    });
    tbody.querySelectorAll(".fav-btn").forEach((b) => { b.dataset.host = "conf-tbody"; });
    $("#empty-msg").hidden = total > 0;
    $("#empty-msg").textContent = state.fav && !favs.size ? T.favEmpty : T.emptyMsg;
    $("#filter-reset").hidden = Object.entries(listFilters()).every(([k, v]) => v === LIST_DEFAULTS[k]);
    $("#table-count").textContent = total;
    renderPagination(total, pages, start, pageRows.length);
  }

  function renderPagination(total, pages, start, shown) {
    const nav = $("#pagination");
    nav.innerHTML = "";
    if (total === 0) return;

    const info = el("span", "page-info",
      T.pageInfo(start + 1, start + shown, total, state.page, pages));
    nav.appendChild(info);

    const go = (p) => { state.page = p; renderTable(); };
    const btn = (label, page, opts = {}) => {
      const b = el("button", "pg-btn", label);
      if (opts.current) b.setAttribute("aria-current", "true");
      if (opts.disabled) b.disabled = true;
      else b.onclick = () => go(page);
      return b;
    };

    nav.appendChild(btn("‹", state.page - 1, { disabled: state.page === 1 }));

    // windowed page numbers with first/last + ellipsis
    const win = 2;
    const nums = new Set([1, pages]);
    for (let p = state.page - win; p <= state.page + win; p++) {
      if (p >= 1 && p <= pages) nums.add(p);
    }
    const sorted = [...nums].sort((a, b) => a - b);
    let prev = 0;
    sorted.forEach((p) => {
      if (p - prev > 1) nav.appendChild(el("span", "pg-ellipsis", "…"));
      nav.appendChild(btn(String(p), p, { current: p === state.page }));
      prev = p;
    });

    nav.appendChild(btn("›", state.page + 1, { disabled: state.page === pages }));
  }

  function renderDeleted() {
    const tbody = $("#deleted-tbody");
    tbody.innerHTML = "";
    const rows = state.year === "ALL"
      ? deleted : deleted.filter((r) => r.year === state.year);
    rows.forEach((r) => {
      const tr = document.createElement("tr");
      tr.innerHTML =
        `<td><span class="pill ${r.major.toLowerCase()}">${r.major}</span></td>` +
        `<td>${r.sub}</td>` +
        `<td class="abbr"><b>${r.abbr}</b></td>` +
        `<td class="name">${r.name}</td>` +
        `<td><span class="pill grade-${r.grade.toLowerCase()}">${r.grade}</span></td>`;
      tbody.appendChild(tr);
    });
    $("#deleted-count").textContent = rows.length;
    $("#deleted-year").textContent =
      state.year === "ALL" ? T.all : state.year;
  }

  /* ---------------- year-over-year 신규/삭제 ---------------- */
  function fillChangeList(ul, arr) {
    ul.innerHTML = "";
    if (!arr.length) { ul.appendChild(el("li", "chg-empty muted", T.none)); return; }
    arr.forEach((r) => {
      const li = el("li", "chg-item",
        `<span class="pill grade-${r.grade.toLowerCase()}">${r.grade}</span>` +
        `<span class="pill ${r.major.toLowerCase()}">${r.major}</span>` +
        `<b class="chg-abbr">${r.abbr}</b>` +
        `<span class="chg-name">${r.name}</span>`);
      li.title = `${r.abbr} — ${r.name}`;
      ul.appendChild(li);
    });
  }

  function renderChanges() {
    const card = $("#changes-card");
    const idx = years.indexOf(state.year);
    const prev = state.year !== "ALL" && idx > 0 ? years[idx - 1] : null;
    if (!prev) { card.hidden = true; return; }   // 첫 연도 또는 '전체 연도'
    card.hidden = false;
    const cur = yearKeys[state.year], old = yearKeys[prev];
    const bySA = (a, b) =>
      (GRADE_RANK[a.grade] - GRADE_RANK[b.grade]) || a.abbr.localeCompare(b.abbr);
    const news = [...cur.values()].filter((r) => !old.has(confKey(r))).sort(bySA);
    const dels = [...old.values()].filter((r) => !cur.has(confKey(r))).sort(bySA);
    $("#changes-sub").textContent = T.vsRange(prev, state.year);
    $("#new-count").textContent = news.length;
    $("#del-count").textContent = dels.length;
    fillChangeList($("#new-list"), news);
    fillChangeList($("#del-list"), dels);
  }

  /* re-render everything that depends on the current year scope */
  function refresh() {
    state.page = 1;
    const rec = scoped();
    renderTiles(rec);
    renderMajor(rec);
    renderGrade(rec);
    renderSub(rec);
    renderTable();
    renderDeleted();
    renderChanges();
    // year filter 옆 요약: 전체 · S(최우수) · A(우수) 학회 수
    const sN = count(rec, (r) => r.grade === "S");
    const aN = count(rec, (r) => r.grade === "A");
    const mN = count(rec, isMisc);
    $("#year-summary").innerHTML =
      T.summaryConf(rec.length) +
      `<i class="ys-dot" style="background:${color("--grade-s")}"></i>S <b>${sN}</b> ` +
      `<i class="ys-dot" style="background:${color("--grade-a")}"></i>A <b>${aN}</b> ` +
      `<i class="ys-dot" style="background:${color("--grade-m")}"></i>${T.mShort} <b>${mN}</b>`;
    // 헤더: KIISE 지정(S+A) 학회 수 + 기타(참고용) 학회 수
    $("#tag-count").textContent = sN + aN;
    $("#tag-misc").textContent = mN ? T.tagMisc(mN) : "";
    $("#tag-year").textContent =
      state.year === "ALL"
        ? (years.length > 1 ? T.yearRange(years[0], years[years.length - 1]) : T.yearOpt(years[0]))
        : T.yearOpt(state.year);
    syncSectionNavs();   // "이전 대비 변동" 버튼은 해당 카드가 있을 때만 노출
  }

  /* ---------------- theme toggle ---------------- */
  function initTheme() {
    const btn = $("#theme-toggle");
    const saved = localStorage.getItem("kiise-theme");
    if (saved) document.documentElement.setAttribute("data-theme", saved);
    btn.onclick = () => {
      const cur = document.documentElement.getAttribute("data-theme");
      const isDark = cur ? cur === "dark"
        : matchMedia("(prefers-color-scheme: dark)").matches;
      const next = isDark ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      localStorage.setItem("kiise-theme", next);
      const rec = scoped();
      renderMajor(rec); renderGrade(rec); renderSub(rec); // color-dependent
    };
  }

  /* clicking a conference name opens the Google search side panel */
  function initConfSearch() {
    $("#conf-tbody").addEventListener("click", (e) => {
      const link = e.target.closest("a.conf-link");
      if (!link) return;
      e.preventDefault();
      openConfSearch(link.dataset.q, link.textContent);
    });
    $("#search-panel-close").onclick = closeConfSearch;
    $("#search-backdrop").onclick = closeConfSearch;
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !$("#search-panel").hidden) closeConfSearch();
    });
  }

  /* ---------------- paper submission deadline calendar ---------------- */
  function initCalendar() {
    const grid = $("#cal-grid");
    const dl = window.KIISE_DEADLINES;
    if (!grid || !dl || !dl.items) { $("#deadline-card").hidden = true; return; }
    let drawUpcoming = null; // set below once the upcoming list is wired up

    // abbr -> record (prefer the latest survey year) for full names in tooltips.
    // 기타(misc) 마감 항목은 기타 학회 레코드와 따로 매칭한다.
    const byAbbr = new Map(), miscByAbbr = new Map();
    for (let i = years.length - 1; i >= 0; i--) {
      allRecords.forEach((r) => {
        const m = isMisc(r) ? miscByAbbr : byAbbr;
        if (r.year === years[i] && !m.has(r.abbr)) m.set(r.abbr, r);
      });
    }
    const recOf = (it) => (it.cat === "misc" ? miscByAbbr : byAbbr).get(it.abbr);
    // 캘린더 분류 필터: 전체 / S / A / 기타
    const catOf = (it) => (it.cat === "misc" ? "M" : (recOf(it) || {}).grade || "");
    const isFav = (it) => favs.has(favKey(it.abbr, it.cat === "misc"));
    const visible = (it) => (calState.cat === "ALL" || catOf(it) === calState.cat)
      && (calState.sub === "ALL" || (recOf(it) || {}).sub === calState.sub)
      && (!calState.fav || isFav(it)) && (!calState.sure || isConfirmed(it));

    // group deadline items by date string
    const byDate = new Map();
    dl.items.forEach((it) => {
      if (!byDate.has(it.date)) byDate.set(it.date, []);
      byDate.get(it.date).push(it);
    });

    // the same filters above the calendar and above the upcoming list, kept in sync
    const redraw = () => {
      drawFilters.forEach((f) => f());
      render();
      if (drawUpcoming) drawUpcoming();
    };
    const setFilter = (patch) => { Object.assign(calState, patch); redraw(); syncUrl(); };
    const drawFilters = [];
    const fields = [...new Map(dl.items.map(recOf).filter(Boolean).map((r) => [r.sub, r.subName]))]
      .sort((a, b) => a[0].localeCompare(b[0]));
    if (!fields.some(([s]) => s === calState.sub)) calState.sub = "ALL";
    onFavChange.push(redraw);
    redrawFilters.calendar = () => {
      if (!fields.some(([s]) => s === calState.sub)) calState.sub = "ALL";
      $("#up-search").value = calState.q;
      redraw();
    };
    [["#cal-filter", "#cal-toggles"], ["#up-filter", "#up-toggles"]].forEach(([catSel, togSel]) => {
      const cf = $(catSel), tg = $(togSel);
      [["ALL", T.all], ["S", T.sChip], ["A", T.aChip], ["M", T.mChip]].forEach(([v, label]) => {
        const b = el("button", "chip", label);
        b.type = "button";
        b.dataset.val = v;
        b.onclick = () => setFilter({ cat: v });
        cf.appendChild(b);
      });
      const field = el("select", "field-select");
      field.setAttribute("aria-label", T.fieldFilter);
      field.appendChild(new Option(T.allSubs, "ALL"));
      fields.forEach(([s, name]) => field.appendChild(new Option(`${s} · ${name}`, s)));
      field.onchange = () => setFilter({ sub: field.value });
      cf.after(field);
      const setFav = toggleChip(tg, () => setFilter({ fav: !calState.fav }));
      const setSure = toggleChip(tg, () => setFilter({ sure: !calState.sure }));
      drawFilters.push(() => {
        setPressed(cf, calState.cat);
        field.value = calState.sub;
        setFav(T.favChip(favs.size), calState.fav);
        setSure(T.sureChip, calState.sure);
      });
    });
    drawFilters.forEach((f) => f());

    // how fresh the data is; a warning when the weekly update has stopped
    const age = daysSince(dl.updated, Date.now());
    const sureN = count(dl.items, isConfirmed);
    document.querySelectorAll(".data-fresh").forEach((n) => {
      const stale = age === null || age > 10;
      n.classList.toggle("stale", stale);
      n.textContent = stale ? T.stale(dl.updated || "?", age === null ? "?" : age)
        : T.fresh(dl.updated, sureN, dl.items.length - sureN);
    });

    // stable per-conference chip color
    const PALETTE = ["#1a73e8", "#0b8457", "#8e24aa", "#e53935", "#f4511e", "#00897b",
                     "#3949ab", "#d81b60", "#6d4c41", "#546e7a", "#689f38", "#5e35b1"];
    const chipColor = (abbr) => {
      let h = 0;
      for (const c of abbr) h = (h * 31 + c.charCodeAt(0)) >>> 0;
      return PALETTE[h % PALETTE.length];
    };

    const pad = (n) => String(n).padStart(2, "0");
    const fmtUtc = (d) => d.toISOString().slice(0, 10);
    const fmt = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
    let cur = new Date(); cur.setDate(1);

    function render() {
      $("#cal-title").textContent = T.calTitle(cur.getFullYear(), cur.getMonth() + 1);
      grid.innerHTML = "";
      const firstDow = cur.getDay();
      const daysInMonth = new Date(cur.getFullYear(), cur.getMonth() + 1, 0).getDate();
      const cells = Math.ceil((firstDow + daysInMonth) / 7) * 7;
      const todayStr = fmt(new Date());
      for (let i = 0; i < cells; i++) {
        const d = new Date(cur.getFullYear(), cur.getMonth(), 1 - firstDow + i);
        const ds = fmt(d);
        const cell = el("div", "cal-cell"
          + (d.getMonth() !== cur.getMonth() ? " out" : "")
          + (ds === todayStr ? " today" : "")
          + (i % 7 === 0 ? " sun" : ""));
        cell.appendChild(el("span", "cal-day", String(d.getDate())));
        (byDate.get(ds) || []).filter(visible).forEach((it) => {
          const kindL = T.kind(it.kind);
          const misc = it.cat === "misc";
          const btn = el("button", "cal-chip" + (misc ? " misc" : "") + (isConfirmed(it) ? "" : " est"), `${isFav(it) ? "★ " : ""}${it.abbr}<span class="cc-more"> ${it.edition} ${kindL}</span>`);
          if (!misc) btn.style.setProperty("--chip", chipColor(it.abbr));
          const rec = recOf(it);
          btn.title = (misc ? T.miscPrefix : "") + T.chipTitle(it.abbr, it.edition, kindL, ds,
            it.note ? T.note(it.note) : "", rec ? rec.name : "", isConfirmed(it));
          btn.onclick = () => {
            const q = encodeURIComponent(`${rec ? rec.name : it.abbr} ${it.edition} call for papers deadline`)
              .replace(/'/g, "%27").replace(/"/g, "%22");
            openConfSearch(q, T.panelTitle(it.abbr, it.edition, kindL));
          };
          cell.appendChild(btn);
        });
        grid.appendChild(cell);
      }
      drawEmpty();
    }

    // a month without a matching deadline: say so and offer the next month that has one
    function drawEmpty() {
      const box = $("#cal-empty"), key = fmt(cur).slice(0, 7);
      const months = [...new Set(dl.items.filter(visible).map((it) => it.date.slice(0, 7)))].sort();
      box.hidden = months.includes(key);
      if (box.hidden) return;
      box.textContent = (calState.fav && !favs.size ? T.favEmpty : T.monthEmpty) + " ";
      const to = months.find((m) => m > key) || months[months.length - 1];
      if (!to) return;
      const [y, m] = to.split("-").map(Number);
      const b = el("button", "btn ghost", T.goMonth(T.calTitle(y, m)));
      b.type = "button";
      b.onclick = () => { cur = new Date(y, m - 1, 1); render(); $("#cal-next").focus({ preventScroll: true }); };
      box.appendChild(b);
    }

    $("#cal-prev").onclick = () => { cur.setMonth(cur.getMonth() - 1); render(); };
    $("#cal-next").onclick = () => { cur.setMonth(cur.getMonth() + 1); render(); };
    $("#cal-today").onclick = () => { cur = new Date(); cur.setDate(1); render(); };

    // 현재 분류 필터에 맞는 마감 일정을 .ics 로 내려받기 (구글·애플·아웃룩 캘린더 가져오기용)
    const icsBtn = $("#cal-ics");
    if (icsBtn) icsBtn.onclick = () => {
      const name = ["kiise-deadlines", calState.cat === "ALL" ? "" : calState.cat,
        calState.sub === "ALL" ? "" : calState.sub, calState.fav ? "favorites" : "", calState.sure ? "confirmed" : ""].filter(Boolean).join("-");
      download(window.KIISE_CAL.buildICS(dl.items.filter(visible), { now: Date.now(), text: T.ics }),
        name + ".ics", "text/calendar;charset=utf-8");
    };

    // 구독 주소: 현재 분류·확정 필터에 맞는 docs/ics/*.ics (scripts/build_feeds.js 가 매주 만든다)
    const subPanel = $("#cal-sub-panel");
    const drawSub = () => {
      const cat = { ALL: T.all, S: T.sChip, A: T.aChip, M: T.mChip }[calState.cat];
      const file = (calState.cat === "ALL" ? "all" : calState.cat.toLowerCase()) + (calState.sure ? "-confirmed" : "") + ".ics";
      const url = new URL("ics/" + file, location.href).href.split(/[?#]/)[0];
      const webcal = url.replace(/^https?:/, "webcal:");
      $("#cal-sub-text").innerHTML = T.subText(cat, calState.sure, calState.fav || calState.sub !== "ALL");
      $("#cal-sub-url").value = url;
      $("#cal-sub-app").href = webcal;
      $("#cal-sub-google").href = "https://calendar.google.com/calendar/render?cid=" + encodeURIComponent(webcal);
    };
    drawFilters.push(drawSub);
    drawSub();
    $("#cal-sub").onclick = () => {
      subPanel.hidden = !subPanel.hidden;
      $("#cal-sub").setAttribute("aria-expanded", String(!subPanel.hidden));
    };
    $("#cal-sub-url").onfocus = (e) => e.target.select();
    $("#cal-sub-copy").onclick = async () => {
      const b = $("#cal-sub-copy"), label = b.textContent;
      let ok = true;
      try { await navigator.clipboard.writeText($("#cal-sub-url").value); } catch (_) { ok = false; }
      b.textContent = ok ? T.linkCopied : T.copyFailed;
      b.disabled = true;
      setTimeout(() => { b.textContent = label; b.disabled = false; }, 1600);
    };
    render();

    // 최근 확정·변경된 마감 (update_deadlines.py 가 기록). 이미 지난 마감은 빼고 현재 필터를 따른다
    const chBox = $("#up-changes");
    const drawChanges = () => {
      const now = Date.now();
      const known = new Map(dl.items.map((it) => [[it.cat, it.abbr, it.edition, it.kind, it.date].join("|"), it]));
      const rows = (dl.changes || [])
        .map((c) => [c, known.get([c.cat, c.abbr, c.edition, c.kind, c.date].join("|"))])
        .filter(([, it]) => it && visible(it) && deadlineInstant(it) >= now);
      const fresh = count(rows, ([c]) => { const d = daysSince(c.on, now); return d !== null && d <= 7; });
      chBox.hidden = !rows.length;
      chBox.querySelector("summary").textContent = T.changesTitle(rows.length, fresh);
      const ul = chBox.querySelector("ul");
      ul.innerHTML = "";
      rows.forEach(([c, it]) => {
        const li = el("li", "", `<span class="up-badge ch-${c.type}">${T.changeType[c.type]}</span>` +
          `<b>${it.abbr} ${it.edition}</b> <span>${T.kind(it.kind)}</span> ` +
          `<span class="ch-date">${c.from ? `<s>${c.from}</s> → ` : ""}<strong>${c.date}</strong></span>` +
          `<span class="muted">${T.changeSeen(c.on)}</span>`);
        ul.appendChild(li);
      });
    };
    drawFilters.push(drawChanges);
    drawChanges();

    /* -------- upcoming deadlines list below the calendar -------- */
    const upList = $("#upcoming-list");
    if (upList) {
      const LIMIT = 12;
      const allItems = dl.items
        .map((it) => Object.assign({ _t: deadlineInstant(it) }, it))
        .sort((a, b) => a._t - b._t || a.abbr.localeCompare(b.abbr));
      const moreBtn = $("#upcoming-more");
      let expanded = false;

      function searchFor(it) {
        const rec = recOf(it);
        const q = encodeURIComponent(`${rec ? rec.name : it.abbr} ${it.edition} call for papers deadline`)
          .replace(/'/g, "%27").replace(/"/g, "%22");
        openConfSearch(q, T.panelTitle(it.abbr, it.edition, T.kind(it.kind)));
      }

      // 학회별 과년도 등재 논문수 (DBLP, data/publications.json). 약칭의 ACM/IEEE 접두어는 무시.
      const pubs = window.KIISE_PUBLICATIONS;
      const pubKey = (a) => String(a).replace(/^(ACM|IEEE)\s+/i, "").toUpperCase();
      const pubByAbbr = {};
      if (pubs && Array.isArray(pubs.records)) pubs.records.forEach((r) => { pubByAbbr[pubKey(r.abbr)] = r; });
      function pubLine(it) {
        const r = pubByAbbr[pubKey(it.abbr)];
        if (!r || !pubs.years) return `<p class="up-pubs muted">${T.upPubsNone}</p>`;
        const rows = pubs.years.map((y, i) => [y, r.counts[i]]).filter((x) => x[1] > 0).slice(-3).reverse();
        return rows.length ? `<p class="up-pubs">${T.upPubs(rows, r.source || "DBLP")}</p>` : `<p class="up-pubs muted">${T.upPubsNone}</p>`;
      }

      const upSearch = $("#up-search");
      upSearch.value = calState.q;
      upSearch.addEventListener("input", () => {
        calState.q = upSearch.value.trim(); expanded = false; drawUpcoming(); syncUrl();
      });
      const matches = (it, q) => {
        const rec = recOf(it);
        return `${it.abbr} ${it.edition} ${rec ? rec.name + " " + rec.subName : ""}`.toLowerCase().includes(q);
      };

      const upcomingNow = (now) => {
        const q = calState.q.toLowerCase();
        return allItems.filter((it) => it._t >= now && visible(it) && (!q || matches(it, q)));
      };
      $("#up-csv").onclick = () => {
        const rows = upcomingNow(Date.now()).map((it) => {
          const r = recOf(it) || {}, k = kstParts(it._t);
          return [`${fmtUtc(k)} ${pad(k.getUTCHours())}:${pad(k.getUTCMinutes())}`, ...deadlineCsv(it), it.abbr, it.edition,
            r.name, T.gradeShort(catOf(it) || "M"), r.sub, r.subName, it.note ? T.note(it.note) : "", r.url];
        });
        download(toCSV([T.upCsvHead, ...rows]), "kiise-upcoming-deadlines.csv", "text/csv;charset=utf-8");
      };

      drawUpcoming = function () {
        // the list is rebuilt every minute: put keyboard focus back on the same star or name
        const buttons = () => [...upList.querySelectorAll(".fav-btn, .up-open")];
        const keyOf = (b) => b.dataset.fav || b.dataset.open;
        const had = buttons().indexOf(document.activeElement);
        const key = had >= 0 ? keyOf(document.activeElement) : "";
        const nth = buttons().slice(0, had + 1).filter((b) => keyOf(b) === key).length - 1;
        upList.innerHTML = "";
        const now = Date.now();
        const upcoming = upcomingNow(now);
        upcoming.slice(0, expanded ? upcoming.length : LIMIT).forEach((it) => {
          const k = kstParts(it._t); // KST 기준 마감 일시
          const left = it._t - now;
          const days = Math.floor(left / 86400000);
          const hours = Math.floor(left % 86400000 / 3600000);
          const mins = Math.floor(left % 3600000 / 60000);
          const dday = days;
          const kstDate = `${k.getUTCFullYear()}.${pad(k.getUTCMonth() + 1)}.${pad(k.getUTCDate())}`;
          const kstTime = `${pad(k.getUTCHours())}:${pad(k.getUTCMinutes())}`;
          const srcTz = it.tz || "AoE";
          const srcLine = srcTz === "KST" ? "" :
            `<span class="up-src">${T.upOrig(it.date.replace(/-/g, "."), it.time || "23:59", srcTz, !it.time)}</span>`;
          const rec = recOf(it);
          const misc = it.cat === "misc";
          const li = el("li", "up-item" + (misc ? " misc" : ""));
          if (!misc) li.style.borderLeftColor = chipColor(it.abbr);
          li.innerHTML =
            `<div class="up-dday${dday <= 7 ? " near" : ""}">` +
              `${dday === 0 ? "D-Day" : "D-" + dday}` +
              `<span class="up-left">${T.upLeft(days, hours, mins)}</span>` +
              `<span class="up-date">${kstDate} (${T.dow[k.getUTCDay()]})</span>` +
              `<span class="up-time">${kstTime} KST</span>` +
              srcLine +
            `</div>` +
            `<div class="up-body">` +
              `<div class="up-title">${favBtn(it.abbr, favKey(it.abbr, misc))}<button type="button" class="up-open" data-open="${[it.abbr, it.edition, it.kind, it.date].join("|")}">${it.abbr} ${it.edition}</button>` +
                (rec ? `<span class="up-badge">${rec.subName}</span>` +
                       `<span class="pill grade-${rec.grade.toLowerCase()}">${T.upGrade(rec.grade)}</span>` +
                       `<span class="pill ${rec.major.toLowerCase()}">${rec.major}</span>` : "") +
                (isConfirmed(it) ? "" : `<span class="up-badge est">${T.estBadge}</span>`) +
              `</div>` +
              `<p class="up-kind">${T.kindLine(T.kind(it.kind), it.note ? T.note(it.note) : "")}</p>` +
              (rec ? `<p class="up-name">${rec.name}</p>` : "") +
              pubLine(it) +
            `</div>`;
          li.title = T.upClickTitle;
          li.onclick = () => searchFor(it);
          upList.appendChild(li);
        });
        upList.querySelectorAll(".fav-btn").forEach((b) => { b.dataset.host = "upcoming-list"; });
        if (had >= 0) {
          const same = buttons().filter((b) => keyOf(b) === key);
          const again = same[nth] || same[0] || buttons()[0];
          if (again) again.focus({ preventScroll: true });
        }
        if (!upcoming.length) upList.appendChild(el("li", "empty", calState.fav && !favs.size ? T.favEmpty : T.none));
        moreBtn.hidden = upcoming.length <= LIMIT;
        moreBtn.textContent = expanded ? T.collapse : T.more(upcoming.length - LIMIT);
      };
      moreBtn.onclick = () => { expanded = !expanded; drawUpcoming(); };
      drawUpcoming();
      setInterval(drawUpcoming, 60000); // 남은 시간을 1분마다 갱신
    }
  }

  /* ---------------- 개최지별(한국/일본) 학회 현황 (view-korea) ---------------- */
  function initKorea() {
    const kr = window.KIISE_KOREA;
    const body = $("#korea-body");
    if (!body) return;
    if (!kr || !kr.items || !kr.items.length) {
      $("#korea-empty").hidden = false;
      return;
    }
    const special = new Set(kr.specialWatch || []);
    const today = new Date(); today.setHours(0, 0, 0, 0);
    const todayISO = today.getFullYear() + "-" +
      String(today.getMonth() + 1).padStart(2, "0") + "-" +
      String(today.getDate()).padStart(2, "0");
    const fmtDot = (iso) => iso.replace(/-/g, ".");
    const FLAG = { KR: "🇰🇷", JP: "🇯🇵" };
    const countryOf = (it) => it.country || "KR"; // 이전 데이터 호환

    // 특별 관리 대상(빨간색) 학회 안내 — 두 나라 공통
    $("#korea-special-note").innerHTML =
      `<span class="kr-note-label">${T.krSpecialLabel}</span>` +
      [...special].map((a) => {
        const hosted = kr.items.some((it) => it.abbr === a);
        return `<span class="kr-special-chip${hosted ? " hosted" : ""}">${a}</span>`;
      }).join("");

    function deadlineCell(it) {
      return (it.deadlines || []).map((d) => {
        const diff = Math.floor((deadlineInstant(d) - Date.now()) / 86400000);   // AoE unless stated otherwise
        const badge = diff < 0
          ? `<span class="kr-dday past">${T.krClosed}</span>`
          : `<span class="kr-dday${diff <= 30 ? " near" : ""}">${diff === 0 ? "D-Day" : "D-" + diff}</span>`;
        const note = d.note ? ` <span class="muted">(${T.note(d.note)})</span>` : "";
        return `<div class="kr-dl">${badge}<span class="kr-dl-date">${fmtDot(d.date)}</span> ` +
               `<span class="kr-dl-kind">${T.kind(d.kind)}</span>${note}</div>`;
      }).join("") || `<span class="muted">${T.krTBA}</span>`;
    }

    function renderRows(tbody, items, flag) {
      items.forEach((it) => {
        const rec = dlByAbbr.get(it.abbr);
        const isSp = special.has(it.abbr);
        const ended = it.end && it.end < todayISO;
        const tr = document.createElement("tr");
        tr.className = (isSp ? "kr-special" : "") + (ended ? " kr-ended" : "");
        const pills = rec
          ? ` <span class="pill grade-${rec.grade.toLowerCase()}">${rec.grade}</span>` +
            `<span class="pill ${rec.major.toLowerCase()}">${rec.major}</span>`
          : "";
        const star = isSp ? `<span class="kr-star" title="${T.krSpecialTitle}">★</span> ` : "";
        // 자동 감지·미확정 항목 표시 (주간 스캔이 채운 후보)
        const review = it.needsReview
          ? ` <span class="kr-review" title="${T.krReviewTitle}">${T.krReview}</span>` : "";
        const place = (LANG === "en" ? (it.cityEn || it.city) : it.city) +
          (it.venue ? ` · ${it.venue}` : "");
        const dateCell = (it.start && it.end)
          ? `${fmtDot(it.start)} ~ ${fmtDot(it.end)}` +
            (ended ? ` <span class="kr-dday past">${T.krEnded}</span>` : "")
          : `<span class="muted">${T.krTBA}</span>`;
        tr.innerHTML =
          `<td class="kr-name-cell">${star}<b class="kr-abbr">${it.abbr} ${it.edition}</b>${pills}${review}` +
          `<div class="kr-fullname">${it.name}</div></td>` +
          `<td class="kr-dl-cell">${deadlineCell(it)}</td>` +
          `<td class="kr-place">${flag} ${place}</td>` +
          `<td class="kr-dates">${dateCell}</td>` +
          `<td><a class="kr-site" href="${it.site}" target="_blank" rel="noopener">${T.krSiteLink}</a></td>`;
        tbody.appendChild(tr);
      });
    }

    // 나라별 섹션(한국 → 일본), 각 섹션은 연도별 표로 구성
    function renderCountry(country) {
      const cItems = kr.items.filter((it) => countryOf(it) === country);
      const sec = el("section", "kr-country");
      sec.id = "kr-country-" + country;   // scroll target for the section sub-nav
      sec.appendChild(el("h3", "kr-country-heading",
        `${FLAG[country]} ${T.krCountry(country)} <span class="changes-badge">${cItems.length}</span>`));
      if (!cItems.length) {
        sec.appendChild(el("p", "kr-country-empty muted", T.krCountryEmpty(country)));
        body.appendChild(sec);
        return;
      }
      const years = [...new Set(cItems.map((it) => it.year))].sort();
      years.forEach((y) => {
        const items = cItems.filter((it) => it.year === y)
          .sort((a, b) => (a.start || "").localeCompare(b.start || "") || a.abbr.localeCompare(b.abbr));
        sec.appendChild(el("h4", "kr-year-heading",
          `${T.yearOpt(y)} <span class="changes-badge">${items.length}</span>`));
        const scroll = el("div", "table-scroll");
        const table = el("table", "kr-table",
          `<thead><tr>` +
          `<th>${T.krColName}</th><th>${T.krColDeadline}</th><th>${T.krColPlace}</th>` +
          `<th>${T.krColSchedule}</th><th>${T.krColSite}</th>` +
          `</tr></thead>`);
        const tbody = document.createElement("tbody");
        renderRows(tbody, items, FLAG[country]);
        table.appendChild(tbody);
        scroll.appendChild(table);
        sec.appendChild(scroll);
      });
      body.appendChild(sec);
    }

    body.innerHTML = "";
    renderCountry("KR");
    renderCountry("JP");

    body.appendChild(el("p", "kr-updated muted",
      T.krUpdated(fmtDot(kr.updated || ""))));
  }

  /* ---------------- in-view quick-jump sub-navigation ---------------- */
  // Every view (대시보드 / 개최지별 / 달력 / 목록) opens with a row of menu buttons
  // pinned to the top. Clicking one jumps straight to that section so the reader
  // never has to scroll the page down to find it. Each link has a stable hash URL
  // and a data-target pointing at the id of the section it reveals.
  const sectionNavs = [];   // {syncVisibility} handles, refreshed by syncSectionNavs()

  // Every main menu tab (dashboard.html, korea.html …) and every sub-menu entry
  // (major.html, upcoming.html …) has its own page, generated from index.html by
  // scripts/build_section_pages.py. A direct visit opens that generated page;
  // inside the site the History API swaps the URL without reloading, since every
  // page carries the same markup.
  const PAGE_RE = /^[\w-]+\.html$/;
  const pageOf = new Map();          // section id or view name -> "major.html"
  const targetOfPage = new Map();    // "major" -> {section: "major-card"} | {view: "korea"}
  document.querySelectorAll(".section-nav a[data-target], .view-tabs a[data-view]").forEach((a) => {
    const href = a.getAttribute("href") || "";
    if (!PAGE_RE.test(href)) return;
    const key = a.dataset.target || a.dataset.view;
    pageOf.set(key, href);
    targetOfPage.set(href.replace(/\.html$/, ""),
      a.dataset.target ? { section: key } : { view: key });
  });
  // target addressed by the URL path (GitHub Pages also serves /major for major.html)
  const pathTarget = () => targetOfPage.get(
    decodeURIComponent(location.pathname.split("/").pop()).replace(/\.html$/, "")) || {};
  const pageUrl = (key) => new URL(pageOf.get(key), location.href).href;
  // "<menu label> · <site title>" for a page URL, the bare site title for index.html
  function setTitle(key) {
    const sel = `.section-nav a[data-target="${window.CSS.escape(key || "")}"], ` +
                `.view-tabs a[data-view="${window.CSS.escape(key || "")}"]`;
    const link = key && pageOf.has(key) && document.querySelector(sel);
    document.title = link
      ? `${link.textContent.replace(/^[^\p{L}\p{N}]+/u, "").trim()} · ${T.docTitle}`
      : T.docTitle;
  }

  function initSectionNav(nav) {
    const btns = [...nav.querySelectorAll("[data-target]")];
    if (!btns.length) return;
    const header = $(".site-header");
    // on phones the header scrolls away (style.css), so nothing has to be reserved for it
    const headerH = () => (header && getComputedStyle(header).position === "sticky" ? header.offsetHeight : 0);

    // keep the sticky sub-nav parked right below the (also sticky) site header
    function positionNav() { nav.style.top = headerH() + "px"; }
    positionNav();
    window.addEventListener("resize", positionNav);

    function scrollToTarget(id, smooth = true) {
      const target = document.getElementById(id);
      if (!target) return;
      if (target.tagName === "DETAILS") target.open = true;   // reveal collapsed sections
      const offset = headerH() + nav.offsetHeight + 16;
      const y = target.getBoundingClientRect().top + window.scrollY - offset;
      if (smooth) {
        window.scrollTo({ top: Math.max(0, y), behavior: "smooth" });
      } else {
        const root = document.documentElement;
        const previous = root.style.scrollBehavior;
        root.style.scrollBehavior = "auto";
        window.scrollTo(0, Math.max(0, y));
        requestAnimationFrame(() => { root.style.scrollBehavior = previous; });
      }
    }
    btns.forEach((b) => b.addEventListener("click", (event) => {
      event.preventDefault();
      const href = b.getAttribute("href");
      const url = href && new URL(href, location.href).href;
      if (url && url !== location.origin + location.pathname) history.pushState(null, "", url);
      syncUrl();
      if (pageOf.has(b.dataset.target)) setTitle(b.dataset.target);
      scrollToTarget(b.dataset.target, event.isTrusted);
      setActive(b.dataset.target);
    }));

    // scrollspy: highlight whichever section currently sits in the viewport band.
    // Track the live set of intersecting targets and mark the topmost (button order).
    const setActive = (id) => {
      btns.forEach((b) => b.classList.toggle("active", b.dataset.target === id));
      showActive();
    };
    // the menu is one scrolling row on phones: keep the active entry in sight
    function showActive() {
      const b = btns.find((x) => x.classList.contains("active"));
      if (b && nav.scrollWidth > nav.clientWidth) nav.scrollLeft = b.offsetLeft - 20;
    }
    showActive();
    if ("IntersectionObserver" in window) {
      const visible = new Set();
      const io = new IntersectionObserver((entries) => {
        entries.forEach((e) => {
          if (e.isIntersecting) visible.add(e.target.id); else visible.delete(e.target.id);
        });
        const active = btns.map((b) => b.dataset.target).find((id) => visible.has(id));
        if (active) setActive(active);
      }, { rootMargin: "-45% 0px -45% 0px", threshold: 0 });
      btns.forEach((b) => {
        const t = document.getElementById(b.dataset.target);
        if (t) io.observe(t);
      });
    }

    // hide a menu button whose target is absent or currently hidden
    // (e.g. "이전 대비 변동" only exists for years that have a predecessor)
    function syncVisibility() {
      btns.forEach((b) => {
        const t = document.getElementById(b.dataset.target);
        b.hidden = !t || t.hidden;
      });
      nav.hidden = btns.every((b) => b.hidden);
    }
    syncVisibility();
    sectionNavs.push({
      syncVisibility,
      has: (id) => btns.some((b) => b.dataset.target === id),
      jump: (id) => { scrollToTarget(id, false); setActive(id); },
    });
  }

  function initSectionNavs() {
    document.querySelectorAll(".section-nav").forEach(initSectionNav);
  }
  function syncSectionNavs() { sectionNavs.forEach((n) => n.syncVisibility()); }

  /* ---------------- view menu (대시보드 / 한국 개최 / 달력 / 목록 / 이메일 발송관리) ---------------- */
  function initViews() {
    const tabs = document.querySelectorAll(".view-tabs [data-view]");
    const views = {
      dashboard: $("#view-dashboard"),
      korea: $("#view-korea"),
      calendar: $("#view-calendar"),
      list: $("#view-list"),
      email: $("#view-email"),
    };
    function show(name) {
      if (!views[name]) name = "dashboard";
      Object.entries(views).forEach(([k, v]) => { if (v) v.hidden = k !== name; });
      tabs.forEach((b) => b.classList.toggle("active", b.dataset.view === name));
      // 📧 이메일 발송관리: load data/email.json only when the view is first opened
      if (name === "email" && window.KIISE_EMAIL_ADMIN) window.KIISE_EMAIL_ADMIN.activate();
    }
    // open whatever the URL points at: a sub-menu page (major.html), a main menu
    // page (korea.html), or a legacy #section / #view hash, which is rewritten to
    // its page URL. Returns the section id, if any.
    function route(initial = false, fromHistory = false) {
      const hash = location.hash.slice(1);
      let { section, view } = hash
        ? (document.getElementById(hash) ? { section: hash } : { view: hash })
        : pathTarget();
      if (!section && !view && initial) {
        ({ section, view } = document.documentElement.dataset);
      }
      const sectionTarget = section && document.getElementById(section);
      const sectionView = sectionTarget && sectionTarget.closest('[id^="view-"]');
      if (!sectionView) section = null;
      if (!views[view]) view = null;
      const key = section || view;
      if (hash && pageOf.has(key)) history.replaceState(null, "", pageUrl(key));
      show(section ? sectionView.id.replace("view-", "") : view || "dashboard");
      if (section) {
        if (sectionTarget.tagName === "DETAILS") sectionTarget.open = true;
        sectionView.querySelectorAll(".section-nav [data-target]").forEach((link) => {
          link.classList.toggle("active", link.dataset.target === section);
        });
      }
      setTitle(key);
      if (fromHistory) restoreFilters();
      syncUrl();
      return section;
    }
    tabs.forEach((tab) => tab.addEventListener("click", (event) => {
      event.preventDefault();
      const url = new URL(tab.getAttribute("href"), location.href).href;
      if (url !== location.origin + location.pathname) history.pushState(null, "", url);
      route();
      window.scrollTo(0, 0);
    }));
    window.addEventListener("hashchange", () => route());
    // back/forward between pages changes only the path: re-open and scroll.
    // Scrolling is ours — the browser's restore would fight the view switch.
    if ("scrollRestoration" in history) history.scrollRestoration = "manual";
    window.addEventListener("popstate", () => {
      const section = route(false, true);
      if (section) jumpToSection(section); else window.scrollTo(0, 0);
    });
    route(true);
  }
  function jumpToSection(id) {
    // scroll only: the address is already right, so nothing may be added to the history
    const nav = sectionNavs.find((n) => n.has(id));
    if (nav) nav.jump(id);
  }

  /* ---------------- apply language to static markup ---------------- */
  function applyLang() {
    document.documentElement.lang = LANG;
    const btn = $("#lang-toggle");
    if (btn) {
      btn.textContent = LANG === "ko" ? "EN" : "한국어";
      btn.onclick = () => {
        localStorage.setItem("kiise-lang", LANG === "ko" ? "en" : "ko");
        location.reload();
      };
    }
    if (LANG === "en") {
      [["title", "data-en-title"], ["aria-label", "data-en-aria"]].forEach(([attr, src]) =>
        document.querySelectorAll(`[${src}]`).forEach((n) => n.setAttribute(attr, n.getAttribute(src))));
    }
    if (T.static) {
      Object.entries(T.static).forEach(([sel, html]) => {
        document.querySelectorAll(sel).forEach((n) => { n.innerHTML = html; });
      });
    }
    $("#search").placeholder = T.searchPh;
    if (T.upSearchPh) { $("#up-search").placeholder = T.upSearchPh; $("#up-search").setAttribute("aria-label", T.upSearchPh.replace(/^\W+/, "")); }
  }

  /* ---------------- monthly deadline column chart (design ported from conference_field) ---------------- */
  const _today0 = () => { const d = new Date(); d.setHours(0, 0, 0, 0); return d; };
  function monthKeys12() {
    const t = _today0(), out = [];
    for (let i = 0; i < 12; i++) {
      const d = new Date(t.getFullYear(), t.getMonth() + i, 1);
      out.push({ key: `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`,
                 year: d.getFullYear(), month: d.getMonth() + 1 });
    }
    return out;
  }
  function niceScale(max) {
    if (max <= 0) return { max: 1, step: 1 };
    const raw = max / 5, pow = Math.pow(10, Math.floor(Math.log10(raw)));
    const step = [1, 2, 2.5, 5, 10].find((m) => m * pow >= raw) * pow;
    return { max: Math.ceil(max / step) * step, step };
  }
  const fmtNum = (n) => Number(n).toLocaleString(LANG === "en" ? "en-US" : "ko-KR");
  const tipHTML = (lines) => lines.map((ln) => ln.value == null
    ? `<b>${ln.label}</b>`
    : `<div class="tt-line">${ln.swatch ? `<i class="tt-dot" style="background:${ln.swatch}"></i>` : ""}` +
      `<b>${ln.value}</b> <span class="tt-sub">${ln.label}</span></div>`).join("");
  const attachTip = (mark, linesFn) => bindTip(mark, () => tipHTML(linesFn()));

  function columnChart(container, items) {
    const scale = niceScale(Math.max(...items.map((i) => i.value), 1));
    container.innerHTML = "";
    const plot = el("div", "cc-plot");
    for (let v = 0; v <= scale.max; v += scale.step) {
      const line = el("div", "cc-gridline" + (v === 0 ? " baseline" : ""));
      line.style.bottom = (v / scale.max) * 100 + "%";
      plot.appendChild(line);
      const tick = el("span", "cc-tick", fmtNum(v));
      tick.style.bottom = (v / scale.max) * 100 + "%";
      plot.appendChild(tick);
    }
    const cols = el("div", "cc-cols");
    const maxVal = Math.max(...items.map((i) => i.value));
    items.forEach((item) => {
      const slot = el("div", "cc-slot");
      if (item.value === maxVal && item.value > 0)
        slot.appendChild(el("span", "cc-cap", fmtNum(item.value)));
      const col = el("button", "cc-col" + (item.value === 0 ? " zero" : "") + (item.selected ? " selected" : ""));
      col.type = "button";
      col.style.height = Math.max((item.value / scale.max) * 100, item.value > 0 ? 1 : 0) + "%";
      col.setAttribute("aria-label", item.aria);
      if (item.onClick) col.addEventListener("click", item.onClick);
      attachTip(col, item.tipLines);
      if (item.segments && item.value > 0) {
        col.classList.add("stacked");
        item.segments.forEach((seg) => {
          if (!seg.value) return;
          const s = el("div", "cc-seg " + (seg.cls || ""));
          s.style.flexGrow = seg.value;
          col.appendChild(s);
        });
      }
      slot.appendChild(col); cols.appendChild(slot);
    });
    plot.appendChild(cols); container.appendChild(plot);
    const xl = el("div", "cc-xlabels" + (items.length > 8 ? " dense" : ""));
    items.forEach((item) => {
      const lab = el("span", "cc-xlabel");
      lab.appendChild(el("span", null, item.label));
      if (item.sub) lab.appendChild(el("span", "cc-xsub", item.sub));
      xl.appendChild(lab);
    });
    container.appendChild(xl);
  }

  // abbr -> record (latest survey year) for full names in the month detail
  const dlByAbbr = new Map();
  for (let i = years.length - 1; i >= 0; i--)
    allRecords.forEach((r) => {
      if (r.year === years[i] && !isMisc(r) && !dlByAbbr.has(r.abbr)) dlByAbbr.set(r.abbr, r);
    });
  // 대시보드 월별 차트는 KIISE 지정(S/A) 학회 마감만 집계 — 기타(참고용)는 달력 화면에서만 표시
  const kiiseDeadlines = () =>
    ((window.KIISE_DEADLINES && window.KIISE_DEADLINES.items) || []).filter((it) => it.cat !== "misc");

  function monthStats() {
    const items = kiiseDeadlines();
    const empty = () => ({ n: 0, paper: 0, abstract: 0, other: 0, confirmed: 0, estimated: 0, confs: new Set() });
    const by = {};
    items.forEach((it) => {
      const k = it.date.slice(0, 7);
      const m = by[k] || (by[k] = empty());
      m.n++;
      m[it.kind === "논문" ? "paper" : it.kind === "초록" ? "abstract" : "other"]++;
      m[isConfirmed(it) ? "confirmed" : "estimated"]++;
      m.confs.add(it.abbr);
    });
    return monthKeys12().map((mk) => {
      const m = by[mk.key] || empty();
      return { ...mk, count: m.n, paper: m.paper, abstract: m.abstract, other: m.other,
               confirmed: m.confirmed, estimated: m.estimated, confCount: m.confs.size };
    });
  }

  function renderMonthDetail(stats) {
    const sel = stats.find((s) => s.key === state.dashMonth) || stats[0];
    $("#month-detail-heading").textContent = T.mcDetail(sel.year, T.month[sel.month - 1], sel.count);
    const box = $("#month-detail"); box.innerHTML = "";
    const items = kiiseDeadlines()
      .filter((it) => it.date.slice(0, 7) === sel.key)
      .sort((a, b) => a.date.localeCompare(b.date) || a.abbr.localeCompare(b.abbr));
    if (!items.length) { box.appendChild(el("p", "empty", T.none)); return; }
    items.forEach((it) => {
      const rec = dlByAbbr.get(it.abbr), kindL = T.kind(it.kind);
      const item = el("button", "month-item");
      item.type = "button";
      item.innerHTML =
        `<span class="mi-date">${it.date.slice(5).replace("-", ".")}</span>` +
        `<span class="mi-abbr">${it.abbr}</span>` +
        `<span class="mi-name">${rec ? rec.name : it.abbr}</span>` +
        `<span class="mi-kind">${kindL} ${T.deadlineWord}</span>`;
      item.onclick = () => {
        const q = encodeURIComponent(`${rec ? rec.name : it.abbr} ${it.edition} call for papers deadline`)
          .replace(/'/g, "%27").replace(/"/g, "%22");
        openConfSearch(q, T.panelTitle(it.abbr, it.edition, kindL));
      };
      box.appendChild(item);
    });
  }

  function renderMonthChart() {
    const host = $("#month-chart");
    if (!host) return;
    if (!window.KIISE_DEADLINES) { const c = $("#month-card"); if (c) c.hidden = true; return; }
    const stats = monthStats();
    if (!state.dashMonth || !stats.some((s) => s.key === state.dashMonth)) state.dashMonth = stats[0].key;
    columnChart(host, stats.map((s, i) => {
      const ml = T.month[s.month - 1];
      return {
        label: ml,
        sub: (i === 0 || s.month === 1) ? String(s.year) : undefined,
        value: s.count,
        selected: s.key === state.dashMonth,
        aria: T.mcAria(s.year, ml, s.paper, s.abstract, s.confCount),
        onClick: () => { state.dashMonth = s.key; renderMonthChart(); },
        segments: [
          { value: s.paper, cls: "cc-seg-paper" },
          { value: s.abstract, cls: "cc-seg-abstract" },
          { value: s.other, cls: "cc-seg-other" },
        ],
        tipLines: () => [
          { label: T.calTitle(s.year, s.month) },
          { value: T.mcCase(s.paper), label: T.mcPaper, swatch: color("--cs") },
          { value: T.mcCase(s.abstract), label: T.mcAbstract, swatch: color("--chart-2") },
          { value: fmtNum(s.confCount), label: T.donutUnit },
        ],
      };
    }));
    $("#legend-month").innerHTML =
      `<span><i style="background:${color("--cs")}"></i> ${T.mcPaper}</span>` +
      `<span><i style="background:${color("--chart-2")}"></i> ${T.mcAbstract}</span>`;
    renderMonthDetail(stats);
  }

  /* ---------------- boot ---------------- */
  applyLang();
  initFavs();
  buildFilters();
  initConfSearch();
  initCalendar();
  initKorea();
  initSectionNavs();
  initViews();
  refresh();
  renderMonthChart();
  syncSectionNavs();   // month-card 등 렌더 후 최종 버튼 노출 상태 동기화
  // Re-apply a direct section URL after dynamic charts/lists have established
  // their final heights; otherwise content inserted above can shift the target.
  const bootPath = location.pathname;
  window.setTimeout(() => {
    if (location.pathname !== bootPath) return;       // the visitor has already moved on
    const id = location.hash.slice(1) || pathTarget().section || document.documentElement.dataset.section;
    if (id) jumpToSection(id);
  }, 150);
  initTheme();
})();
