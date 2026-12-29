"""Stage-2 fine-tuning: continue from the current champion (or any checkpoint) on a larger mixture.

  python train2.py --name S2_a --sources fleurs,waxal --epochs 3 --lr 2e-5 --eval_steps 500 --wall_hours 10
  python train2.py --name S2_smoke --smoke          # 3-minute pipeline test
Selection of the best checkpoint uses FLEURS validation (the paper's dev set); WAXAL validation is logged
alongside. FLEURS test is touched only once, at the end. Stops cleanly after --wall_hours and keeps the best
checkpoint so far; resume with --resume.
"""
import argparse
import csv
import dataclasses
import datetime
import json
import math
import os
import time

import jiwer
import torch
from datasets import concatenate_datasets
from transformers import (Trainer, TrainerCallback, TrainingArguments, Wav2Vec2BertForCTC,
                          Wav2Vec2BertProcessor, set_seed)

import data_sources as D
from asr_plugin_lib import Registry
from common import HOME, Collator

p = argparse.ArgumentParser()
p.add_argument("--name", required=True)
p.add_argument("--init_from", default=None, help="model folder to continue from (default: the registry champion)")
p.add_argument("--sources", default="fleurs,waxal", help="comma list of: fleurs, waxal, pseudo, english")
p.add_argument("--fleurs_repeat", type=int, default=2, help="times the FLEURS train set is repeated in the mixture (replay)")
p.add_argument("--waxal_hours", type=float, default=None)
p.add_argument("--pseudo_hours", type=float, default=50.0)
p.add_argument("--pseudo_tiers", default="very_high")
p.add_argument("--pseudo_root", default="~/mms_shona_production/shona_dataset/data", help="folder with *.parquet pseudo-labelled clips")
p.add_argument("--english_hours", type=float, default=20.0, help="English speech hours when sources include english (FLEURS en first, then LibriSpeech)")
p.add_argument("--max_sec", type=float, default=30.0)
p.add_argument("--epochs", type=float, default=3)
p.add_argument("--bs", type=int, default=8)
p.add_argument("--accum", type=int, default=2)
p.add_argument("--lr", type=float, default=2e-5)
p.add_argument("--eval_steps", type=int, default=500)
p.add_argument("--seed", type=int, default=42)
p.add_argument("--workers", type=int, default=8)
p.add_argument("--dropout", type=float, default=0.0)
p.add_argument("--mask_time_prob", type=float, default=0.0)
p.add_argument("--wall_hours", type=float, default=10.0)
p.add_argument("--resume", action="store_true")
p.add_argument("--smoke", action="store_true")
args = p.parse_args()

set_seed(args.seed)
out = os.path.join(HOME, "runs", args.name)
os.makedirs(out, exist_ok=True)
init = args.init_from
if not init:
    champ = Registry(os.path.join(HOME, "registry", "registry.json")).read().get("champion")
    if not champ:
        raise SystemExit("no --init_from and the registry has no champion")
    init = champ["path"]
print("continuing from", init, flush=True)

cap = 0.2 if args.smoke else None
srcs = [s.strip() for s in args.sources.split(",")]
parts, valids = [], {}
fl_train = D.load_fleurs("train", args.max_sec, cap, args.seed)
fl_valid = D.load_fleurs("validation", args.max_sec, cap, args.seed)
valids["fleurs"] = fl_valid
if "fleurs" in srcs:
    parts += [fl_train] * (1 if args.smoke else args.fleurs_repeat)
if "waxal" in srcs:
    parts.append(D.load_waxal("train", args.max_sec, cap or args.waxal_hours, args.seed))
    wv = D.load_waxal("validation", args.max_sec, 0.2 if args.smoke else 0.5, args.seed)  # about 30 min for monitoring
    valids["waxal"] = wv
if "pseudo" in srcs:
    parts.append(D.load_pseudo(tuple(args.pseudo_tiers.split(",")), args.max_sec, cap or args.pseudo_hours, args.seed, args.pseudo_root))
if "english" in srcs:
    en_f = D.load_english("train", args.max_sec, cap or min(args.english_hours, 10.0), args.seed, "fleurs")
    parts.append(en_f)
    extra = args.english_hours - sum(en_f["input_length"]) / 3600
    if extra > 0.5 and not args.smoke:
        parts.append(D.load_english("train", args.max_sec, extra, args.seed, "librispeech"))
    valids["english"] = D.load_english("validation", args.max_sec, 0.2 if args.smoke else 0.5, args.seed, "fleurs")
train = concatenate_datasets(parts).shuffle(seed=args.seed)
test = D.load_fleurs("test", max_sec=1e9)  # all clips that pass the text rule, no length cap (same as the paper)
train_hours = sum(train["input_length"]) / 3600
print(f"TRAIN MIXTURE: {len(train)} clips, {train_hours:.2f} h from {srcs}", flush=True)

