import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { Poinsettia, Holly, Garland, Tree, Gifts, Santa, Sleigh, Snow, Guide } from "./decor.jsx";
import { useSpeech } from "./useSpeech.js";

const SAYING = "Every voice is a gift this Christmas. Each Shona sentence you choose to share helps our language be heard and understood.";
const store = {
  get(k, d) { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} },
};
const session = store.get("shona_asr_session", null) || (() => { const id = crypto.randomUUID ? crypto.randomUUID() : String(Math.random()); store.set("shona_asr_session", id); return id; })();

function season() {
  const d = new Date(), m = d.getMonth(), day = d.getDate();
  if (m === 0 && day <= 7) return { greet: "Happy New Year " + d.getFullYear() + "!", festive: true };
  if (m === 11 && day > 26) return { greet: "Happy New Year " + (d.getFullYear() + 1) + " in advance!", festive: true };
  return m === 11 ? { greet: "Merry Christmas!", festive: true } : { greet: "Mhoro!", festive: false };
}

const Title = ({ text }) => (
  <span className="letters" aria-label={text}>
    {text.split(" ").map((w, i) => <React.Fragment key={i}><span className="word" aria-hidden="true">
      {[...w].map((ch, j) => <span key={j} style={{ animationDelay: `${(i * 5 + j) * .06}s` }}>{ch}</span>)}</span>{" "}</React.Fragment>)}
  </span>
);
const Btn = ({ tone = "red", children, ...p }) => <button type="button" className={"btn " + tone} {...p}><span>{children}</span></button>;

function Popup({ greet, onClose }) {
  useEffect(() => { const k = e => e.key === "Escape" && onClose(); addEventListener("keydown", k); return () => removeEventListener("keydown", k); }, []);
  return (
    <div className="veil" onClick={onClose}>
      <div className="popup" role="dialog" aria-modal="true" aria-label={greet} onClick={e => e.stopPropagation()}>
        <Poinsettia className="corner tl" /><Poinsettia className="corner br" />
        <button type="button" className="x" aria-label="Close" onClick={onClose}>×</button>
        <Santa />
        <h2>{greet}</h2>
        <p>{SAYING}</p>
        <Btn onClick={onClose} autoFocus>🎁 Open your present</Btn>
      </div>
    </div>
  );
}

