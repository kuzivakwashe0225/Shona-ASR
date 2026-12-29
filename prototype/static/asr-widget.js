/*
 * Shona ASR widget v3 -- one <script> tag, no backend changes in the host app.
 *   <textarea id="update-textarea"></textarea>
 *   <script src="https://ASR-HOST/static/asr-widget.js"
 *           data-api-base="https://ASR-HOST" data-api-key="KEY" data-app-id="rollup"   (no key needed if the server runs with --public)
 *           data-target="#update-textarea" data-policy-url="https://.../shona-asr-policy"></script>
 * Record -> transcribe -> editable text (uncertain words highlighted) -> Insert.
 * Nothing is stored unless the user picks a consent level (default: store nothing). Every correction
 * says whether the user fixed a system mistake or changed what they meant, and can be deleted.
 */
(function () {
  "use strict";
  var s = document.currentScript;
  var cfg = {
    base: (s.dataset.apiBase || "").replace(/\/$/, ""), key: s.dataset.apiKey || "",
    appId: s.dataset.appId || "app", sel: s.dataset.target, policy: s.dataset.policyUrl || "",
    storage: s.dataset.storage !== "false", translate: s.dataset.translate !== "false", maxSec: parseInt(s.dataset.maxSeconds || "120", 10), lowConf: parseFloat(s.dataset.lowConf || "0.6"),
  };
  var target = cfg.sel && document.querySelector(cfg.sel);
  if (!cfg.base || !target) { console.error("[shona-asr] data-api-base and a valid data-target are required"); return; }

  var CK = "shona_asr_consent_v3_" + cfg.appId, SK = "shona_asr_session";
  function load(k) { try { return JSON.parse(localStorage.getItem(k) || "null"); } catch (e) { return null; } }
  function save(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} }
  var session = load(SK) || (function () { var id = (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random()); save(SK, id); return id; })();
  function esc(t) { return String(t).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  function hdr(extra) { var h = extra || {}; if (cfg.key) h["X-API-Key"] = cfg.key; return h; }

  var css = document.createElement("style");
  css.textContent = [
    ".sasr{margin:10px 0;padding:18px;border:1px solid var(--sasr-line,#e2e6ee);border-radius:16px;background:var(--sasr-bg,#fff);color:#1d2433;font:15px/1.5 system-ui,sans-serif;box-shadow:0 8px 28px rgba(20,30,60,.08);box-sizing:border-box}",
    ".sasr *{box-sizing:border-box}",
    ".sasr button{font:inherit;cursor:pointer;border-radius:10px;border:1px solid #c5ccda;background:#fff;color:#1d2433;padding:8px 16px;transition:transform .15s,box-shadow .15s}",
    ".sasr button:hover{transform:translateY(-1px);box-shadow:0 4px 12px rgba(20,30,60,.14)}",
    ".sasr button.sasr-main{background:var(--sasr-accent,#2563eb);border-color:var(--sasr-accent,#2563eb);color:#fff;font-weight:600}",
    ".sasr-top{display:flex;flex-direction:column;align-items:center;text-align:center;gap:8px}",
    ".sasr button.rec{font-size:17px;padding:14px 30px;border-radius:999px;position:relative}",
    ".sasr-on button.rec::after{content:'';position:absolute;inset:-4px;border-radius:999px;border:3px solid var(--sasr-accent,#2563eb);animation:sasr-ring 1.2s ease-out infinite}",
    "@keyframes sasr-ring{from{opacity:.9;transform:scale(1)}to{opacity:0;transform:scale(1.18)}}",
    ".sasr-bars{display:none;gap:4px;height:26px;align-items:center}",
    ".sasr-bars i{width:5px;height:6px;border-radius:3px;background:var(--sasr-accent,#2563eb);animation:sasr-eq .8s ease-in-out infinite alternate}",
    ".sasr-bars i:nth-child(2n){animation-delay:.2s;background:var(--sasr-accent2,#16a34a)}.sasr-bars i:nth-child(3n){animation-delay:.4s}",
    "@keyframes sasr-eq{to{height:26px}}",
    ".sasr-on .sasr-bars{display:flex}",
    ".sasr-busy .st::before{content:'';display:inline-block;width:13px;height:13px;margin-right:6px;vertical-align:-2px;border:2px solid #c5ccda;border-top-color:var(--sasr-accent,#2563eb);border-radius:50%;animation:sasr-spin .8s linear infinite}",
    "@keyframes sasr-spin{to{transform:rotate(360deg)}}",
    ".sasr .st{color:#5b6475;font-size:13px}",
    ".sasr .res{margin-top:14px;animation:sasr-in .35s ease-out}",
    "@keyframes sasr-in{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}",
    ".sasr textarea{width:100%;padding:10px;border:1px solid #c5ccda;border-radius:10px;font:inherit;resize:vertical;background:#fff;color:#1d2433}",
    ".sasr textarea:focus{outline:3px solid rgba(37,99,235,.25);border-color:var(--sasr-accent,#2563eb)}",
    ".sasr .hl{padding:8px 10px;border:1px dashed #d5dae5;border-radius:10px;min-height:20px}",
    ".sasr small{display:block;color:#6b7385;font-size:12px;margin:3px 0 8px}",
    ".sasr .enbox{margin-top:8px;padding:10px;background:#f3f8f4;border-radius:12px;animation:sasr-in .35s ease-out}",
    "@media (prefers-reduced-motion:reduce){.sasr *,.sasr *::after,.sasr *::before{animation:none!important;transition:none!important}}"
  ].join("\n");
  document.head.appendChild(css);

  var panel = document.createElement("div");
  panel.className = "sasr";
  panel.innerHTML =
    '<div class="sasr-top"><button type="button" class="rec sasr-main">\u{1F3A4} Speak (Shona)</button>' +
      '<div class="sasr-bars" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i><i></i></div>' +
      '<span class="st" role="status"></span></div>' +
    '<div class="res" style="display:none;">' +
      '<div class="hl"></div>' +
      '<small>Highlighted words are ones the model is unsure about. Fix the text below.</small>' +
      '<textarea class="tx" rows="3" aria-label="Shona text"></textarea>' +
      '<div class="enw" style="margin-top:8px;' + (cfg.translate ? "" : "display:none;") + '"><button type="button" class="tr">English translation</button> <span class="trs" style="color:#6b7385;font-size:12px;"></span>' +
        '<div class="enbox" style="display:none;"><textarea class="en" rows="2" aria-label="English translation"></textarea>' +
          '<small>Machine translation. If it is wrong, correct it above and save your correction.</small>' +
          '<div class="fix" style="display:none;"><label style="display:block;font-size:12px;margin-bottom:6px;"><input type="checkbox" class="fixok"> You may keep this Shona text and my English correction to improve the model.</label>' +
          '<button type="button" class="fixsave">Save corrected translation</button></div>' +
          '<div class="fixmsg" style="font-size:12px;margin-top:4px;" role="status"></div></div></div>' +
      '<div class="why" style="display:none;margin-top:8px;font-size:13px;"></div>' +
      '<div class="cons" style="margin-top:10px;font-size:13px;color:#3a4254;"></div>' +
      '<div style="margin-top:10px;display:flex;gap:8px;"><button type="button" class="ins sasr-main">Insert</button><button type="button" class="dis">Discard</button></div>' +
    '</div><div class="after" style="display:none;margin-top:8px;font-size:13px;"></div>';
  target.insertAdjacentElement("afterend", panel);
  var $ = function (c) { return panel.querySelector(c); };
  var rec = $(".rec"), st = $(".st"), res = $(".res"), tx = $(".tx"), hl = $(".hl"), why = $(".why"),
      cons = $(".cons"), ins = $(".ins"), dis = $(".dis"), after = $(".after"),
      trb = $(".tr"), trs = $(".trs"), en = $(".en"), enbox = $(".enbox"), fix = $(".fix"), fixok = $(".fixok"),
      fixsave = $(".fixsave"), fixmsg = $(".fixmsg");
  var mtText = "", mtSource = "", mtSeq = 0, canStore = cfg.storage;
  if (cfg.storage) fetch(cfg.base + "/health").then(function (r) { return r.json(); })
    .then(function (d) { if (d.storage_enabled === false) { canStore = false; } }).catch(function () {});

  function post(path, obj) {
    return fetch(cfg.base + path, { method: "POST", headers: hdr({ "Content-Type": "application/json" }), body: JSON.stringify(obj) })
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); });
  }
  function resetTranslation() {
    mtSeq++; mtText = ""; enbox.style.display = "none"; fix.style.display = "none"; fixok.checked = false;
    fixmsg.textContent = ""; trs.textContent = "";
  }

  en.addEventListener("input", function () {
    var changed = en.value.trim() && en.value.trim() !== mtText.trim();
    fix.style.display = changed && canStore ? "block" : "none";
    fixmsg.textContent = changed && !canStore ? "Saving corrections is switched off on this server." : "";
  });
  fixsave.addEventListener("click", function () {
    if (!fixok.checked) { fixmsg.textContent = "Tick the box first if we may keep it. Nothing has been saved."; return; }
    var seq = mtSeq; fixsave.disabled = true;
    post("/translation_feedback", { clip_id: lastClip, session_id: session, shona_text: mtSource,
      machine_english: mtText, corrected_english: en.value.trim(), consent: true })
      .then(function (j) {
        fixsave.disabled = false; if (seq !== mtSeq) return;
        if (j.status !== "stored") { fixmsg.textContent = "Not saved: " + j.status; return; }
        fix.style.display = "none";
        fixmsg.innerHTML = 'Thank you! Saved for review. <a href="#" class="fixdel">Delete it</a>';
        fixmsg.querySelector(".fixdel").addEventListener("click", function (e) {
          e.preventDefault();
          post("/delete_translation", { fix_id: j.fix_id }).then(function () { fixmsg.textContent = "Deleted."; })
            .catch(function () { fixmsg.innerHTML = "Could not delete it. Please try again later."; });
        });
      })
      .catch(function () { fixsave.disabled = false; fixmsg.textContent = "Could not save. Please try again."; });
  });

  function doTranslate() {
    var t = tx.value.trim(); resetTranslation();
    if (!t) return;
    var seq = mtSeq;
    trs.textContent = "Translating…";
    fetch(cfg.base + "/translate", { method: "POST", headers: hdr({ "Content-Type": "application/json" }), body: JSON.stringify({ text: t }) })
      .then(function (r) { if (r.status === 503) throw new Error("Translation is not available right now. Your Shona text is fine."); if (r.status === 429) throw new Error("Too many requests. Wait a moment."); if (!r.ok) throw new Error("Translation failed."); return r.json(); })
      .then(function (d) { if (seq !== mtSeq) return; mtText = d.english || ""; mtSource = t; en.value = mtText; enbox.style.display = "block"; trs.textContent = ""; })
      .catch(function (e) { if (seq === mtSeq) trs.textContent = String(e.message || "Translation failed."); });
  }
  trb.addEventListener("click", doTranslate);

  var mr = null, chunks = [], timer = null, lastText = "", lastWords = [], lastClip = null, lastVer = "";

  function consent() { return cfg.storage ? (load(CK) || { tier: 0, audio: false }) : { tier: 0, audio: false }; }
  function renderConsent() {
    if (!cfg.storage) { cons.innerHTML = '<span style="color:#777;">Nothing is stored: your recording is used only to transcribe it, then deleted.</span>'; return; }
    var c = consent();
    var link = cfg.policy ? ' <a href="' + cfg.policy + '" target="_blank" rel="noopener">Data policy</a>' : "";
    function opt(v, label) { return '<label style="display:block;"><input type="radio" name="tier' + cfg.appId + '" value="' + v + '"' + (c.tier === v ? " checked" : "") + "> " + label + "</label>"; }
    cons.innerHTML = "<b>What may we keep?</b>" + link +
      opt(0, "Nothing (default). Use it only to transcribe.") +
      opt(1, "Keep my corrected text to test the model.") +
      opt(2, "Keep my corrected text to improve the model.") +
      '<label style="display:block;margin-top:2px;"><input type="checkbox" class="aud"' + (c.audio ? " checked" : "") + (c.tier < 1 ? " disabled" : "") + "> Also keep my voice recording (separate choice).</label>" +
      '<span style="color:#777;">You can delete it afterwards. Changes apply to future recordings too.</span>';
    function upd() {
      var t = parseInt((cons.querySelector("input[type=radio]:checked") || { value: "0" }).value, 10);
      var a = cons.querySelector(".aud"); a.disabled = t < 1; if (t < 1) a.checked = false;
      save(CK, { tier: t, audio: a.checked });
    }
    cons.onchange = upd;
  }

  function renderHighlight(words) {
    var joined = words.map(function (w) { return w.w; }).join(" ");
    if (!words.length || joined !== lastText) { hl.style.display = "none"; return; }
    hl.style.display = "block";
    hl.innerHTML = words.map(function (w) {
      return w.conf < cfg.lowConf ? '<span style="background:#ffe08a;border-radius:3px;padding:0 2px;" title="confidence ' + w.conf + '">' + esc(w.w) + "</span>" : esc(w.w);
    }).join(" ");
  }

  function stop() { if (mr && mr.state === "recording") mr.stop(); }
  rec.addEventListener("click", function () {
    if (mr && mr.state === "recording") { stop(); return; }
    navigator.mediaDevices.getUserMedia({ audio: true }).then(function (stream) {
      chunks = []; mr = new MediaRecorder(stream);
      mr.ondataavailable = function (e) { if (e.data.size) chunks.push(e.data); };
      mr.onstop = function () { clearTimeout(timer); stream.getTracks().forEach(function (t) { t.stop(); }); send(new Blob(chunks, { type: mr.mimeType || "audio/webm" })); };
      mr.start(); panel.classList.add("sasr-on"); rec.textContent = "⏹ Stop"; st.textContent = "Recording… (max " + cfg.maxSec + " s)";
      timer = setTimeout(stop, cfg.maxSec * 1000);
    }).catch(function (e) { st.textContent = "Microphone access denied or unavailable."; console.error(e); });
  });

  function send(blob) {
    rec.textContent = "\u{1F3A4} Speak (Shona)"; panel.classList.remove("sasr-on"); panel.classList.add("sasr-busy"); st.textContent = "Transcribing…"; after.style.display = "none";
    var f = new FormData(); f.append("audio", blob, "clip.webm");
    fetch(cfg.base + "/transcribe", { method: "POST", headers: hdr(), body: f }).then(function (r) {
      if (r.status === 429) throw new Error("Too many requests. Wait a moment.");
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    }).then(function (d) {
      panel.classList.remove("sasr-busy"); lastText = d.text; lastWords = d.words || []; lastClip = d.clip_id; lastVer = d.model_version || "";
      st.textContent = "Transcribed (" + d.duration_sec + " s, model " + lastVer + "). Check it before inserting.";
      tx.value = d.text; resetTranslation(); res.style.display = "block"; why.style.display = "none"; renderHighlight(lastWords); renderConsent();
    }).catch(function (e) { panel.classList.remove("sasr-busy"); st.textContent = String(e.message || "Transcription failed. Try again."); console.error(e); });
  }

  tx.addEventListener("input", function () {
    var changed = tx.value.trim().toLowerCase() !== lastText.trim().toLowerCase();
    if (changed && why.style.display === "none") {
      why.style.display = "block";
      why.innerHTML = "<b>What kind of change is this?</b>" +
        '<label style="display:block;"><input type="radio" name="why' + cfg.appId + '" value="heard" checked> I fixed a mistake the system made.</label>' +
        '<label style="display:block;"><input type="radio" name="why' + cfg.appId + '" value="said"> I changed what I wanted to say.</label>';
    } else if (!changed) { why.style.display = "none"; }
  });

  ins.addEventListener("click", function () {
    var finalText = tx.value;
    target.value = finalText;
    target.dispatchEvent(new Event("input", { bubbles: true })); target.dispatchEvent(new Event("change", { bubbles: true }));
    var c = consent(), r = why.querySelector("input:checked"), clip = lastClip;
    fetch(cfg.base + "/feedback", {
      method: "POST", headers: hdr({ "Content-Type": "application/json" }),
      body: JSON.stringify({ clip_id: clip, model_text: lastText, final_text: finalText, session_id: session,
        consent_tier: c.tier, audio_ok: !!c.audio, correction_type: r && why.style.display !== "none" ? r.value : "" }),
    }).then(function (x) { return x.json(); }).then(function (j) {
      if (j.status === "stored") {
        after.style.display = "block";
        after.innerHTML = 'Saved under your choice. <a href="#" class="del">Delete this recording and correction</a>';
        after.querySelector(".del").addEventListener("click", function (e) {
          e.preventDefault();
          fetch(cfg.base + "/delete", { method: "POST", headers: hdr({ "Content-Type": "application/json" }), body: JSON.stringify({ clip_id: clip }) })
            .then(function () { after.textContent = "Deleted."; });
        });
      }
    }).catch(function (e) { console.error("[shona-asr] feedback not stored:", e); });
    res.style.display = "none"; st.textContent = "Inserted.";
  });
  dis.addEventListener("click", function () {
    res.style.display = "none"; st.textContent = "";
    if (lastClip) fetch(cfg.base + "/feedback", { method: "POST", headers: hdr({ "Content-Type": "application/json" }),
      body: JSON.stringify({ clip_id: lastClip, model_text: lastText, final_text: lastText, consent_tier: 0 }) }).catch(function () {});
  });
})();
