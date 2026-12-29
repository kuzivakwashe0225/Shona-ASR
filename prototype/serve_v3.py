"""Shona ASR plugin service (v3): the same /transcribe and /feedback API as v2, plus
  * a model registry: the server watches registry.json and hot-swaps to the newest approved model
    (written by publish_model.py after each training run), with one-command rollback;
  * per-word confidence, so the widget can highlight uncertain words;
  * tiered consent, a feedback database with review status, and a delete endpoint;
  * rate limiting, upload limits and automatic splitting of long recordings.

Run (on the DGX Spark, inside the ~/asr venv):
  python serve_v3.py --registry ~/asr/registry/registry.json --port 8000 \
      --allowed-origins https://cai.hit.ac.zw --api-keys rollup:SECRET --admin-key ADMINSECRET
Needs: pip install fastapi "uvicorn[standard]" python-multipart ; ffmpeg on PATH.
"""
import argparse
import hashlib
import json
import subprocess
import tempfile
import threading
import time
import uuid
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf
import torch
import uvicorn
from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from transformers import AutoModelForCTC, Wav2Vec2BertProcessor

from translate_proxy import TranslateUnavailable, forward as forward_translate
from asr_plugin_lib import (FlywheelDB, RateLimiter, Registry, edit_wer, split_audio,
                            word_confidences)
from common import SR, clean

p = argparse.ArgumentParser()
p.add_argument("--registry", default="~/asr/registry/registry.json")
p.add_argument("--model", default=None, help="fallback model folder/hub id if the registry has no champion yet")
p.add_argument("--host", default="0.0.0.0")
p.add_argument("--port", type=int, default=8000)
p.add_argument("--allowed-origins", default="*", help="comma-separated; lock this down before real use")
p.add_argument("--api-keys", default="", help="app_id:key,app_id:key")
p.add_argument("--public", action="store_true", help="let anyone with the link use the service without a key (rate limits still apply; admin routes still need the admin key)")
p.add_argument("--admin-key", default="", help="needed for /admin/reload and /admin/rollback")
p.add_argument("--poll-sec", type=int, default=30, help="how often to check the registry for a new champion")
p.add_argument("--feedback-dir", default="~/asr/flywheel_data")
p.add_argument("--max-upload-mb", type=int, default=15)
p.add_argument("--max-audio-sec", type=int, default=180)
p.add_argument("--rate-per-min", type=int, default=30)
p.add_argument("--no-storage", action="store_true", help="pilot mode: ignore consent and store nothing (recordings are deleted after transcription)")
p.add_argument("--trusted-proxy", default="127.0.0.1", help="IP of the reverse proxy whose X-Forwarded-For header is trusted (so rate limits are per user, not per proxy)")
p.add_argument("--translate-url", default="http://127.0.0.1:8010", help="local Shona-to-English translation service (cascade_service.py); if it is down, /translate answers 503 and transcription is unaffected")
p.add_argument("--translate-key", default="", help="key for the translation service, if it has one (CASCADE_KEY)")
args = p.parse_args()

API_KEYS = dict(x.split(":", 1) for x in args.api_keys.split(",") if x)
FB = Path(args.feedback_dir).expanduser()
(FB / "audio").mkdir(parents=True, exist_ok=True)
PENDING = FB / "_pending"
PENDING.mkdir(exist_ok=True)
PENDING_TTL = 3600
registry = Registry(args.registry)
db = FlywheelDB(FB / "flywheel.db")
limiter = RateLimiter()
dev = "cuda" if torch.cuda.is_available() else "cpu"


