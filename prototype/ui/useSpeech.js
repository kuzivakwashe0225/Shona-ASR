import { useEffect, useRef, useState } from "react";

const base = location.origin, MAX_SEC = 120;
const json = (path, obj) => fetch(base + path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(obj) })
  .then(r => { if (!r.ok) { const e = new Error("HTTP " + r.status); e.status = r.status; throw e; } return r.json(); });
function upload(blob, partial) {
  const f = new FormData();
  f.append("audio", blob, "clip.webm");
  if (partial) f.append("partial", "true");
  return fetch(base + "/transcribe", { method: "POST", body: f }).then(r => {
    if (r.status === 429) throw new Error("Too many requests. Wait a moment.");
    if (!r.ok) throw new Error("Transcription failed. Try again.");
    return r.json();
  });
}

// Recording, live transcription and live translation. Every reply is checked against the take it
// belongs to, so a slow answer can never overwrite a newer recording or the user's own edits.
export function useSpeech() {
  const [phase, setPhase] = useState("idle");           // idle | starting | recording | finishing | ready
  const [shona, setShonaState] = useState("");
  const [words, setWords] = useState([]);
  const [english, setEnglishState] = useState("");
  const [translating, setTranslating] = useState(false);
  const [note, setNote] = useState("");
  const [trNote, setTrNote] = useState("");
  const [result, setResult] = useState(null);           // final server reply: clip_id, text, model_version
  const [level, setLevel] = useState(0);
  const r = useRef({ take: 0, chunks: [], inflight: false, lastSent: 0, text: "" }).current;
  const tr = useRef({ busy: false, want: null, done: "", mt: "", source: "", dirty: false, last: 0, timer: null, gen: 0 }).current;

  function resetTranslation() {
    clearTimeout(tr.timer);
    Object.assign(tr, { busy: false, want: null, done: "", mt: "", source: "", dirty: false, timer: null, gen: tr.gen + 1 });
    setEnglishState(""); setTranslating(false); setTrNote("");
  }
  function pump() {
    if (tr.busy || tr.timer || tr.want === null) return;
    const wait = Math.max(0, 2200 - (Date.now() - tr.last));
    tr.timer = setTimeout(() => {
      tr.timer = null;
      const text = tr.want, gen = tr.gen;
      tr.want = null;
      if (!text || text === tr.done || tr.dirty) return;
      tr.busy = true; tr.last = Date.now(); setTranslating(true);
      json("/translate", { text })
        .then(d => {
          if (gen !== tr.gen || tr.dirty) return;
          tr.done = text; tr.source = text; tr.mt = d.english || ""; setEnglishState(tr.mt); setTrNote("");
        })
        .catch(e => { if (gen === tr.gen) setTrNote(e.status === 503 ? "Translation is not available right now. Your Shona text is fine." : "Translation is catching up. Press the button to try again."); })
        .finally(() => { if (gen === tr.gen) { tr.busy = false; setTranslating(false); pump(); } });
    }, wait);
  }
  function translate(text, force) {
    text = text.trim();
    if (force) { tr.dirty = false; tr.done = ""; tr.last = 0; clearTimeout(tr.timer); tr.timer = null; }
    if (!text) return;
    tr.want = text; pump();
  }

  const debounce = useRef(null);
  function setShona(v) {
    setShonaState(v);
    clearTimeout(debounce.current);
    debounce.current = setTimeout(() => translate(v), 900);
  }
  function setEnglish(v) { tr.dirty = v.trim() !== tr.mt.trim(); setEnglishState(v); }

  function cleanup() {
    clearInterval(r.tick); clearTimeout(r.limit); cancelAnimationFrame(r.raf);
    r.stream && r.stream.getTracks().forEach(t => t.stop());
    r.audio && r.audio.close().catch(() => {});
    r.stream = r.audio = null; setLevel(0);
  }
  useEffect(() => cleanup, []);

  function meter(stream, take) {
    try {
      r.audio = new AudioContext();
      const an = r.audio.createAnalyser(); an.fftSize = 256;
      r.audio.createMediaStreamSource(stream).connect(an);
      const data = new Uint8Array(an.fftSize);
      const loop = () => {
        if (take !== r.take) return;
        an.getByteTimeDomainData(data);
        let s = 0; for (const v of data) s += (v - 128) ** 2;
        setLevel(Math.min(1, Math.sqrt(s / data.length) / 40));
        r.raf = requestAnimationFrame(loop);
      };
      loop();
    } catch (e) { /* the meter is decoration only */ }
  }

  function preview(take) {
    const secs = (Date.now() - r.t0) / 1000, every = secs < 25 ? 2200 : secs < 60 ? 4000 : 6500;
    if (r.inflight || !r.chunks.length || Date.now() - r.lastSent < every) return;
    r.inflight = true; r.lastSent = Date.now();
    upload(new Blob(r.chunks, { type: r.mime }), true)
      .then(d => {
        if (take !== r.take || !r.live || !d.partial) return;
        r.text = d.text; setShonaState(d.text); setWords(d.words || []); translate(d.text);
      })
      .catch(() => {})             // a missed preview does not matter; the final pass follows
      .finally(() => { if (take === r.take) r.inflight = false; });
  }

  function start() {
    if (phase === "starting" || phase === "recording" || phase === "finishing") return;
    setPhase("starting"); setNote("Asking for the microphone…");
    navigator.mediaDevices.getUserMedia({ audio: true }).then(stream => {
      const take = ++r.take, mr = new MediaRecorder(stream);
      Object.assign(r, { mr, stream, chunks: [], inflight: false, lastSent: Date.now(), t0: Date.now(), text: "", live: true, mime: mr.mimeType || "audio/webm" });
      clearTimeout(debounce.current);
      resetTranslation(); setShonaState(""); setWords([]); setResult(null);
      mr.ondataavailable = e => { if (e.data.size) r.chunks.push(e.data); };
      mr.onstop = () => {
        r.live = false; cleanup(); setPhase("finishing"); setNote("Polishing your words…");
        upload(new Blob(r.chunks, { type: r.mime }), false).then(d => {
          if (take !== r.take) return;
          setShonaState(d.text); setWords(d.words || []); setResult(d); setPhase("ready");
          setNote(d.text ? "Done. Check the words before inserting." : "I did not hear any words. Try again.");
          translate(d.text);
        }).catch(e => { if (take === r.take) { setPhase("idle"); setNote(e.message); } });
      };
      mr.start(500);
      setPhase("recording"); setNote("Listening… your words appear as you speak.");
      meter(stream, take);
      r.tick = setInterval(() => preview(take), 400);
      r.limit = setTimeout(stop, MAX_SEC * 1000);
    }).catch(() => { setPhase("idle"); setNote("Microphone access was denied or is unavailable."); });
  }
  function stop() { if (r.mr && r.mr.state === "recording") r.mr.stop(); }
  function clear() { r.take++; resetTranslation(); clearTimeout(debounce.current); setShonaState(""); setWords([]); setResult(null); setPhase("idle"); setNote(""); }

  return { phase, shona, setShona, words, english, setEnglish, translating, note, trNote, result, level, start, stop, clear,
    translateNow: () => translate(shona, true), mt: () => ({ text: tr.mt, source: tr.source }), post: json };
}
