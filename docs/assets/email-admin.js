/* 📧 이메일 발송관리 — edits data/email.json and commits it through the GitHub API.
 *
 * The site is static (GitHub Pages), so settings are read from the repository
 * (GitHub contents API, falling back to raw.githubusercontent.com) and written back
 * with a Personal Access Token the visitor enters. Unsaved edits stay in this
 * browser (localStorage) until committed. GitHub Actions
 * (.github/workflows/upcoming-deadline-email.yml → scripts/send_upcoming_email.py)
 * then sends the "⏳ 다가오는 마감" digest on the configured schedule.
 *
 * Recipient addresses belong in the repository secret EMAIL_TO, because the file is
 * public. A secret can be written but never read back, so once email.json has no
 * "receivers" (secretMode) the list is kept in this browser only and the page offers
 * its value for copying into the secret. It is never committed in that mode.
 *
 * Exposes window.KIISE_EMAIL_ADMIN.activate(), called by app.js the first time
 * the 📧 view is shown (nothing is fetched on the other pages).
 */
(function () {
  "use strict";

  const LS_GH = "kiise-email-gh";        // {owner, repo, branch, path, token?}
  const LS_DRAFT = "kiise-email-draft";  // {cfg, baseline, source}
  const LS_RCPT = "kiise-email-rcpt";    // {list, copied} recipients in secretMode (this browser only)
  const DAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"];
  // UI language: same switch as the rest of the site (the EN/한국어 button in the header)
  const EN = (function () { try { return localStorage.getItem("kiise-lang") === "en"; } catch (_) { return false; } })();
  const t = (ko, en) => (EN ? en : ko);
  const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
  const I18N = (window.KIISE_I18N && window.KIISE_I18N[EN ? "en" : "ko"]) || {};
  const kindLabel = (k) => (I18N.kind ? I18N.kind(k) : k);      // 초록/논문 → Abstract/Paper
  const DAY_LABEL = EN ? { MON: "Mon", TUE: "Tue", WED: "Wed", THU: "Thu", FRI: "Fri", SAT: "Sat", SUN: "Sun" }
                       : { MON: "월", TUE: "화", WED: "수", THU: "목", FRI: "금", SAT: "토", SUN: "일" };
  const DOW_LABEL = EN ? ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
                       : ["일", "월", "화", "수", "목", "금", "토"];      // Date#getUTCDay order
  const GRADE_LABEL = EN ? { S: "Top (S)", A: "Excellent (A)", M: "Other" }
                         : { S: "최우수(S)", A: "우수(A)", M: "기타" };

  /* Static markup of the 📧 view (docs/index.html) is Korean; elements carry their English text in
     data-en / data-en-title / data-en-placeholder / data-en-aria, applied here when EN is selected. */
  function applyStaticLang() {
    if (!EN) return;
    document.querySelectorAll("#view-email [data-en]").forEach((n) => { n.innerHTML = n.dataset.en; });
    [["title", "data-en-title"], ["placeholder", "data-en-placeholder"], ["aria-label", "data-en-aria"]]
      .forEach(([attr, src]) => document.querySelectorAll(`#view-email [${src}]`)
        .forEach((n) => n.setAttribute(attr, n.getAttribute(src))));
  }
  applyStaticLang();
  const KST_OFFSET = 9 * 3600 * 1000;    // Asia/Seoul has no DST
  const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
  const KEY_ORDER = ["_comment", "enabled", "smtp_host", "smtp_port", "smtp_user", "sender",
    "sender_name", "schedule", "dday", "categories", "send_if_empty", "page_url", "receivers"];
  const DEFAULTS = {
    _comment: "다가오는 마감 이메일 발송 설정 — 웹페이지 '📧 이메일 발송관리' 메뉴에서 편집·커밋할 수 있습니다. " +
      "이 파일은 공개되므로 비밀번호와 주소는 넣지 말고 저장소 Secret GMAIL_APP_PASSWORD, EMAIL_TO(수신자), SMTP_USER(발신 계정)로 등록하세요.",
    enabled: true,
    smtp_host: "smtp.gmail.com",
    smtp_port: 587,
    smtp_user: "",
    sender: "",
    sender_name: "KIISE 학회 마감 알림",
    schedule: { timezone: "Asia/Seoul", days: ["MON"], time: "07:00" },
    dday: 7,
    categories: ["S", "A", "M"],
    send_if_empty: true,
    page_url: "https://aigovsensing.github.io/conference_kiise/upcoming.html",
    receivers: [],
  };

  const $ = (sel) => document.querySelector(sel);
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const store = {
    get(k) { try { return JSON.parse(localStorage.getItem(k) || "null"); } catch (_) { return null; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (_) { /* private mode */ } },
    del(k) { try { localStorage.removeItem(k); } catch (_) { /* ignore */ } },
  };
  const b64encode = (s) => {
    let bin = "";
    new TextEncoder().encode(s).forEach((b) => { bin += String.fromCharCode(b); });
    return btoa(bin);
  };
  const b64decode = (b) =>
    new TextDecoder().decode(Uint8Array.from(atob(b.replace(/\s/g, "")), (c) => c.charCodeAt(0)));
  const clampDday = (v, dflt) => {
    const n = parseInt(v, 10);
    return Number.isFinite(n) ? Math.max(0, Math.min(365, n)) : dflt;
  };

  let cfg = null;        // settings being edited
  let baseline = null;   // serialized settings as last loaded from / committed to GitHub
  let source = "";       // where baseline came from
  let loadError = "";
  let started = false;
  let secretMode = true; // recipients live in the secret EMAIL_TO, not in email.json

  /* ---------------- toast ---------------- */
  let toastTimer = 0;
  function toast(msg, ms = 3500) {
    const t = $("#em-toast");
    if (!t) return;
    t.textContent = msg;
    t.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { t.hidden = true; }, ms);
  }

  /* ---------------- settings model ---------------- */
  function normalize(raw) {
    const c = Object.assign({}, JSON.parse(JSON.stringify(DEFAULTS)), raw || {});
    c.schedule = Object.assign({}, DEFAULTS.schedule, c.schedule || {});
    c.schedule.days = (c.schedule.days || []).map((d) => String(d).toUpperCase().slice(0, 3))
      .filter((d) => DAYS.includes(d));
    if (!/^\d{1,2}:\d{2}$/.test(c.schedule.time || "")) c.schedule.time = "07:00";
    c.dday = clampDday(c.dday, 7);
    c.categories = (c.categories || []).filter((x) => GRADE_LABEL[x]);
    c.receivers = (c.receivers || []).map((r) => (typeof r === "string" ? { email: r } : r || {}))
      .filter((r) => r.email)
      .map((r) => Object.assign({}, r, {
        email: String(r.email).trim(),
        name: r.name || "",
        dday: r.dday == null || r.dday === "" ? null : clampDday(r.dday, null),
        enabled: r.enabled !== false,
      }));
    return c;
  }
  function serialize(c, secret = secretMode) {
    const out = {};
    KEY_ORDER.forEach((k) => { if (k in c) out[k] = c[k]; });
    Object.keys(c).forEach((k) => { if (!(k in out)) out[k] = c[k]; });
    if (secret) delete out.receivers;     // never write the addresses to the public file
    out.schedule.days = DAYS.filter((d) => out.schedule.days.includes(d));
    out.smtp_port = parseInt(out.smtp_port, 10) || 587;
    return JSON.stringify(out, null, 2) + "\n";
  }
  // baseline null = the repository settings were never read: what is shown are defaults, not edits
  const isDirty = () => cfg && baseline != null && serialize(cfg) !== baseline;
  const usesSecret = (raw) => !((raw && raw.receivers) || []).length;
  const canonical = (text) => {
    try { const raw = JSON.parse(text); return serialize(normalize(raw), usesSecret(raw)); } catch (_) { return text; }
  };
  /** Value of the secret EMAIL_TO for the current list. */
  const secretValue = () => JSON.stringify(cfg.receivers.map((r) => {
    const o = { email: r.email };
    if (r.name) o.name = r.name;
    if (r.dday != null) o.dday = r.dday;
    if (r.enabled === false) o.enabled = false;
    return o;
  }));
  const localRecipients = () => normalize({ receivers: (store.get(LS_RCPT) || {}).list }).receivers;

  /* ---------------- GitHub settings form ---------------- */
  function initGhForm() {
    const g = store.get(LS_GH) || {};
    let owner = g.owner, repo = g.repo;
    if ((!owner || !repo) && location.hostname.endsWith("github.io")) {
      owner = owner || location.hostname.split(".")[0];
      repo = repo || location.pathname.split("/").filter(Boolean)[0] || "";
    }
    $("#gh-owner").value = owner || "aigovsensing";
    $("#gh-repo").value = repo || "conference_kiise";
    $("#gh-branch").value = g.branch || "main";
    $("#gh-path").value = g.path || "data/email.json";
    if (g.token) { $("#gh-token").value = g.token; $("#gh-remember").checked = true; }
    ["#gh-owner", "#gh-repo", "#gh-branch", "#gh-path"].forEach((s) =>
      $(s).addEventListener("change", () => { saveGh(); renderSecret(); }));
    $("#gh-token").addEventListener("change", saveGh);
    $("#gh-remember").addEventListener("change", () => {
      saveGh();
      toast($("#gh-remember").checked ? t("토큰을 이 브라우저에 기억합니다.", "The token will be remembered in this browser.") : t("기억된 토큰을 지웠습니다.", "Cleared the remembered token."));
    });
    $("#gh-forget").onclick = () => {
      $("#gh-token").value = ""; $("#gh-remember").checked = false; saveGh();
      toast(t("저장된 토큰을 삭제했습니다.", "Deleted the saved token."));
    };
  }
  function gh() {
    return {
      owner: $("#gh-owner").value.trim(),
      repo: $("#gh-repo").value.trim(),
      branch: $("#gh-branch").value.trim() || "main",
      path: ($("#gh-path").value.trim() || "data/email.json").replace(/^\/+/, ""),
      token: $("#gh-token").value.trim(),
    };
  }
  function saveGh() {
    const g = gh();
    const keep = { owner: g.owner, repo: g.repo, branch: g.branch, path: g.path };
    if ($("#gh-remember").checked && g.token) keep.token = g.token;
    store.set(LS_GH, keep);
  }
  const apiUrl = (g) => `https://api.github.com/repos/${encodeURIComponent(g.owner)}/` +
    `${encodeURIComponent(g.repo)}/contents/${g.path.split("/").map(encodeURIComponent).join("/")}`;
  const headers = (g) => Object.assign({ Accept: "application/vnd.github+json" },
    g.token ? { Authorization: "Bearer " + g.token } : {});

  /** Current file on GitHub → {text, sha} (sha only via the API), or throws. */
  async function fetchRemote(g) {
    const r = await fetch(`${apiUrl(g)}?ref=${encodeURIComponent(g.branch)}`,
      { headers: headers(g), cache: "no-store" }).catch(() => null);
    if (r && r.ok) {
      const j = await r.json();
      return { text: b64decode(j.content || ""), sha: j.sha, via: "GitHub API" };
    }
    if (r && r.status === 404) throw new Error(t("파일 없음 (404)", "File not found (404)"));
    // unauthenticated rate limit etc. → raw CDN (may lag a few minutes behind)
    const raw = await fetch(`https://raw.githubusercontent.com/${g.owner}/${g.repo}/` +
      `${g.branch}/${g.path}?t=${Date.now()}`, { cache: "no-store" }).catch(() => null);
    if (raw && raw.ok) return { text: await raw.text(), sha: null, via: "raw.githubusercontent.com" };
    throw new Error(r ? `HTTP ${r.status}` : t("네트워크 오류", "Network error"));
  }

  /** 📬 Result of the last delivery, recorded by GitHub Actions next to the settings file. */
  async function loadDelivery() {
    const box = $("#em-delivery");
    let s;
    try {
      const g = gh();
      s = JSON.parse((await fetchRemote(Object.assign(g, { path: g.path.replace(/[^/]*$/, "email_state.json") }))).text);
    } catch (_) { box.hidden = true; return; }        // optional information: never blocks the page
    if (!s || !s.last_run) { box.hidden = true; return; }
    const bad = s.last_failed > 0 || !!s.last_error;
    const from = s.address_source || {};
    const when = String(s.last_run).slice(0, 16).replace("T", " ") + " KST";
    box.className = "em-delivery" + (bad ? " err" : "");
    box.textContent = (bad ? "⚠️ " : "📬 ") + t("마지막 발송 결과: ", "Last delivery: ") + when + " · " +
      (s.last_mode === "force" ? t("수동", "manual") : t("예약", "scheduled")) + " · " +
      t(`성공 ${s.last_sent || 0}명 · 실패 ${s.last_failed || 0}명`, `${s.last_sent || 0} sent · ${s.last_failed || 0} failed`) +
      (s.last_error ? ` — ${s.last_error}` : "") +
      (from.receivers ? " · " + t("수신자 출처: ", "recipients from: ") +
        (from.receivers === "secret" ? "Secret EMAIL_TO" : "data/email.json") : "");
    if (s.retry) box.textContent += " · " + t("자동 재시도 예정", "will retry automatically");
    box.hidden = false;
  }

  async function load(discardDraft = false) {
    const draft = !discardDraft && store.get(LS_DRAFT);
    if (draft && draft.cfg && draft.baseline != null) {
      secretMode = usesSecret(draft.cfg);
      cfg = normalize(draft.cfg);
      if (secretMode) cfg.receivers = localRecipients();
      baseline = draft.baseline;
      source = draft.source || "";
      loadError = "";
      renderAll();
      return;
    }
    store.del(LS_DRAFT);
    setStatus("", t("설정 불러오는 중…", "Loading settings…"), "");
    const g = gh();
    try {
      const { text, via } = await fetchRemote(g);
      const raw = JSON.parse(text);
      secretMode = usesSecret(raw);
      cfg = normalize(raw);
      if (secretMode) cfg.receivers = localRecipients();
      baseline = canonical(text);   // formatting-only differences are not edits
      source = `${g.owner}/${g.repo}@${g.branch}:${g.path} (${via})`;
      loadError = "";
    } catch (err) {
      secretMode = true;
      cfg = normalize({ receivers: (store.get(LS_RCPT) || {}).list });
      baseline = null;
      source = "";
      loadError = `${g.owner}/${g.repo}@${g.branch}:${g.path} — ${err.message}`;
    }
    renderAll();
  }

  function changed() {
    if (secretMode) {
      store.set(LS_RCPT, { list: cfg.receivers, copied: (store.get(LS_RCPT) || {}).copied });
    }
    store.set(LS_DRAFT, isDirty() ? { cfg: JSON.parse(serialize(cfg)), baseline, source } : null);
    if (!isDirty()) store.del(LS_DRAFT);
    renderPreview();
    renderRecipients();
    renderSecret();
    renderJson();
    renderStatus();
  }

  /* ---------------- status bar ---------------- */
  function setStatus(kind, title, sub) {
    const box = $("#em-status");
    box.className = "em-status" + (kind ? " " + kind : "");
    $("#em-status-title").textContent = title;
    $("#em-status-sub").textContent = sub;
  }
  function renderStatus() {
    if (isDirty()) {
      setStatus("dirty", t("● 커밋되지 않은 변경사항이 있습니다", "● You have uncommitted changes"),
        t("이 브라우저에만 임시 저장되었습니다 — 💾 GitHub에 커밋해야 실제 발송에 반영됩니다.",
          "Saved only in this browser for now — commit with 💾 Commit to GitHub for them to take effect."));
    } else if (loadError) {
      setStatus("err", t("저장소에서 설정을 불러오지 못해 기본값을 표시합니다", "Could not load settings from the repository — showing defaults"), loadError);
    } else {
      setStatus("ok", t("✓ 저장소 설정과 동일합니다", "✓ Same as the repository settings"), t("출처: ", "Source: ") + source);
    }
  }

  /* ---------------- KST date helpers ---------------- */
  // A "KST date" is a Date whose UTC fields hold the Seoul wall-clock time.
  const kstNow = () => new Date(Date.now() + KST_OFFSET);
  const ymd = (d) => d.toISOString().slice(0, 10);
  const dayCode = (d) => DAYS[(d.getUTCDay() + 6) % 7];
  function nextSlot() {
    const now = kstNow();
    const [hh, mm] = cfg.schedule.time.split(":").map(Number);
    for (let i = 0; i <= 7; i++) {
      const d = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate() + i, hh, mm));
      if (cfg.schedule.days.includes(dayCode(d)) && d > now) return d;
    }
    return null;
  }

  /* ---------------- deadline items (same data as ⏳ 다가오는 마감) ---------------- */
  let itemsCache = null;
  function items() {
    if (itemsCache) return itemsCache;
    const dl = (window.KIISE_DEADLINES || {}).items || [];
    const data = window.KIISE_DATA || { records: [], years: [] };
    const byAbbr = new Map(), miscByAbbr = new Map();
    (data.years || []).slice().reverse().forEach((y) => data.records.forEach((r) => {
      if (r.year !== y) return;
      const m = r.grade === "M" ? miscByAbbr : byAbbr;
      if (!m.has(r.abbr)) m.set(r.abbr, r);
    }));
    itemsCache = dl.map((it) => {
      const misc = it.cat === "misc";
      const rec = (misc ? miscByAbbr : byAbbr).get(it.abbr) || {};
      return Object.assign({}, it, { grade: misc ? "M" : rec.grade || "", name: rec.name || "" });
    });
    return itemsCache;
  }
  /** deadlines between baseDate (YYYY-MM-DD) and D-dday, filtered by category */
  function pick(baseDate, dday) {
    const base = Date.parse(baseDate + "T00:00:00Z");
    const every = ["S", "A", "M"].every((c) => cfg.categories.includes(c));
    return items().map((it) => Object.assign({ left: Math.round((Date.parse(it.date + "T00:00:00Z") - base) / 864e5) }, it))
      .filter((it) => it.left >= 0 && it.left <= dday &&
        (cfg.categories.includes(it.grade) || (every && !it.grade)))
      .sort((a, b) => a.date.localeCompare(b.date) || a.abbr.localeCompare(b.abbr));
  }
  const fmtDay = (d) => `${ymd(d).replace(/-/g, ".")} (${DOW_LABEL[d.getUTCDay()]})`;
  function previewBase() {
    const slot = cfg.enabled && cfg.schedule.days.length ? nextSlot() : null;
    return { slot, date: slot ? ymd(slot) : ymd(kstNow()) };
  }

  /* ---------------- schedule card ---------------- */
  function initSchedule() {
    const days = $("#em-days");
    DAYS.forEach((d) => {
      const b = document.createElement("button");
      b.type = "button"; b.className = "chip"; b.dataset.val = d; b.textContent = DAY_LABEL[d];
      b.onclick = () => {
        const on = cfg.schedule.days.includes(d);
        cfg.schedule.days = on ? cfg.schedule.days.filter((x) => x !== d) : cfg.schedule.days.concat(d);
        renderSchedule(); changed();
      };
      days.appendChild(b);
    });
    const quick = $("#em-dday-quick");
    [3, 7, 14, 30].forEach((n) => {
      const b = document.createElement("button");
      b.type = "button"; b.className = "chip"; b.dataset.val = String(n); b.textContent = "D-" + n;
      b.onclick = () => { cfg.dday = n; renderSchedule(); changed(); };
      quick.appendChild(b);
    });
    $("#em-enabled").onchange = (e) => { cfg.enabled = e.target.checked; changed(); };
    $("#em-time").onchange = (e) => {
      if (/^\d{2}:\d{2}$/.test(e.target.value)) { cfg.schedule.time = e.target.value; changed(); }
    };
    $("#em-dday").oninput = (e) => {
      if (e.target.value === "") return;
      cfg.dday = clampDday(e.target.value, cfg.dday);
      renderDdayQuick(); changed();
    };
    $("#em-dday").onchange = renderSchedule;
    document.querySelectorAll("#em-cats input").forEach((cb) => {
      cb.onchange = () => {
        cfg.categories = [...document.querySelectorAll("#em-cats input:checked")].map((x) => x.value);
        changed();
      };
    });
    $("#em-send-empty").onchange = (e) => { cfg.send_if_empty = e.target.checked; changed(); };
    [["#em-smtp-host", "smtp_host"], ["#em-smtp-port", "smtp_port"], ["#em-smtp-user", "smtp_user"],
     ["#em-sender", "sender"], ["#em-sender-name", "sender_name"], ["#em-page-url", "page_url"]]
      .forEach(([sel, key]) => {
        $(sel).oninput = (e) => {
          cfg[key] = key === "smtp_port" ? parseInt(e.target.value, 10) || 587 : e.target.value.trim();
          changed();
        };
      });
  }
  function renderDdayQuick() {
    document.querySelectorAll("#em-dday-quick .chip").forEach((b) =>
      b.setAttribute("aria-pressed", String(Number(b.dataset.val) === cfg.dday)));
  }
  function renderSchedule() {
    $("#em-enabled").checked = cfg.enabled !== false;
    document.querySelectorAll("#em-days .chip").forEach((b) =>
      b.setAttribute("aria-pressed", String(cfg.schedule.days.includes(b.dataset.val))));
    $("#em-time").value = cfg.schedule.time.padStart(5, "0");
    $("#em-dday").value = cfg.dday;
    renderDdayQuick();
    document.querySelectorAll("#em-cats input").forEach((cb) => {
      cb.checked = cfg.categories.includes(cb.value);
    });
    $("#em-send-empty").checked = cfg.send_if_empty !== false;
    $("#em-smtp-host").value = cfg.smtp_host || "";
    $("#em-smtp-port").value = cfg.smtp_port || 587;
    $("#em-smtp-user").value = cfg.smtp_user || "";
    $("#em-sender").value = cfg.sender || "";
    $("#em-sender-name").value = cfg.sender_name || "";
    $("#em-page-url").value = cfg.page_url || "";
  }
  function renderPreview() {
    const { slot, date } = previewBase();
    const head = $("#em-next");
    if (cfg.enabled === false) {
      head.textContent = t("⏸️ 자동 발송이 꺼져 있습니다", "⏸️ Automatic sending is off");
    } else if (!cfg.schedule.days.length) {
      head.textContent = t("⚠️ 발송 요일을 하나 이상 선택하세요", "⚠️ Select at least one sending day");
    } else {
      const days = DAYS.filter((d) => cfg.schedule.days.includes(d)).map((d) => DAY_LABEL[d]).join(EN ? ", " : "·");
      head.textContent = t(`📬 다음 발송 예정: ${fmtDay(slot)} ${cfg.schedule.time} KST  (매주 ${days})`,
                           `📬 Next send: ${fmtDay(slot)} ${cfg.schedule.time} KST  (every ${days})`);
    }
    const list = pick(date, cfg.dday);
    const active = cfg.receivers.filter((r) => r.enabled !== false).length;
    const who = secretMode && !cfg.receivers.length ? t("수신자는 Secret에 등록된 목록", "recipients from the secret")
      : t(`수신자 ${active}명`, plural(active, "recipient"));
    const noSend = !list.length && !cfg.send_if_empty;
    $("#em-preview-sub").innerHTML = EN
      ? `As of ${slot ? esc(fmtDay(slot)) + " (send time)" : "today"}: <b>${plural(list.length, "deadline")}</b> within <b>D-${cfg.dday}</b> · ${who}` +
        (noSend ? " — nothing is sent when there are no deadlines" : "")
      : (slot ? `${esc(fmtDay(slot))} 발송 시점` : "오늘") +
        ` 기준 <b>D-${cfg.dday}</b> 이내 마감 <b>${list.length}건</b> · ${who}` +
        (noSend ? " — 마감이 없으면 발송하지 않습니다" : "");
    const ol = $("#em-preview-list");
    ol.innerHTML = "";
    list.forEach((it) => {
      const li = document.createElement("li");
      const cls = it.left <= 3 ? "dd soon" : it.left <= 7 ? "dd near" : "dd";
      const d = new Date(Date.parse(it.date + "T00:00:00Z"));
      li.innerHTML = `<span class="${cls}">${it.left === 0 ? "D-Day" : "D-" + it.left}</span>` +
        `<span class="when">${esc(fmtDay(d))}</span>` +
        `<span class="what"><b>${esc(it.abbr)} ${esc(it.edition)}</b> ${esc(kindLabel(it.kind))}${t(" 마감", " deadline")}` +
        (it.grade ? ` · ${GRADE_LABEL[it.grade]}` : "") +
        (it.status === "confirmed" ? "" : ` <span class="muted">${t("(예상)", "(est.)")}</span>`) + `</span>`;
      ol.appendChild(li);
    });
    if (!list.length) {
      const li = document.createElement("li");
      li.className = "muted";
      li.textContent = t(`D-${cfg.dday} 이내에 예정된 마감이 없습니다.`, `No deadlines within D-${cfg.dday}.`);
      ol.appendChild(li);
    }
  }

  /* ---------------- recipients card ---------------- */
  function initRecipients() {
    $("#em-add").addEventListener("submit", (e) => {
      e.preventDefault();
      const email = $("#em-add-email").value.trim();
      if (!EMAIL_RE.test(email)) { toast(t("올바른 이메일 주소를 입력하세요.", "Enter a valid email address.")); return; }
      if (cfg.receivers.some((r) => r.email.toLowerCase() === email.toLowerCase())) {
        toast(t("이미 등록된 수신자입니다.", "That recipient is already registered.")); return;
      }
      const dd = $("#em-add-dday").value;
      cfg.receivers.push({ email, name: $("#em-add-name").value.trim(),
        dday: dd === "" ? null : clampDday(dd, null), enabled: true });
      $("#em-add").reset();
      changed();
      toast(secretMode
        ? t(`수신자 추가: ${email} — 값을 복사해 Secret EMAIL_TO에 등록해야 반영됩니다.`, `Added ${email} — copy the value into the secret EMAIL_TO to apply.`)
        : t(`수신자 추가: ${email} — 💾 GitHub에 커밋해야 반영됩니다.`, `Added ${email} — commit with 💾 Commit to GitHub to apply.`));
    });
    $("#em-secret-copy").onclick = async () => {
      const value = secretValue();
      try { await navigator.clipboard.writeText(value); }
      catch (_) { window.prompt(t("아래 값을 복사하세요 (Ctrl+C)", "Copy this value (Ctrl+C)"), value); }
      // also keeps the list in this browser for when email.json no longer has it
      store.set(LS_RCPT, { list: cfg.receivers, copied: value });
      renderSecret();
      toast(t("값을 복사했습니다 — Secret EMAIL_TO에 붙여 넣으세요.", "Copied — paste it into the secret EMAIL_TO."), 5000);
    };
  }
  /** The note under the table: where the addresses are and whether the secret needs an update. */
  function renderSecret() {
    const g = gh();
    $("#em-secret-open").href = `https://github.com/${encodeURIComponent(g.owner)}/${encodeURIComponent(g.repo)}/settings/secrets/actions`;
    $("#em-secret-copy").disabled = !cfg.receivers.length;
    const box = $("#em-secret"), msg = $("#em-secret-msg");
    const pending = cfg.receivers.length > 0 && secretValue() !== (store.get(LS_RCPT) || {}).copied;
    box.classList.toggle("warn", !secretMode || pending);
    if (!secretMode) {
      msg.innerHTML = t("⚠️ 지금은 수신자 주소가 공개 파일 <code>data/email.json</code>에 있어 누구나 볼 수 있습니다. 값을 복사해 Secret <code>EMAIL_TO</code>로 등록하고 발신 Gmail 주소도 Secret <code>SMTP_USER</code>로 등록한 다음, 시험 발송이 되면 파일에서 주소를 지우세요.",
        "⚠️ Recipient addresses are currently in the public file <code>data/email.json</code>. Copy the value into the secret <code>EMAIL_TO</code>, add the sender's Gmail address as the secret <code>SMTP_USER</code>, and once a test send works, remove the addresses from the file.");
    } else if (!cfg.receivers.length) {
      msg.innerHTML = t("🔐 수신자는 Secret <code>EMAIL_TO</code>에 있습니다. Secret은 다시 읽을 수 없어 이 브라우저에는 목록이 보이지 않습니다. 바꾸려면 <b>전체 수신자</b>를 여기에 입력한 뒤 값을 복사해 등록하세요.",
        "🔐 Recipients are in the secret <code>EMAIL_TO</code>. Secrets cannot be read back, so this browser has no list to show. To change it, enter <b>all recipients</b> here, then copy the value into the secret.");
    } else if (pending) {
      msg.innerHTML = t("● 목록이 바뀌었습니다 — 값을 복사해 Secret <code>EMAIL_TO</code>를 갱신해야 실제 발송에 반영됩니다. (💾 GitHub에 커밋으로는 반영되지 않습니다)",
        "● The list has changed — copy the value into the secret <code>EMAIL_TO</code> for it to take effect. (💾 Commit to GitHub does not update it.)");
    } else {
      msg.innerHTML = t("🔐 이 브라우저에 저장된 목록이며, 마지막으로 복사한 값과 같습니다. 실제 발송은 Secret <code>EMAIL_TO</code>에 등록된 값을 따릅니다.",
        "🔐 This list is stored in this browser and matches the value you last copied. Sending uses whatever is in the secret <code>EMAIL_TO</code>.");
    }
  }
  function renderRecipients() {
    const tbody = $("#em-rcpt-body");
    // don't rebuild while the user is typing inside the table (keeps focus/caret)
    if (tbody.contains(document.activeElement) && tbody.dataset.n === String(cfg.receivers.length)) {
      tbody.querySelectorAll("tr").forEach((tr, i) => {
        const r = cfg.receivers[i];
        tr.classList.toggle("off", r.enabled === false);
        tr.querySelector(".em-count").textContent = countLabel(r);
      });
      return;
    }
    tbody.innerHTML = "";
    tbody.dataset.n = String(cfg.receivers.length);
    cfg.receivers.forEach((r, i) => {
      const tr = document.createElement("tr");
      tr.classList.toggle("off", r.enabled === false);
      tr.innerHTML =
        `<td>${i + 1}</td>` +
        `<td class="em-email"><input type="email" value="${esc(r.email)}" aria-label="${t("이메일", "Email")}"></td>` +
        `<td><input value="${esc(r.name)}" placeholder="${t("(선택)", "(optional)")}" aria-label="${t("이름", "Name")}"></td>` +
        `<td><span class="em-inline"><span class="em-dprefix">D-</span><input type="number" min="0" max="365" ` +
          `value="${r.dday == null ? "" : r.dday}" placeholder="${cfg.dday}" aria-label="${t("D-day (비우면 기본값)", "D-day (empty = default)")}"></span></td>` +
        `<td class="em-count"></td>` +
        `<td><input type="checkbox" ${r.enabled === false ? "" : "checked"} aria-label="${t("수신", "Receive")}"></td>` +
        `<td><button type="button" class="btn ghost icon" title="${t("삭제", "Delete")}" aria-label="${t("삭제", "Delete")}">🗑️</button></td>`;
      const [emailIn, nameIn, ddIn, onIn] = tr.querySelectorAll("input");
      emailIn.onchange = () => {
        const v = emailIn.value.trim();
        if (!EMAIL_RE.test(v)) { toast(t("올바른 이메일 주소를 입력하세요.", "Enter a valid email address.")); emailIn.value = r.email; return; }
        r.email = v; changed();
      };
      nameIn.oninput = () => { r.name = nameIn.value.trim(); changed(); };
      ddIn.oninput = () => { r.dday = ddIn.value === "" ? null : clampDday(ddIn.value, null); changed(); };
      onIn.onchange = () => { r.enabled = onIn.checked; changed(); };
      tr.querySelector("button").onclick = () => {
        if (!confirm(t(`${r.email} 수신자를 삭제할까요?`, `Delete recipient ${r.email}?`))) return;
        cfg.receivers.splice(i, 1);
        tbody.dataset.n = "";
        changed();
      };
      tr.querySelector(".em-count").textContent = countLabel(r);
      tbody.appendChild(tr);
    });
    $("#em-rcpt-empty").hidden = cfg.receivers.length > 0;
    $("#em-rcpt-empty").textContent = secretMode ? t("이 브라우저에 저장된 목록이 없습니다.", "No list stored in this browser.")
      : t("등록된 수신자가 없습니다.", "No recipients yet.");
  }
  function countLabel(r) {
    const dday = r.dday == null ? cfg.dday : r.dday;
    const c = pick(previewBase().date, dday).length;
    return EN ? `D-${dday} · ${c}` : `D-${dday} · ${c}건`;
  }

  /* ---------------- JSON preview / manual fallback ---------------- */
  function renderJson() { $("#em-json-pre").textContent = serialize(cfg); }
  function initJson() {
    $("#em-copy").onclick = async () => {
      try { await navigator.clipboard.writeText(serialize(cfg)); toast(t("클립보드에 복사했습니다.", "Copied to the clipboard.")); }
      catch (_) { toast(t("복사 실패 — 다운로드를 사용하세요.", "Copy failed — use the download instead.")); }
    };
    $("#em-download").onclick = () => {
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([serialize(cfg)], { type: "application/json" }));
      a.download = "email.json";
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    };
  }

  /* ---------------- commit / test send ---------------- */
  function needToken(g) {
    if (g.owner && g.repo && g.token) return false;
    toast(t("⚙️ GitHub Token 관리에서 Owner·Repo·Token을 입력하세요.", "⚙️ Enter Owner, Repo and Token under GitHub Token."));
    document.getElementById("email-github-card").scrollIntoView({ behavior: "smooth", block: "start" });
    $("#em-gh").open = true;
    setTimeout(() => $(g.token ? "#gh-owner" : "#gh-token").focus(), 400);
    return true;
  }
  function validate() {
    if (!cfg.schedule.days.length) return t("발송 요일을 하나 이상 선택하세요.", "Select at least one sending day.");
    if (!cfg.categories.length) return t("학회 분류를 하나 이상 선택하세요.", "Select at least one category.");
    const bad = cfg.receivers.find((r) => !EMAIL_RE.test(r.email));
    if (bad) return t(`잘못된 이메일 주소: ${bad.email}`, `Invalid email address: ${bad.email}`);
    return "";
  }
  async function commit() {
    const g = gh();
    if (needToken(g)) return;
    const problem = validate();
    if (problem) { toast(problem); return; }
    saveGh();
    const text = serialize(cfg);
    const btns = [$("#em-save"), $("#gh-commit")];
    btns.forEach((b) => { b.disabled = true; b.dataset.label = b.textContent; b.textContent = t("커밋 중…", "Committing…"); });
    try {
      let sha;
      const cur = await fetch(`${apiUrl(g)}?ref=${encodeURIComponent(g.branch)}`,
        { headers: headers(g), cache: "no-store" });
      if (cur.ok) {
        const j = await cur.json();
        sha = j.sha;
        const remoteText = b64decode(j.content || "");
        let remoteSecret = true;
        try { remoteSecret = usesSecret(JSON.parse(remoteText)); } catch (_) { /* broken file: gets replaced */ }
        if (remoteSecret !== secretMode) {   // an old draft must not bring the addresses back (or drop them)
          toast(t("저장소의 수신자 보관 방식이 바뀌었습니다 — 🔄 불러오기 후 다시 편집하세요.", "The repository now stores recipients differently — 🔄 Reload, then edit again."), 7000);
          return;
        }
        if (baseline == null) {              // loading failed earlier: never replace real settings with defaults
          toast(t("저장소 설정을 아직 불러오지 못했습니다 — 🔄 불러오기 후 다시 편집하세요.", "The repository settings have not been loaded yet — 🔄 Reload, then edit again."), 7000);
          return;
        }
        const remote = canonical(remoteText);
        if (remote === text) { baseline = text; changed(); toast(t("변경사항이 없습니다 — 이미 저장소와 같습니다.", "No changes — already identical to the repository.")); return; }
        if (remote !== baseline &&
            !confirm(t("불러온 이후 저장소의 email.json이 다른 곳에서 변경되었습니다.\n덮어쓸까요?", "email.json in the repository was changed elsewhere since you loaded it.\nOverwrite it?"))) return;
      } else if (cur.status !== 404) {
        const err = await cur.json().catch(() => ({}));
        throw new Error(err.message || `HTTP ${cur.status}`);
      }
      const res = await fetch(apiUrl(g), {
        method: "PUT", headers: headers(g),
        body: JSON.stringify(Object.assign({
          message: "chore(email): update upcoming-deadline email settings via dashboard",
          content: b64encode(text), branch: g.branch,
        }, sha ? { sha } : {})),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.message || `HTTP ${res.status}`);
      }
      baseline = text;
      source = `${g.owner}/${g.repo}@${g.branch}:${g.path} (GitHub API)`;
      loadError = "";
      changed();
      toast(t("✓ GitHub 커밋 완료 — 다음 발송부터 반영됩니다.", "✓ Committed to GitHub — applies from the next send."), 5000);
    } catch (err) {
      toast(t("커밋 실패: ", "Commit failed: ") + err.message +
        (/Bad credentials|Resource not accessible|403|401/.test(err.message)
          ? t(" (토큰 권한 Contents: Read and write 확인)", " (check the token has Contents: Read and write)") : ""), 7000);
    } finally {
      btns.forEach((b) => { b.disabled = false; b.textContent = b.dataset.label; });
    }
  }
  /** 🧪 지금 로그인 테스트 — verifies the token (login, repo access, write permission, file/branch). */
  async function testLogin() {
    const g = gh();
    if (!g.token) { needToken(g); return; }
    if (!g.owner || !g.repo) { needToken(g); return; }
    saveGh();
    const btn = $("#gh-test"), box = $("#gh-test-result");
    const label = btn.textContent;
    btn.disabled = true; btn.textContent = t("확인 중…", "Checking…");
    const lines = [];
    let ok = true;
    const show = () => {
      box.hidden = false;
      box.className = "em-note " + (ok ? "ok" : "warn");
      box.innerHTML = lines.map((l) => `<div>${l}</div>`).join("");
    };
    const call = async (url) => {
      const r = await fetch(url, { headers: headers(g), cache: "no-store" });
      const body = await r.json().catch(() => ({}));
      return { r, body };
    };
    const base = `https://api.github.com/repos/${encodeURIComponent(g.owner)}/${encodeURIComponent(g.repo)}`;
    try {
      // 1) token → GitHub account
      const me = await call("https://api.github.com/user");
      if (me.r.status === 401) {
        ok = false;
        lines.push(t("❌ <b>로그인 실패</b> — 토큰이 잘못되었거나 만료/폐기되었습니다 (Bad credentials).", "❌ <b>Login failed</b> — the token is invalid, expired or revoked (Bad credentials)."));
        return;
      }
      if (!me.r.ok) {
        ok = false;
        lines.push(`❌ <b>${t("로그인 실패", "Login failed")}</b> — ${esc(me.body.message || "HTTP " + me.r.status)}`);
        return;
      }
      lines.push(`✅ <b>${t("로그인 성공", "Login successful")}</b> — <b>@${esc(me.body.login)}</b>` +
        (me.body.name ? ` (${esc(me.body.name)})` : "") + t(" 계정으로 인증되었습니다.", " — authenticated with this account."));
      const exp = me.r.headers.get("github-authentication-token-expiration");
      if (exp) lines.push(`⏳ ${t("토큰 만료", "Token expires")}: ${esc(exp)}`);

      // 2) repository access + write permission
      const repo = await call(base);
      if (repo.r.status === 404) {
        ok = false;
        lines.push(t(`❌ 저장소 <b>${esc(g.owner)}/${esc(g.repo)}</b>에 접근할 수 없습니다 — Owner/Repo 철자 또는 토큰의 Repository access 범위를 확인하세요.`,
          `❌ Cannot access repository <b>${esc(g.owner)}/${esc(g.repo)}</b> — check the Owner/Repo spelling and the token's Repository access scope.`));
      } else if (!repo.r.ok) {
        ok = false;
        lines.push(`❌ ${t("저장소 확인 실패", "Repository check failed")} — ${esc(repo.body.message || "HTTP " + repo.r.status)}`);
      } else {
        const perm = repo.body.permissions || {};
        if (perm.push || perm.admin || perm.maintain) {
          lines.push(t(`✅ 저장소 <b>${esc(repo.body.full_name)}</b> 쓰기 권한 확인`, `✅ Write access to <b>${esc(repo.body.full_name)}</b> confirmed`));
        } else {
          ok = false;
          lines.push(t(`❌ 저장소 <b>${esc(repo.body.full_name)}</b>는 읽기만 가능합니다 — <b>Contents: Read and write</b> 권한이 필요합니다.`,
            `❌ <b>${esc(repo.body.full_name)}</b> is read-only for this token — <b>Contents: Read and write</b> permission is required.`));
        }
        // 3) branch + file
        const f = await call(`${apiUrl(g)}?ref=${encodeURIComponent(g.branch)}`);
        if (f.r.ok) {
          lines.push(t(`✅ <code>${esc(g.branch)}</code> 브랜치의 <code>${esc(g.path)}</code> 읽기 성공`, `✅ Read <code>${esc(g.path)}</code> on branch <code>${esc(g.branch)}</code>`));
        } else if (f.r.status === 404) {
          lines.push(t(`ℹ️ <code>${esc(g.branch)}</code> 브랜치에 <code>${esc(g.path)}</code> 파일이 아직 없습니다 (첫 커밋 때 새로 만들어집니다). 브랜치 이름이 맞는지 확인하세요.`,
            `ℹ️ <code>${esc(g.path)}</code> does not exist on branch <code>${esc(g.branch)}</code> yet (it is created on the first commit). Check that the branch name is right.`));
        } else {
          ok = false;
          lines.push(`❌ ${t("파일 읽기 실패", "Could not read the file")} — ${esc(f.body.message || "HTTP " + f.r.status)}`);
        }
      }
      toast(ok ? t("✓ 로그인 테스트 통과", "✓ Login test passed") : t("로그인은 되었지만 권한에 문제가 있습니다.", "Logged in, but there is a permission problem."), 4000);
    } catch (err) {
      ok = false;
      lines.push(`❌ ${t("네트워크 오류", "Network error")} — ${esc(err.message)}`);
    } finally {
      show();
      btn.disabled = false; btn.textContent = label;
    }
  }

  /* ---------------- boot ---------------- */
  function renderAll() {
    renderSchedule();
    $("#em-rcpt-body").dataset.n = "";
    changed();
  }
  function activate() {
    if (started || !$("#view-email")) return;
    started = true;
    initGhForm();
    initSchedule();
    initRecipients();
    initJson();
    $("#em-save").onclick = commit;
    $("#gh-commit").onclick = commit;
    $("#gh-test").onclick = testLogin;
    $("#em-reload").onclick = () => {
      if (isDirty() && !confirm(t("커밋되지 않은 변경사항을 버리고 저장소에서 다시 불러올까요?", "Discard uncommitted changes and reload from the repository?"))) return;
      load(true);
      loadDelivery();
    };
    cfg = normalize({});
    load();
    loadDelivery();
  }

  window.KIISE_EMAIL_ADMIN = { activate };
})();
