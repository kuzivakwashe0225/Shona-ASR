import os, tempfile, numpy as np
from asr_plugin_lib import *

# word confidences: tokens a b | c with blank 5, repeats collapse
id2tok = {0: "a", 1: "b", 2: "c", 3: "|", 4: "[UNK]", 5: "[PAD]"}
ids = [0, 0, 5, 0, 1, 3, 2, 2, 5, 4]
pr = [.9, .8, .1, .6, .7, .9, .5, .9, .1, .4]
w = word_confidences(ids, pr, id2tok, 5)
assert [x["w"] for x in w] == ["aab", "c"], w   # a a(collapsed) blank a b -> a,a,b = "aab"
assert abs(w[0]["conf"] - np.mean([.9, .6, .7])) < 1e-3 and w[1]["conf"] == 0.9, w

# split: every piece short, nothing lost, cuts land in the quiet gap
sr = 16000; t = np.arange(sr * 50) / sr
wav = np.sin(2 * np.pi * 220 * t).astype("float32"); wav[int(20.5 * sr):int(20.9 * sr)] = 0
parts = split_audio(wav, sr)
assert sum(map(len, parts)) == len(wav) and max(map(len, parts)) <= 22 * sr
assert 20.4 * sr <= len(parts[0]) <= 21.0 * sr, len(parts[0])
assert len(split_audio(wav[:10 * sr], sr)) == 1

assert word_edit_distance("a b c", "a x c") == 1 and edit_wer("a b", "a b") == 0

d = tempfile.mkdtemp()
r = Registry(os.path.join(d, "reg", "registry.json"))
assert r.read()["champion"] is None and r.rollback() is False
r.promote({"version": "v1", "path": "/m/v1", "test_wer": 0.213})
r.promote({"version": "v2", "path": "/m/v2", "test_wer": 0.20})
assert r.read()["champion"]["version"] == "v2" and r.read()["previous"]["version"] == "v1"
r.reject({"version": "v3"}, "worse"); assert r.rollback() is True
assert r.read()["champion"]["version"] == "v1" and len(r.read()["history"]) == 4

db = FlywheelDB(os.path.join(d, "f.db"))
db.add(clip_id="c1", app_id="rollup", model_version="v1", model_text="a b", final_text="a c",
       changed=True, edit_wer=0.5, correction_type="heard", consent_tier=2, audio_path="/x.bin", words=w)
db.add(clip_id="c2", model_text="a", final_text="a", changed=False, edit_wer=0, correction_type="bogus", consent_tier=1)
assert db.stats()["stored"] == 2 and db.stats()["changed"] == 1
assert db.delete("c1") == "/x.bin" and db.stats()["stored"] == 1

rl = RateLimiter(); assert all(rl.allow("k", 3) for _ in range(3)) and not rl.allow("k", 3)
print("ALL LIB TESTS PASSED")
