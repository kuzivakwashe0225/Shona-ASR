#!/usr/bin/env python3
"""Review users' translation corrections and export the approved ones for training.
  ./venv/bin/python review_translations.py            # approve / reject the pending ones
  ./venv/bin/python review_translations.py --export   # write approved pairs to mt/data/corrections.jsonl"""
import argparse, json, os, sqlite3

p = argparse.ArgumentParser()
p.add_argument("--db", default="~/asr/flywheel_data/flywheel.db")
p.add_argument("--out", default="~/asr/mt/data/corrections.jsonl")
p.add_argument("--export", action="store_true")
a = p.parse_args()
c = sqlite3.connect(os.path.expanduser(a.db), timeout=30)

if a.export:
    rows = c.execute("SELECT shona_text, corrected_english FROM translations WHERE split='approved' AND deleted=0").fetchall()
    out = os.path.expanduser(a.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        for sn, en in rows:
            f.write(json.dumps({"sn": sn, "en": en, "src": "user_correction"}, ensure_ascii=False) + "\n")
    print(f"wrote {len(rows)} approved pairs to {out}")
else:
    rows = c.execute("SELECT fix_id, shona_text, machine_english, corrected_english FROM translations"
                     " WHERE split='pending_review' AND deleted=0 ORDER BY ts").fetchall()
    print(f"{len(rows)} waiting for review")
    for fix_id, sn, mt, en in rows:
        print(f"\nShona:      {sn!r}\nMachine:    {mt!r}\nCorrection: {en!r}")
        k = input("[a]pprove  [r]eject  [s]kip  [q]uit > ").strip().lower()
        if k == "q":
            break
        if k in ("a", "r"):
            with c:
                c.execute("UPDATE translations SET split=? WHERE fix_id=? AND deleted=0",
                          ("approved" if k == "a" else "rejected", fix_id))
