"""Extra Shona training sources for stage-2 fine-tuning. Every source is reduced to the same three
columns (audio bytes, text, input_length) and the same text rule as the FLEURS runs: lowercase,
letters a-z and spaces only (clips whose text has digits or accents are dropped), 1 s <= length <= max_sec.

  FLEURS  human transcripts (our main dev/test set; 7.4 h of train)
  WAXAL   google/WaxalNLP, config sna_asr: human-labelled train/validation/test splits (the 'unlabeled'
          split is NOT used here)
  PSEUDO  manassehzw/shona-waxal-pseudo-labeled, the local copy from the earlier MMS project:
          Sunbird Whisper pseudo-labels with agreement tiers. Noisy; use only as an ablation.
"""
import glob
import io
import os
import re

import numpy as np
import soundfile as sf
from datasets import Audio, Value, load_dataset

from common import SR, clean, load_split

_ONLY = re.compile(r"^[a-z ]+$")
TEXT_COLS = ("transcription", "text", "transcript", "sentence", "normalized_text")
KEEP = ["audio", "text", "input_length"]


def _pick(cols, options, what):
    for c in options:
        if c in cols:
            return c
    raise KeyError(f"no {what} column among {cols}")


def _seconds(ds):
    cols = ds.column_names
    for c in ("duration", "audio_duration"):
        if c in cols:
            return np.array(ds[c], dtype=float)
    if "num_samples" in cols:
        return np.array(ds["num_samples"], dtype=float) / SR
    out = []
    for ex in ds.select_columns(["audio"]):
        try:
            out.append(sf.info(io.BytesIO(ex["audio"]["bytes"])).duration)
        except Exception:
            out.append(0.0)
    return np.array(out)


def _prepare(ds, text_col, tag, max_sec, max_hours, seed, min_sec=1.0, ratio=False):
    texts = [clean(t or "") for t in ds[text_col]]
    secs = _seconds(ds)
    keep = [i for i, t in enumerate(texts) if t and _ONLY.match(t) and min_sec <= secs[i] <= max_sec]
    n_all = len(texts)
    if ratio:
        # CTC needs at least one output frame per symbol (the model gives about 25 frames per second), so a transcript
        # longer than about 20 symbols per second of audio can never be aligned and gives an infinite loss, which
        # ruined run S2_waxal_1208. Fewer than 1.5 symbols per second means transcript and audio do not match.
        before = len(keep)
        keep = [i for i in keep if 1.5 * secs[i] <= len(texts[i]) <= 20.0 * secs[i]]
        print(f"[{tag}] length-ratio filter removed {before - len(keep)} of {before} clips", flush=True)
    if max_hours is not None:
        rng = np.random.RandomState(seed)
        rng.shuffle(keep)
        total, kept = 0.0, []
        for i in keep:
            if total >= max_hours * 3600:
                break
            kept.append(i)
            total += secs[i]
        keep = sorted(kept)
    ds = ds.select(keep)
    for c in ("text", "input_length"):
        if c in ds.column_names:
            ds = ds.remove_columns([c])
    ds = ds.add_column("text", [texts[i] for i in keep]).add_column("input_length", [float(secs[i]) for i in keep])
    ds = ds.select_columns(KEEP).cast_column("input_length", Value("float32"))
    hours = sum(ds["input_length"]) / 3600
    print(f"[{tag}] kept {len(ds)} of {n_all} clips, {hours:.2f} h (max_sec={max_sec}, max_hours={max_hours})", flush=True)
    return ds


def load_fleurs(split, max_sec=30.0, max_hours=None, seed=0):
    ds = load_split(split, max_sec=max_sec, max_hours=max_hours, seed=seed)
    return ds.select_columns(KEEP).cast_column("input_length", Value("float32"))


def load_waxal(split, max_sec=30.0, max_hours=None, seed=0, config="sna_asr"):
    ds = load_dataset("google/WaxalNLP", config, split=split).cast_column("audio", Audio(decode=False))
    return _prepare(ds, _pick(ds.column_names, TEXT_COLS, "text"), f"waxal-{split}", max_sec, max_hours, seed, ratio=True)


def load_english(split, max_sec=30.0, max_hours=None, seed=0, source="fleurs"):
    """English read speech for the bilingual model, reduced to the same three columns and the same a-z rule.
    source "fleurs": FLEURS en_us (about 10 h train); "librispeech": LibriSpeech clean train.100 (validation/test: clean)."""
    if source == "fleurs":
        ds = load_dataset("google/fleurs", "en_us", split=split).cast_column("audio", Audio(decode=False))
        return _prepare(ds, "transcription", f"en-fleurs-{split}", max_sec, max_hours, seed, ratio=True)
    cfg_split = {"train": "train.100", "validation": "validation", "test": "test"}[split]
    ds = load_dataset("openslr/librispeech_asr", "clean", split=cfg_split).cast_column("audio", Audio(decode=False))
    return _prepare(ds, "text", f"en-libri-{split}", max_sec, max_hours, seed, ratio=True)


def load_pseudo(tiers=("very_high",), max_sec=30.0, max_hours=None, seed=0,
                root="~/mms_shona_production/shona_dataset/data"):
    files = sorted(glob.glob(os.path.join(os.path.expanduser(root), "*.parquet")))
    if not files:
        raise FileNotFoundError(f"no parquet files under {root}")
    ds = load_dataset("parquet", data_files=files, split="train").cast_column("audio", Audio(decode=False))
    keep = [i for i, t in enumerate(ds["pseudo_label_confidence"]) if t in tiers]
    return _prepare(ds.select(keep), "transcript", "pseudo-" + "+".join(tiers), max_sec, max_hours, seed, ratio=True)
