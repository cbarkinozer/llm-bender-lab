"""Evaluate one arm with lm-evaluation-harness (in-memory HFLM) and store compact per-item records.

  python run_eval.py --model-dir ../qwen3-0.6b-base --arm R1 --workdir D:/tmp/looping --device cuda --dtype float32
Writes <model-dir>/results/eval/<tag>/<arm>/{metrics.json, samples_<task>.jsonl.gz}. The checkpoint built in
--workdir is deleted afterwards (one arm on disk at a time). Use --limit only for parity/speed probes (tagged).
"""
from __future__ import annotations

import argparse
import gzip
import json
import platform
import shutil
import subprocess
import time
from pathlib import Path

import torch
from transformers import AutoTokenizer

from build_looped import load_arm_model, load_arms, source_snapshot

TASKS_DEFAULT = ["arc_easy", "arc_challenge", "hellaswag", "winogrande", "piqa", "boolq", "wikitext"]
DTYPES = {"float32": torch.float32, "float16": torch.float16, "bfloat16": torch.bfloat16}
SEED = 1234
MAX_LENGTH = 2048


def compact(task: str, s: dict) -> dict:
    """Keep what paired analysis needs: id, gold, per-choice loglik, per-item metrics."""
    row = {"doc_id": s["doc_id"]}
    if "target" in s:
        row["target"] = s["target"] if isinstance(s["target"], (int, str)) else str(s["target"])
    fr = s.get("filtered_resps") or s.get("resps")
    if task == "ifeval":
        row["response"] = fr[0] if isinstance(fr[0], str) else str(fr[0])
        for k in ("prompt_level_strict_acc", "inst_level_strict_acc", "prompt_level_loose_acc", "inst_level_loose_acc"):
            row[k] = s.get(k)
        return row
    if task == "wikitext":
        row["word_perplexity"] = s.get("word_perplexity")  # (loglik, n_words)
        row["byte_perplexity"] = s.get("byte_perplexity")
    else:
        row["ll"] = [float(r[0]) if isinstance(r, (list, tuple)) else float(r) for r in fr]
    for k in ("acc", "acc_norm"):
        if k in s:
            row[k] = float(s[k])
    return row


def git_commit(path: Path) -> str | None:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=path, text=True).strip()
    except Exception:
        return None


def git_dirty(path: Path) -> bool | None:
    try:
        return bool(subprocess.check_output(["git", "status", "--porcelain", "--", "."], cwd=path, text=True).strip())
    except Exception:
        return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model-dir", required=True, type=Path)
    ap.add_argument("--arm", required=True)
    ap.add_argument("--workdir", required=True, type=Path)
    ap.add_argument("--tasks", nargs="+", default=TASKS_DEFAULT)
    ap.add_argument("--num-fewshot", type=int, default=0)
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    ap.add_argument("--dtype", choices=list(DTYPES), default="float32")
    ap.add_argument("--batch-size", type=int, default=4)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--tag", default=None, help="results subfolder; default eval-v1-<n>shot[-limitN]-<dtype>-<device>")
    ap.add_argument("--chat", action="store_true", help="apply chat template, thinking disabled (IFEval)")
    args = ap.parse_args()

    from lm_eval import simple_evaluate
    from lm_eval.models.huggingface import HFLM

    arms = load_arms(args.model_dir)
    tag = args.tag or (f"eval-v1-{args.num_fewshot}shot" + ("-chat" if args.chat else "")
                       + (f"-limit{args.limit}" if args.limit else "") + f"-{args.dtype}-{args.device.split(':')[0]}")
    out = args.model_dir / "results" / "eval" / tag / args.arm
    out.mkdir(parents=True, exist_ok=True)

    torch.manual_seed(SEED)
    t_load = time.perf_counter()
    model, manifest = load_arm_model(arms, args.arm, args.workdir, DTYPES[args.dtype], args.device)
    t_load = time.perf_counter() - t_load
    tok = AutoTokenizer.from_pretrained(source_snapshot(arms))
    lm = HFLM(pretrained=model, tokenizer=tok, batch_size=args.batch_size, max_length=MAX_LENGTH, device=args.device,
              **({"enable_thinking": False} if args.chat else {}))
    if args.device.startswith("cuda"):
        torch.cuda.reset_peak_memory_stats()

    metrics: dict = {"arm": args.arm, "spec": arms["arms"][args.arm], "base_model": arms["base_model"], "tag": tag,
                     "num_fewshot": args.num_fewshot, "limit": args.limit, "dtype": args.dtype, "chat": args.chat,
                     "device": args.device, "batch_size": args.batch_size, "max_length": MAX_LENGTH, "seed": SEED,
                     "load_seconds": round(t_load, 1), "tasks": {}, "task_hashes": {},
                     "checkpoint_manifest": None if manifest is None else
                     {k: manifest[k] for k in ("num_hidden_layers", "text_params", "output_sha256",
                                               "load_time_wrappers")}}
    for task in args.tasks:
        t0 = time.perf_counter()
        res = simple_evaluate(model=lm, tasks=[task], num_fewshot=args.num_fewshot, limit=args.limit,
                              log_samples=True, apply_chat_template=args.chat, random_seed=SEED, numpy_random_seed=SEED, torch_random_seed=SEED,
                              fewshot_random_seed=SEED, bootstrap_iters=0)
        dt = time.perf_counter() - t0
        r = {k.split(",")[0]: v for k, v in res["results"][task].items() if "," in k and "stderr" not in k}
        r["n"] = len(res["samples"][task])
        r["seconds"] = round(dt, 1)
        metrics["tasks"][task] = r
        metrics["task_hashes"][task] = res.get("task_hashes", {}).get(task)
        with gzip.open(out / f"samples_{task}.jsonl.gz", "wt", encoding="utf-8") as f:
            for s in res["samples"][task]:
                f.write(json.dumps(compact(task, s)) + "\n")
        print(f"[{args.arm}] {task}: " + ", ".join(f"{k}={v:.4f}" if isinstance(v, float) else f"{k}={v}"
                                                   for k, v in r.items()), flush=True)

    if args.device.startswith("cuda"):
        metrics["peak_cuda_memory_gib"] = round(torch.cuda.max_memory_allocated() / 2**30, 3)
    import lm_eval
    import transformers
    metrics["environment"] = {"python": platform.python_version(), "torch": torch.__version__,
                              "transformers": transformers.__version__, "lm_eval": lm_eval.__version__,
                              "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None}
    metrics["git_commit"], metrics["git_dirty"] = git_commit(args.model_dir), git_dirty(args.model_dir.parent)
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")

    del model, lm
    ckpt = args.workdir / args.arm
    if ckpt.exists():
        shutil.rmtree(ckpt)


if __name__ == "__main__":
    main()
