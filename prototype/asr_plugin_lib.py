"""Pure-Python helpers for the Shona ASR plugin (numpy + stdlib only, so they can be unit-tested
without a GPU): model registry, feedback database, per-word confidence, audio splitting, rate limiter."""
import json
import os
import sqlite3
import threading
import time
from collections import defaultdict, deque
from pathlib import Path

import numpy as np


# ---------------------------------------------------------------- text / confidence
def word_edit_distance(a, b):
    """Word-level Levenshtein distance between two strings."""
    x, y = a.split(), b.split()
    prev = list(range(len(y) + 1))
    for i, wx in enumerate(x, 1):
        cur = [i]
        for j, wy in enumerate(y, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (wx != wy)))
        prev = cur
    return prev[-1]


def edit_wer(model_text, final_text):
    n = max(1, len(final_text.split()))
    return word_edit_distance(model_text, final_text) / n


def word_confidences(frame_ids, frame_probs, id2tok, pad_id, delim="|"):
    """Greedy CTC path -> [{'w': word, 'conf': mean max-probability of its characters}].
    Repeats collapse and the blank/pad id separates repeats, as in standard CTC decoding."""
    chars, prev = [], -1
    for i, p in zip(frame_ids, frame_probs):
        i, p = int(i), float(p)
        if i == pad_id:
            prev = i
            continue
        if i == prev:
            if chars:
                chars[-1][1] = max(chars[-1][1], p)
            continue
        chars.append([i, p])
        prev = i
    words, cur, probs = [], [], []

    def close():
        if cur:
            words.append({"w": "".join(cur), "conf": round(float(np.mean(probs)), 3)})
        cur.clear()
        probs.clear()

    for i, p in chars:
        tok = id2tok.get(i, "")
        if tok == delim:
            close()
        elif tok.startswith("["):  # [UNK] and friends
            continue
        else:
            cur.append(tok)
            probs.append(p)
    close()
    return words


def split_audio(wav, sr, max_sec=20.0, search_sec=2.0):
    """Cut long audio into pieces of at most max_sec + search_sec, cutting at the quietest point
    near each boundary so words are not split in half."""
    n, size, search = len(wav), int(max_sec * sr), int(search_sec * sr)
    if n <= size + search:
        return [wav]
    out, start, w = [], 0, max(1, int(0.05 * sr))
    while n - start > size + search:
        lo, hi = start + size - search, min(start + size + search, n)
        energy = np.convolve(np.abs(wav[lo:hi]), np.ones(w) / w, mode="valid")
        cut = lo + int(np.argmin(energy)) + w // 2
        out.append(wav[start:cut])
        start = cut
    out.append(wav[start:])
    return out


# ---------------------------------------------------------------- registry
class Registry:
    """A small JSON file that says which model folder is the champion. The training side writes it
    (publish_model.py); the server watches it. Writes are atomic."""

    def __init__(self, path):
        self.path = Path(os.path.expanduser(str(path)))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def read(self):
        if not self.path.exists():
            return {"champion": None, "previous": None, "history": []}
        return json.loads(self.path.read_text())

    def _write(self, d):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, indent=2))
        os.replace(tmp, self.path)

    def promote(self, entry):
        with self._lock:
            d = self.read()
            d["previous"] = d["champion"]
            d["champion"] = entry
            d["history"].append({"action": "promote", "ts": time.time(), **entry})
            self._write(d)

    def reject(self, entry, reason):
        with self._lock:
            d = self.read()
            d["history"].append({"action": "reject", "reason": reason, "ts": time.time(), **entry})
            self._write(d)

    def rollback(self):
        with self._lock:
            d = self.read()
            if not d.get("previous"):
                return False
            d["history"].append({"action": "rollback", "ts": time.time(),
                                 "from": d["champion"]["version"], "to": d["previous"]["version"]})
            d["champion"], d["previous"] = d["previous"], d["champion"]
            self._write(d)
            return True