class Holder:
    """Holds the live model. A new model is fully loaded before it replaces the old one, so a bad
    or half-written checkpoint never takes the service down."""

    def __init__(self):
        self.lock = threading.Lock()      # guards the swap
        self.infer_lock = threading.Lock()  # one GPU job at a time
        self.version, self.path, self.processor, self.model = None, None, None, None
        self.id2tok, self.pad_id, self.last_error = {}, 0, None

    def load(self, version, path):
        print(f"[plugin] loading {version} from {path}", flush=True)
        proc = Wav2Vec2BertProcessor.from_pretrained(path)
        model = AutoModelForCTC.from_pretrained(path).to(dev).eval()
        vocab = proc.tokenizer.get_vocab()
        with self.lock:
            old = self.model
            self.processor, self.model, self.version, self.path = proc, model, version, path
            self.id2tok = {i: t for t, i in vocab.items()}
            self.pad_id = proc.tokenizer.pad_token_id
            self.last_error = None
        del old
        if dev == "cuda":
            torch.cuda.empty_cache()
        print(f"[plugin] now serving {version}", flush=True)

    def sync(self):
        champ = registry.read().get("champion")
        if champ and champ["version"] != self.version:
            try:
                self.load(champ["version"], champ["path"])
            except Exception as e:  # keep the old model
                self.last_error = f"{champ['version']}: {e}"
                print("[plugin] update failed, keeping", self.version, "->", e, flush=True)
        elif not champ and self.model is None and args.model:
            self.load("fallback", args.model)


holder = Holder()
holder.sync()
if holder.model is None:
    raise SystemExit("No champion in the registry and no --model given. Run publish_model.py first.")


def watcher():
    while True:
        time.sleep(args.poll_sec)
        try:
            holder.sync()
            purge_pending()
        except Exception as e:
            print("[plugin] watcher error:", e, flush=True)


app = FastAPI(title="Shona ASR plugin")
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in args.allowed_origins.split(",")],
                   allow_methods=["GET", "POST"], allow_headers=["*"])
_static = Path(__file__).parent / "static"
_static.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=str(_static)), name="static")


def check_key(key):
    if args.public and not key:
        return "public"
    if not API_KEYS:
        return "unconfigured"
    for app_id, k in API_KEYS.items():
        if key == k:
            return app_id
    raise HTTPException(401, "missing or invalid X-API-Key")


def check_admin(key):
    if not args.admin_key or key != args.admin_key:
        raise HTTPException(401, "admin key required")


def decode_audio(raw):
    with tempfile.NamedTemporaryFile(suffix=".bin") as src, tempfile.NamedTemporaryFile(suffix=".wav") as dst:
        src.write(raw)
        src.flush()
        r = subprocess.run(["ffmpeg", "-y", "-i", src.name, "-ar", str(SR), "-ac", "1", dst.name], capture_output=True)
        if r.returncode != 0:
            raise HTTPException(400, "could not decode audio")
        wav, sr = sf.read(dst.name, dtype="float32")
    return wav if sr == SR else librosa.resample(wav, orig_sr=sr, target_sr=SR)


def run_model(wav):
    with holder.lock:
        proc, model, id2tok, pad, ver = holder.processor, holder.model, holder.id2tok, holder.pad_id, holder.version
    texts, words = [], []
    for piece in split_audio(wav, SR):
        inp = proc(piece, sampling_rate=SR, return_tensors="pt")
        with holder.infer_lock, torch.no_grad(), torch.autocast(dev, dtype=torch.bfloat16, enabled=(dev == "cuda")):
            logits = model(input_features=inp["input_features"].to(dev),
                           attention_mask=inp["attention_mask"].to(dev)).logits
        probs = torch.softmax(logits.float(), -1)[0]
        top, ids = probs.max(-1)
        texts.append(clean(proc.tokenizer.batch_decode(ids[None].cpu().numpy())[0]))
        words += word_confidences(ids.cpu().numpy(), top.cpu().numpy(), id2tok, pad)
    return " ".join(t for t in texts if t), words, ver


def purge_pending():
    cutoff = time.time() - PENDING_TTL
    for f in PENDING.glob("*"):
        if f.stat().st_mtime < cutoff:
            f.unlink(missing_ok=True)


def translation_up():
    import urllib.request
    try:
        with urllib.request.urlopen(args.translate_url.rstrip("/") + "/health", timeout=1.5) as r:
            return r.status == 200
    except Exception:
        return False


@app.get("/health")
def health():
    return {"status": "ok", "device": dev, "model_version": holder.version, "last_update_error": holder.last_error,
            "storage_enabled": not args.no_storage, "translation": translation_up()}


