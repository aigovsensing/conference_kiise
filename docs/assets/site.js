/* 간단한 접속 코드 게이트 (initAuth / unlock)
 *
 * - 설정: config/access.json 에 접속 코드의 SHA-256 해시(digest)만 저장한다(평문 저장 금지).
 * - 동작: 입력한 코드를 브라우저에서 SHA-256 으로 해시해 access.json 의 digest 와 비교하고,
 *         일치하면 sessionStorage 에 접근 허용 상태를 기록한다(탭/브라우저를 닫으면 다시 입력).
 *
 * ⚠️ 정적 사이트의 간단한 접근 제한이며 민감정보 보호 목적이 아니다.
 *    해시가 클라이언트에 노출되므로 진짜 보안 경계로 사용하지 말 것.
 *
 * 모든 페이지의 <head> 에서 동기 로드되어, 인증 전에는 페이지 내용을 가린다.
 */
(function () {
  "use strict";

  var STORAGE_KEY = "kiise-access";
  var CONFIG_URL = new URL("../config/access.json", document.currentScript ? document.currentScript.src : location.href).href;
  var root = document.documentElement;

  function isUnlocked() {
    try { return sessionStorage.getItem(STORAGE_KEY) === "1"; } catch (e) { return false; }
  }
  function remember() {
    try { sessionStorage.setItem(STORAGE_KEY, "1"); } catch (e) { /* 저장 불가 시 현재 페이지에서만 유지 */ }
  }

  /* ---------------------------------------------------------- SHA-256 */
  // 보안 컨텍스트(https/localhost)에서는 WebCrypto, 아니면(file:// 등) 순수 JS 구현으로 대체.
  function sha256Fallback(str) {
    var bytes = new TextEncoder().encode(str);
    var K = [
      0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
      0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
      0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
      0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
      0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
      0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
      0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
      0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2];
    var H = [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19];
    var len = bytes.length, padded = new Uint8Array(((len + 9 + 63) >> 6) << 6);
    padded.set(bytes); padded[len] = 0x80;
    var view = new DataView(padded.buffer);
    view.setUint32(padded.length - 8, Math.floor((len * 8) / 4294967296));
    view.setUint32(padded.length - 4, (len * 8) >>> 0);
    var w = new Uint32Array(64);
    function rotr(x, n) { return (x >>> n) | (x << (32 - n)); }
    for (var off = 0; off < padded.length; off += 64) {
      var i;
      for (i = 0; i < 16; i++) w[i] = view.getUint32(off + i * 4);
      for (i = 16; i < 64; i++) {
        var s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >>> 3);
        var s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >>> 10);
        w[i] = (w[i - 16] + s0 + w[i - 7] + s1) >>> 0;
      }
      var a = H[0], b = H[1], c = H[2], d = H[3], e = H[4], f = H[5], g = H[6], h = H[7];
      for (i = 0; i < 64; i++) {
        var S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
        var t1 = (h + S1 + ((e & f) ^ (~e & g)) + K[i] + w[i]) >>> 0;
        var S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
        var t2 = (S0 + ((a & b) ^ (a & c) ^ (b & c))) >>> 0;
        h = g; g = f; f = e; e = (d + t1) >>> 0; d = c; c = b; b = a; a = (t1 + t2) >>> 0;
      }
      H[0] = (H[0] + a) >>> 0; H[1] = (H[1] + b) >>> 0; H[2] = (H[2] + c) >>> 0; H[3] = (H[3] + d) >>> 0;
      H[4] = (H[4] + e) >>> 0; H[5] = (H[5] + f) >>> 0; H[6] = (H[6] + g) >>> 0; H[7] = (H[7] + h) >>> 0;
    }
    return H.map(function (x) { return ("00000000" + x.toString(16)).slice(-8); }).join("");
  }

  function sha256Hex(str) {
    if (window.crypto && crypto.subtle && window.isSecureContext !== false) {
      return crypto.subtle.digest("SHA-256", new TextEncoder().encode(str)).then(function (buf) {
        return Array.prototype.map.call(new Uint8Array(buf), function (b) {
          return ("0" + b.toString(16)).slice(-2);
        }).join("");
      });
    }
    return Promise.resolve(sha256Fallback(str));
  }

  /* ---------------------------------------------------------- config */
  function loadDigests() {
    return fetch(CONFIG_URL, { cache: "no-store" }).then(function (res) {
      if (!res.ok) throw new Error("HTTP " + res.status);
      return res.json();
    }).then(function (cfg) {
      return (cfg.codes || []).map(function (c) {
        return String(typeof c === "string" ? c : c.digest || "").trim().toLowerCase();
      }).filter(Boolean);
    });
  }

  /* ---------------------------------------------------------- UI */
  var STYLE = [
    "html.kiise-locked body > *:not(#kiise-gate){display:none!important}",
    "#kiise-gate{position:fixed;inset:0;z-index:2147483647;display:flex;align-items:center;justify-content:center;",
    "padding:16px;background:var(--bg,#f9f9f7);color:var(--text,#0b0b0b);",
    "font-family:system-ui,-apple-system,'Segoe UI','Apple SD Gothic Neo','Malgun Gothic',sans-serif}",
    "#kiise-gate .box{width:100%;max-width:360px;padding:24px 20px;border-radius:14px;text-align:center;",
    "background:var(--surface,#fcfcfb);border:1px solid var(--border,rgba(11,11,11,.12))}",
    "#kiise-gate h1{margin:0 0 6px;font-size:18px}",
    "#kiise-gate p{margin:0 0 16px;font-size:13px;color:var(--muted,#6b6a66)}",
    "#kiise-gate input{box-sizing:border-box;width:100%;padding:10px 12px;font-size:16px;border-radius:8px;",
    "border:1px solid var(--border,rgba(11,11,11,.25));background:transparent;color:inherit}",
    "#kiise-gate button{margin-top:12px;width:100%;padding:10px 12px;font-size:15px;font-weight:600;",
    "border:0;border-radius:8px;background:#2a78d6;color:#fff;cursor:pointer}",
    "#kiise-gate button:disabled{opacity:.6;cursor:default}",
    "#kiise-gate .err{min-height:18px;margin-top:10px;font-size:13px;color:#d93025}"
  ].join("");

  function lockPage() {
    root.classList.add("kiise-locked");
    var st = document.createElement("style");
    st.id = "kiise-gate-style";
    st.textContent = STYLE;
    document.head.appendChild(st);
  }

  function unlock() {
    remember();
    root.classList.remove("kiise-locked");
    var gate = document.getElementById("kiise-gate");
    if (gate) gate.remove();
    var st = document.getElementById("kiise-gate-style");
    if (st) st.remove();
  }

  function buildGate() {
    var gate = document.createElement("div");
    gate.id = "kiise-gate";
    gate.setAttribute("role", "dialog");
    gate.setAttribute("aria-modal", "true");
    gate.setAttribute("aria-labelledby", "kiise-gate-title");
    gate.innerHTML =
      '<form class="box" autocomplete="off">' +
      '<h1 id="kiise-gate-title">🔒 접속 코드 입력</h1>' +
      "<p>초대받은 분만 이용할 수 있는 정보 공간입니다.<br>전달받은 접속 코드를 입력하세요.</p>" +
      '<input type="password" name="code" placeholder="접속 코드" aria-label="접속 코드" autocomplete="off" autocapitalize="off" spellcheck="false" required>' +
      '<button type="submit">확인</button>' +
      '<div class="err" role="alert" aria-live="polite"></div>' +
      "</form>";
    document.body.appendChild(gate);
    return gate;
  }

  function initAuth() {
    // 접속 코드 기능 비활성화(더 이상 필요 없음). 다시 쓰려면 아래 줄을 삭제.
    return;
    // <script src="assets/site.js" data-public> 가 지정된 페이지는 접속 코드 없이 공개
    if (document.currentScript && document.currentScript.hasAttribute("data-public")) return;
    if (isUnlocked()) return;
    lockPage();

    var digestsPromise = loadDigests();
    function show() {
      var gate = buildGate();
      var form = gate.querySelector("form");
      var input = gate.querySelector("input");
      var btn = gate.querySelector("button");
      var err = gate.querySelector(".err");
      input.focus();
      form.addEventListener("submit", function (ev) {
        ev.preventDefault();
        var code = input.value.trim();
        if (!code) return;
        btn.disabled = true;
        err.textContent = "";
        Promise.all([sha256Hex(code), digestsPromise]).then(function (r) {
          if (r[1].indexOf(r[0]) !== -1) { unlock(); return; }
          err.textContent = "접속 코드가 올바르지 않습니다.";
          input.value = "";
          input.focus();
        }).catch(function () {
          err.textContent = "접속 설정(config/access.json)을 불러오지 못했습니다. 잠시 후 다시 시도하세요.";
        }).then(function () { btn.disabled = false; });
      });
    }
    if (document.body) show(); else document.addEventListener("DOMContentLoaded", show);
  }

  window.KiiseAuth = { initAuth: initAuth, unlock: unlock, isUnlocked: isUnlocked };
  initAuth();
})();