# ---------------------------------------------------------------- feedback database
SCHEMA = """
CREATE TABLE IF NOT EXISTS utterances (
  clip_id TEXT PRIMARY KEY, ts REAL, app_id TEXT, session_id TEXT, model_version TEXT,
  model_text TEXT, final_text TEXT, changed INTEGER, edit_wer REAL, correction_type TEXT,
  consent_tier INTEGER, audio_kept INTEGER, audio_path TEXT, words_json TEXT,
  split TEXT DEFAULT 'pending_review', review_votes INTEGER DEFAULT 0, deleted INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS translations (
  fix_id TEXT PRIMARY KEY, ts REAL, clip_id TEXT, app_id TEXT, session_id TEXT,
  shona_text TEXT, machine_english TEXT, corrected_english TEXT,
  split TEXT DEFAULT 'pending_review', deleted INTEGER DEFAULT 0
);
"""
CORRECTION_TYPES = {"heard", "said", "unsure", ""}


class FlywheelDB:
    """Every stored correction, with the model version that produced it, the consent tier it was
    given under, and a review status. Nothing here is used for training until a reviewer has
    validated it (split becomes 'train_candidate'); 'said' edits (the user changed their mind) are
    never training candidates."""

    def __init__(self, path):
        self.path = str(path)
        with self._c() as c:
            c.executescript(SCHEMA)

    def _c(self):
        return sqlite3.connect(self.path, timeout=30)

    def add(self, **r):
        ctype = r.get("correction_type", "") if r.get("correction_type", "") in CORRECTION_TYPES else ""
        with self._c() as c:
            c.execute(
                "INSERT OR REPLACE INTO utterances (clip_id, ts, app_id, session_id, model_version, model_text,"
                " final_text, changed, edit_wer, correction_type, consent_tier, audio_kept, audio_path, words_json)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (r["clip_id"], time.time(), r.get("app_id"), r.get("session_id"), r.get("model_version"),
                 r["model_text"], r["final_text"], int(r["changed"]), r["edit_wer"], ctype,
                 int(r["consent_tier"]), int(bool(r.get("audio_path"))), r.get("audio_path"),
                 json.dumps(r.get("words") or [])))

    def add_translation(self, fix_id, **r):
        """A user's correction of the machine translation. Not used for training until a reviewer approves it."""
        with self._c() as c:
            c.execute("INSERT INTO translations (fix_id, ts, clip_id, app_id, session_id, shona_text,"
                      " machine_english, corrected_english) VALUES (?,?,?,?,?,?,?,?)",
                      (fix_id, time.time(), r.get("clip_id"), r.get("app_id"), r.get("session_id"),
                       r["shona_text"], r["machine_english"], r["corrected_english"]))

    def delete_translation(self, fix_id):
        with self._c() as c:
            c.execute("UPDATE translations SET deleted=1, shona_text='', machine_english='',"
                      " corrected_english='', split='deleted' WHERE fix_id=?", (fix_id,))

    def delete(self, clip_id):
        """Withdraw consent: remove the row's text and return the audio path (caller deletes the file)."""
        with self._c() as c:
            row = c.execute("SELECT audio_path FROM utterances WHERE clip_id=?", (clip_id,)).fetchone()
            c.execute("UPDATE utterances SET deleted=1, model_text='', final_text='', words_json='[]',"
                      " audio_path=NULL, audio_kept=0, split='deleted' WHERE clip_id=?", (clip_id,))
        return row[0] if row else None

    def stats(self):
        with self._c() as c:
            q = lambda s: c.execute(s).fetchone()[0]
            return {
                "stored": q("SELECT COUNT(*) FROM utterances WHERE deleted=0"),
                "changed": q("SELECT COUNT(*) FROM utterances WHERE deleted=0 AND changed=1"),
                "by_model": dict(c.execute("SELECT model_version, COUNT(*) FROM utterances WHERE deleted=0"
                                           " GROUP BY model_version").fetchall()),
                "mean_edit_wer": q("SELECT COALESCE(AVG(edit_wer),0) FROM utterances WHERE deleted=0"),
            }


# ---------------------------------------------------------------- rate limiting
class RateLimiter:
    def __init__(self):
        self.hits = defaultdict(deque)
        self.lock = threading.Lock()

    def allow(self, key, limit, window_sec=60.0):
        now = time.time()
        with self.lock:
            q = self.hits[key]
            while q and q[0] < now - window_sec:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            return True