@app.get("/models")
def models():
    d = registry.read()
    return {"serving": holder.version, "champion": d.get("champion"), "previous": d.get("previous"),
            "recent_history": d.get("history", [])[-5:]}


@app.get("/stats")
def stats(x_admin_key: str | None = Header(None)):
    check_admin(x_admin_key)
    return db.stats()


@app.post("/transcribe")
def transcribe(request: Request, audio: UploadFile = File(...), partial: bool = Form(False), x_api_key: str | None = Header(None)):
    app_id = check_key(x_api_key)
    ip = request.client.host if request.client else "?"
    # live previews while the person is still speaking have their own, larger allowance
    bucket, limit = (f"{app_id}:{ip}:live", args.rate_per_min * 2) if partial else (f"{app_id}:{ip}", args.rate_per_min)
    if not limiter.allow(bucket, limit):
        raise HTTPException(429, "too many requests, slow down")
    raw = audio.file.read(args.max_upload_mb * 1024 * 1024 + 1)
    if len(raw) > args.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, "recording too large")
    wav = decode_audio(raw)
    dur = len(wav) / SR
    if dur > args.max_audio_sec:
        raise HTTPException(413, f"recording longer than {args.max_audio_sec} s")
    text, words, ver = run_model(wav)
    if partial:   # a preview: nothing is written to disk
        return {"text": text, "words": words, "duration_sec": round(dur, 2), "partial": True, "model_version": ver}
    clip_id = uuid.uuid4().hex
    (PENDING / f"{clip_id}.bin").write_bytes(raw)
    (PENDING / f"{clip_id}.json").write_text(json.dumps({"model_version": ver, "words": words}))
    purge_pending()
    return {"text": text, "words": words, "duration_sec": round(dur, 2), "clip_id": clip_id, "model_version": ver}


class Translate(BaseModel):
    text: str


@app.post("/translate")
def translate_to_english(body: Translate, request: Request, x_api_key: str | None = Header(None)):
    """Shona text (usually the corrected transcript) -> English. Nothing is stored. Fails soft with 503."""
    app_id = check_key(x_api_key)
    ip = request.client.host if request.client else "?"
    if not limiter.allow(f"{app_id}:{ip}:tr", args.rate_per_min):
        raise HTTPException(429, "too many requests, slow down")
    t = body.text.strip()
    if not t:
        return {"english": "", "mt": None}
    if len(t) > 3000:
        raise HTTPException(413, "text too long (3000 characters at most)")
    try:
        out = forward_translate(args.translate_url, t, args.translate_key)
    except TranslateUnavailable:
        raise HTTPException(503, "translation is not available right now; the Shona text is still fine")
    return {"english": out["english"], "mt": out.get("mt")}


class Feedback(BaseModel):
    clip_id: str | None = None
    model_text: str
    final_text: str
    session_id: str | None = None
    consent_tier: int | None = None      # 0 nothing kept, 1 keep for evaluation, 2 keep for training
    audio_ok: bool = False               # separate, stricter consent for keeping the recording
    correction_type: str = ""            # "heard" (fixed a system mistake) | "said" (changed what they meant)
    consented_text: bool = False         # v2 widgets: true means tier 2
    consented_audio: bool = False        # v2 widgets


def limit_writes(app_id, request):
    """Anyone can reach a public service, so anything that writes to disk is rate limited and size capped."""
    ip = request.client.host if request.client else "?"
    if not limiter.allow(f"{app_id}:{ip}:w", args.rate_per_min):
        raise HTTPException(429, "too many requests, slow down")


class TranslationFix(BaseModel):
    clip_id: str | None = None
    session_id: str | None = None
    shona_text: str
    machine_english: str
    corrected_english: str
    consent: bool = False      # the user ticked "you may keep this to improve the model"