processor = Wav2Vec2BertProcessor.from_pretrained(init)
pad_id = processor.tokenizer.pad_token_id
model = Wav2Vec2BertForCTC.from_pretrained(
    init, attention_dropout=args.dropout, hidden_dropout=args.dropout, feat_proj_dropout=args.dropout,
    mask_time_prob=args.mask_time_prob, ctc_loss_reduction="mean", ctc_zero_infinity=True, pad_token_id=pad_id)

steps_per_epoch = math.ceil(len(train) / (args.bs * args.accum))
total_steps = max(1, int(steps_per_epoch * (1 if args.smoke else args.epochs)))
warmup = max(1, int(0.05 * total_steps))
print(f"{steps_per_epoch} steps/epoch, {total_steps} total, eval every {args.eval_steps}", flush=True)


def preprocess_logits(logits, labels):
    return logits.argmax(-1)  # avoid the -100 padding artefact (see train.py)


def compute_metrics(pred):
    ids = pred.predictions.copy()
    ids[ids == -100] = pad_id
    labels = pred.label_ids.copy()
    labels[labels == -100] = pad_id
    hyp = processor.tokenizer.batch_decode(ids)
    ref = processor.tokenizer.batch_decode(labels, group_tokens=False)
    return {"wer": jiwer.wer(ref, hyp), "cer": jiwer.cer(ref, hyp)}


kw = dict(
    output_dir=out, per_device_train_batch_size=args.bs, per_device_eval_batch_size=args.bs,
    gradient_accumulation_steps=args.accum, max_steps=total_steps, learning_rate=args.lr, warmup_steps=warmup,
    bf16=True, eval_strategy="steps", eval_steps=args.eval_steps, save_strategy="steps", save_steps=args.eval_steps,
    save_total_limit=3, load_best_model_at_end=True, metric_for_best_model="eval_fleurs_wer", greater_is_better=False,
    logging_steps=50, dataloader_num_workers=args.workers, remove_unused_columns=False, eval_accumulation_steps=10,
    report_to="none", seed=args.seed, data_seed=args.seed,
)
fields = {f.name for f in dataclasses.fields(TrainingArguments)}
if "group_by_length" in fields:
    kw.update(group_by_length=True, length_column_name="input_length")
elif "train_sampling_strategy" in fields:
    kw.update(train_sampling_strategy="group_by_length")
    if "length_column_name" in fields:
        kw.update(length_column_name="input_length")
else:
    print("[warn] no length-grouped batching in this transformers version; random batches", flush=True)
kw = {k: v for k, v in kw.items() if k in fields}


class WallClock(TrainerCallback):
    def __init__(self, hours):
        self.t0, self.limit = time.time(), hours * 3600

    def on_step_end(self, a, state, control, **k):
        if time.time() - self.t0 > self.limit:
            print(f"[wall clock] {self.limit / 3600:.1f} h reached at step {state.global_step}: saving and stopping", flush=True)
            control.should_save = True
            control.should_training_stop = True


class NanGuard(TrainerCallback):
    """One NaN gradient ruins the weights for good (run S2_waxal_1208 trained 3.7 h on NaN). Stop at once instead."""
    def on_log(self, a, state, control, logs=None, **k):
        g = (logs or {}).get("grad_norm")
        if g is not None and not math.isfinite(float(g)):
            raise RuntimeError(f"grad_norm is {g} at step {state.global_step}: stopping so no more hours are wasted")


trainer = Trainer(model=model, args=TrainingArguments(**kw), train_dataset=train, eval_dataset=valids,
                  data_collator=Collator(processor), compute_metrics=compute_metrics,
                  preprocess_logits_for_metrics=preprocess_logits, callbacks=[WallClock(args.wall_hours), NanGuard()])
trainer.train(resume_from_checkpoint=True if args.resume else None)

best = os.path.join(out, "best")
trainer.save_model(best)
processor.save_pretrained(best)
res = {"args": vars(args), "init_from": init, "train_hours": train_hours, "train_clips": len(train)}
for name, ds in valids.items():
    res.update(trainer.evaluate(ds, metric_key_prefix=f"valid_{name}"))
res.update(trainer.evaluate(test, metric_key_prefix="test"))
json.dump(res, open(os.path.join(out, "results.json"), "w"), indent=2)
print(json.dumps(res, indent=2), flush=True)

log = os.path.join(HOME, "results_log.csv")
new = not os.path.exists(log)
with open(log, "a", newline="") as f:
    w = csv.writer(f)
    if new:
        w.writerow(["date", "run_name", "dataset", "split", "seed", "epochs", "max_hours", "train_loss_final",
                    "eval_wer", "eval_cer", "test_wer", "test_cer", "notes"])
    w.writerow([datetime.date.today().isoformat(), args.name, "+".join(srcs), "valid+test", args.seed, args.epochs,
                round(train_hours, 3), "", round(res.get("valid_fleurs_wer", float("nan")), 4),
                round(res.get("valid_fleurs_cer", float("nan")), 4), round(res.get("test_wer", float("nan")), 4),
                round(res.get("test_cer", float("nan")), 4),
                f"stage 2 from {os.path.basename(init)}; lr={args.lr}; fixed metric; rescore with evaluate_model.py"])