function Studio() {
  const s = useSpeech();
  const [consent, setConsent] = useState(() => store.get("shona_asr_consent_v3_public", { tier: 0, audio: false }));
  const [storage, setStorage] = useState(true);
  const [why, setWhy] = useState("heard");
  const [out, setOut] = useState("");
  const [saved, setSaved] = useState(null);          // clip id the user can delete
  const [fixOk, setFixOk] = useState(false);
  const [fix, setFix] = useState({ msg: "", id: null });
  useEffect(() => { fetch("/health").then(r => r.json()).then(d => setStorage(d.storage_enabled !== false)).catch(() => {}); }, []);
  useEffect(() => { if (s.phase === "starting") { setFixOk(false); setFix({ msg: "", id: null }); setSaved(null); setWhy("heard"); } }, [s.phase]);
  const rec = s.phase === "recording", ready = s.phase === "ready";
  const changed = ready && s.result && s.shona.trim().toLowerCase() !== s.result.text.trim().toLowerCase();
  const enChanged = s.english.trim() && s.english.trim() !== s.mt().text.trim() && !rec;
  const keep = c => { setConsent(c); store.set("shona_asr_consent_v3_public", c); };

  function insert() {
    const clip = s.result && s.result.clip_id;
    setOut(o => (o ? o + " " : "") + s.shona.trim());
    if (clip) s.post("/feedback", { clip_id: clip, model_text: s.result.text, final_text: s.shona, session_id: session,
      consent_tier: storage ? consent.tier : 0, audio_ok: storage && consent.audio, correction_type: changed ? why : "" })
      .then(j => { if (j.status === "stored") setSaved(clip); }).catch(() => {});
    s.clear();
  }
  function discard() {
    const res = s.result;
    if (res) s.post("/feedback", { clip_id: res.clip_id, model_text: res.text, final_text: res.text, consent_tier: 0 }).catch(() => {});
    s.clear();
  }
  function saveFix() {
    if (!fixOk) return setFix({ msg: "Tick the box first if we may keep it. Nothing has been saved.", id: null });
    const mt = s.mt();
    s.post("/translation_feedback", { clip_id: s.result && s.result.clip_id, session_id: session, shona_text: mt.source,
      machine_english: mt.text, corrected_english: s.english.trim(), consent: true })
      .then(j => setFix(j.status === "stored" ? { msg: "Thank you! Saved for review.", id: j.fix_id } : { msg: "Not saved: " + j.status, id: null }))
      .catch(() => setFix({ msg: "Could not save. Please try again.", id: null }));
  }

  return (
    <section className="studio">
      <Holly className="h1" /><Holly className="h2" />
      <div className="mic">
        <div className="mic-row">
        <div className={"guide" + (rec ? " away" : "")}>
          <p className="say"><b lang="sn">Nepfura tepfura neapa <span className="arrow" aria-hidden="true">⇒</span></b><small>Press the button and start speaking</small></p>
          <Guide />
        </div>
        <button type="button" className={"orb" + (rec ? " on" : "")} style={{ "--lvl": s.level }} onClick={rec ? s.stop : s.start}
          disabled={s.phase === "starting" || s.phase === "finishing"}>
          <span className="icon">{rec ? "⏹" : "🎤"}</span><b>{rec ? "Stop" : "Speak (Shona)"}</b>
        </button>
        <span className="balance" aria-hidden="true" />
        </div>
        <div className={"bars" + (rec ? " on" : "")} aria-hidden="true">{[.4, .7, 1, .8, 1.2, .8, 1, .7, .4].map((k, i) => <i key={i} style={{ height: 6 + s.level * k * 30 }} />)}</div>
        <p className="note" role="status">{s.note || "Press the button and start talking."}</p>
      </div>

      <div className="panes">
        <div className="pane sn">
          <h3>🌺 Shona {rec && <em className="live">LIVE</em>}</h3>
          <div className="chips">{s.words.length && (rec || (s.result && s.shona === s.result.text))
            ? s.words.map((w, i) => <span key={i + w.w} className={w.conf < .6 ? "unsure" : ""}>{w.w}</span>)
            : <small>{s.shona ? "You edited the text." : "Your words will pop up here."}</small>}</div>
          <textarea rows="4" aria-label="Shona text" value={s.shona} readOnly={rec || s.phase === "finishing"} onChange={e => s.setShona(e.target.value)} />
          <small>Gold words are ones the model is unsure about.</small>
        </div>
        <div className="pane en">
          <h3>⭐ English {s.translating && <em className="dots"><i /><i /><i /></em>}</h3>
          <textarea rows="4" aria-label="English translation" value={s.english} readOnly={rec} placeholder="The translation appears by itself."
            onChange={e => { s.setEnglish(e.target.value); setFix({ msg: "", id: null }); }} />
          <Btn tone="green" onClick={s.translateNow} disabled={!s.shona.trim()}>🎄 English translation</Btn>
          {s.trNote && <small>{s.trNote}</small>}
          <small>Machine translation. If it is wrong, correct it here and save your correction.</small>
          {enChanged && !fix.id && (storage ? <div className="fix">
            <label><input type="checkbox" checked={fixOk} onChange={e => setFixOk(e.target.checked)} /> You may keep this Shona text and my English correction to improve the model.</label>
            <Btn tone="gold" onClick={saveFix}>💾 Save corrected translation</Btn>
          </div> : <small>Saving corrections is switched off on this server.</small>)}
          {fix.msg && <p className="ok" role="status">{fix.msg} {fix.id && <a href="#" onClick={e => { e.preventDefault();
            s.post("/delete_translation", { fix_id: fix.id }).then(() => setFix({ msg: "Deleted.", id: null })).catch(() => setFix({ ...fix, msg: "Could not delete yet." })); }}>Delete it</a>}</p>}
        </div>
      </div>

      {changed && <div className="why"><b>What kind of change is this?</b>
        {[["heard", "I fixed a mistake the system made."], ["said", "I changed what I wanted to say."]].map(([v, l]) =>
          <label key={v}><input type="radio" name="why" checked={why === v} onChange={() => setWhy(v)} /> {l}</label>)}</div>}

      {storage ? <fieldset className="consent"><legend>🎁 What may we keep?</legend>
        {["Nothing (default). Use it only to transcribe.", "Keep my corrected text to test the model.", "Keep my corrected text to improve the model."].map((l, v) =>
          <label key={v}><input type="radio" name="tier" checked={consent.tier === v} onChange={() => keep({ tier: v, audio: v ? consent.audio : false })} /> {l}</label>)}
        <label><input type="checkbox" disabled={consent.tier < 1} checked={consent.audio} onChange={e => keep({ ...consent, audio: e.target.checked })} /> Also keep my voice recording (separate choice).</label>
      </fieldset> : <p>Nothing is stored: your recording is used only to transcribe it.</p>}

      <div className="row">
        <Btn onClick={insert} disabled={!ready || !s.shona.trim()}>✨ Insert</Btn>
        <Btn tone="plain" onClick={discard} disabled={!ready}>Discard</Btn>
      </div>
      <textarea className="out" rows="3" aria-label="Finished text" placeholder="Your finished text collects here." value={out} onChange={e => setOut(e.target.value)} />
      {saved && <p className="ok">Saved under your choice. <a href="#" onClick={e => { e.preventDefault(); s.post("/delete", { clip_id: saved }).then(() => setSaved(null)).catch(() => {}); }}>Delete that recording and correction</a></p>}
    </section>
  );
}

function App() {
  const [{ greet, festive }] = useState(season);
  const [popup, setPopup] = useState(() => festive && !store.get("shona_popup_2026", false));
  const [still, setStill] = useState(() => matchMedia("(prefers-reduced-motion: reduce)").matches);
  const close = () => { setPopup(false); store.set("shona_popup_2026", true); };
  return (
    <div className={(festive ? "" : "plain ") + (still ? "still" : "")}>
      {popup && <Popup greet={greet} onClose={close} />}
      {festive && <Snow on={!still} />}
      <header className="hero">
        <Garland /><Sleigh />
        <Poinsettia className="corner tl" /><Poinsettia className="corner tr" />
        <div className="greet">🎄 {greet} 🎄</div>
        <h1><Title text="Speak Shona" /><br /><Title text="We write it down" /></h1>
        <p className="motto" lang="sn">Nepfu tepfu tikutaura Shona chodudzirwa muChirungu</p>
        <p className="saying">“{SAYING}”</p>
      </header>
      <main>
        <aside className="left"><Tree /><Gifts /></aside>
        <Studio />
        <aside className="right"><span className="bubble">Ho ho ho! Taura hako.</span><Santa /></aside>
      </main>
      <footer>
        <div className="border" aria-hidden="true">{Array.from({ length: 9 }, (_, i) => <Poinsettia key={i} style={{ animationDelay: `${i * .2}s` }} />)}</div>
        <strong>Kisimusi yakanaka! May every word be heard in the new year.</strong>
        <small>A research prototype: check the text before relying on it.</small>
        <button type="button" onClick={() => setStill(!still)}>{still ? "Play animations" : "Pause animations"}</button>
      </footer>
    </div>
  );
}
createRoot(document.getElementById("root")).render(<App />);
