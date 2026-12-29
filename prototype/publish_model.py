"""Turn a finished training run into the plugin's new champion model, if it earns it.

  python publish_model.py --run ~/asr/runs/A1_s42 --name A1_s42          # after training
  python publish_model.py --from-hf kuzivakwashe/shona-w2v-bert-ctc-v1 --name v1   # seed from the Hub
Steps: copy the model into ~/asr/registry/models/<version>, score it on FLEURS validation (decides) and test (recorded only) with the same
evaluator as the paper, compare with the current champion, promote (or reject and keep for audit),
optionally push the promoted model to the private Hub repo. The running server picks up a promotion
within --poll-sec seconds, with no restart.
"""
import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from asr_plugin_lib import Registry

p = argparse.ArgumentParser()
p.add_argument("--run", help="training run folder that contains best/")
p.add_argument("--from-hf", help="Hub repo id to download and publish (needs HF_TOKEN for private repos)")
p.add_argument("--name", required=True)
p.add_argument("--registry-dir", default="~/asr/registry")
p.add_argument("--max-wer", type=float, default=0.40, help="never promote a model worse than this")
p.add_argument("--min-gain", type=float, default=0.01, help="a new model must beat the champion on validation by this much (absolute WER; seeds differ by about 0.01 on the 333-clip validation set)")
p.add_argument("--push-hf", default=None, help="Hub repo id to push a promoted model to (needs HF_TOKEN)")
p.add_argument("--force", action="store_true", help="promote even if it does not beat the champion (e.g. seeding)")
args = p.parse_args()

reg_dir = Path(args.registry_dir).expanduser()
reg = Registry(reg_dir / "registry.json")
version = f"{args.name}-{datetime.datetime.now():%Y%m%d-%H%M}"
dest = reg_dir / "models" / version
dest.parent.mkdir(parents=True, exist_ok=True)

if args.from_hf:
    from huggingface_hub import snapshot_download
    snapshot_download(args.from_hf, local_dir=str(dest))
elif args.run:
    src = Path(args.run).expanduser() / "best"
    if not (src / "config.json").exists():
        sys.exit(f"{src} has no model (config.json missing)")
    shutil.copytree(src, dest)
else:
    sys.exit("give --run or --from-hf")

here = Path(__file__).parent


def score(model_dir, split):
    """WER/CER of a model folder on one FLEURS split, with the same evaluator as the paper."""
    out_csv = Path(model_dir) / f"preds_fleurs_{split}.csv"
    res = subprocess.run([sys.executable, str(here / "evaluate_model.py"), "--model", str(model_dir), "--split", split,
                          "--bs", "8", "--out", str(out_csv)], capture_output=True, text=True, cwd=str(here))
    m = re.search(r"WER ([0-9.]+)\s+CER ([0-9.]+)\s+\((\d+) clips\)", res.stdout)
    if not m:
        print(res.stdout[-1500:], res.stderr[-1500:])
        sys.exit(f"evaluation on {split} failed; model NOT promoted")
    return float(m.group(1)), float(m.group(2)), int(m.group(3))


# Promotion is decided on FLEURS VALIDATION, so the test set is not used to pick models. Test is scored
# and recorded for the log, but never compared against the champion.
vwer, vcer, vn = score(dest, "validation")
wer, cer, n = score(dest, "test")
entry = {"version": version, "path": str(dest), "valid_wer": vwer, "valid_cer": vcer, "valid_clips": vn,
         "test_wer": wer, "test_cer": cer, "test_clips": n,
         "created": datetime.datetime.now().isoformat(timespec="seconds"), "source": args.from_hf or args.run}
(dest / "metrics.json").write_text(json.dumps(entry, indent=2))

champ = reg.read().get("champion")
champ_v = None
if champ:
    champ_v = champ.get("valid_wer")
    if champ_v is None:  # champion was registered before validation scoring existed
        champ_v = score(champ["path"], "validation")[0]
if vwer > args.max_wer:
    reg.reject(entry, f"validation WER {vwer:.4f} above the absolute ceiling {args.max_wer}")
    print(f"REJECTED {version}: validation WER {vwer:.4f} > {args.max_wer}")
elif champ and not args.force and vwer > champ_v - args.min_gain:
    reg.reject(entry, f"validation WER {vwer:.4f} does not beat champion {champ['version']} ({champ_v:.4f}) by {args.min_gain}")
    print(f"REJECTED {version}: validation WER {vwer:.4f} vs champion {champ_v:.4f} (needs a gain of {args.min_gain})")
else:
    reg.promote(entry)
    print(f"PROMOTED {version}: validation WER {vwer:.4f}" + (f" (was {champ_v:.4f})" if champ else "")
          + f"; test WER {wer:.4f} CER {cer:.4f} on {n} clips (recorded, not used for the decision)")
    if args.push_hf:
        from huggingface_hub import HfApi
        HfApi().upload_folder(repo_id=args.push_hf, folder_path=str(dest), commit_message=f"{version} valid {vwer:.4f}",
                              ignore_patterns=["preds_*.csv"])
        print("pushed to", args.push_hf)