@app.post("/translation_feedback")
def translation_feedback(body: TranslationFix, request: Request, x_api_key: str | None = Header(None)):
    app_id = check_key(x_api_key)
    limit_writes(app_id, request)
    sn, mt, en = body.shona_text.strip(), body.machine_english.strip(), body.corrected_english.strip()
    if max(len(sn), len(mt), len(en)) > 3000:
        raise HTTPException(413, "text too long (3000 characters at most)")
    if args.no_storage:
        return {"status": "not stored (saving is switched off on this server)"}
    if not body.consent:
        return {"status": "not stored (no consent)"}
    if not sn or not en:
        raise HTTPException(400, "both the Shona text and the English correction are needed")
    fix_id = uuid.uuid4().hex
    db.add_translation(fix_id, clip_id=body.clip_id, app_id=app_id, session_id=body.session_id,
                       shona_text=sn, machine_english=mt, corrected_english=en)
    return {"status": "stored", "fix_id": fix_id}


class DeleteTranslation(BaseModel):
    fix_id: str


@app.post("/delete_translation")
def delete_translation(body: DeleteTranslation, request: Request, x_api_key: str | None = Header(None)):
    limit_writes(check_key(x_api_key), request)
    db.delete_translation(body.fix_id)
    return {"status": "deleted"}


@app.post("/feedback")
def feedback(body: Feedback, request: Request, x_api_key: str | None = Header(None)):
    app_id = check_key(x_api_key)
    limit_writes(app_id, request)
    if max(len(body.model_text), len(body.final_text)) > 5000:
        raise HTTPException(413, "text too long")
    tier = body.consent_tier if body.consent_tier is not None else (2 if body.consented_text else 0)
    if args.no_storage:
        tier = 0
    audio_ok = body.audio_ok or body.consented_audio
    pend_bin = PENDING / f"{body.clip_id}.bin" if body.clip_id else None
    pend_meta = PENDING / f"{body.clip_id}.json" if body.clip_id else None
    meta = json.loads(pend_meta.read_text()) if pend_meta and pend_meta.exists() else {}
    if tier < 1:
        for f in (pend_bin, pend_meta):
            if f:
                f.unlink(missing_ok=True)
        return {"status": "not stored (no consent)"}
    audio_path = None
    if audio_ok and pend_bin and pend_bin.exists():
        raw = pend_bin.read_bytes()
        audio_path = str(FB / "audio" / f"{body.clip_id}.bin")
        Path(audio_path).write_bytes(raw)
    for f in (pend_bin, pend_meta):
        if f:
            f.unlink(missing_ok=True)
    changed = clean(body.model_text) != clean(body.final_text)
    db.add(clip_id=body.clip_id or uuid.uuid4().hex, app_id=app_id, session_id=body.session_id,
           model_version=meta.get("model_version"), model_text=body.model_text, final_text=body.final_text,
           changed=changed, edit_wer=edit_wer(clean(body.model_text), clean(body.final_text)),
           correction_type=body.correction_type, consent_tier=tier, audio_path=audio_path,
           words=meta.get("words"))
    return {"status": "stored", "tier": tier, "audio_kept": bool(audio_path)}


class Delete(BaseModel):
    clip_id: str


@app.post("/delete")
def delete(body: Delete, x_api_key: str | None = Header(None)):
    check_key(x_api_key)
    path = db.delete(body.clip_id)
    if path:
        Path(path).unlink(missing_ok=True)
    for ext in ("bin", "json"):
        (PENDING / f"{body.clip_id}.{ext}").unlink(missing_ok=True)
    return {"status": "deleted"}


@app.post("/admin/reload")
def admin_reload(x_admin_key: str | None = Header(None)):
    check_admin(x_admin_key)
    holder.sync()
    return {"serving": holder.version, "error": holder.last_error}


@app.post("/admin/rollback")
def admin_rollback(x_admin_key: str | None = Header(None)):
    check_admin(x_admin_key)
    ok = registry.rollback()
    holder.sync()
    return {"rolled_back": ok, "serving": holder.version}


threading.Thread(target=watcher, daemon=True).start()


if __name__ == "__main__":
    uvicorn.run(app, host=args.host, port=args.port, proxy_headers=True, forwarded_allow_ips=args.trusted_proxy)
