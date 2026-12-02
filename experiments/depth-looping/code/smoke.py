"""Smoke test: coherence, repetition and a small WikiText-2 *validation* perplexity for several arms.

  python smoke.py --model-dir ../qwen3.5-0.8b --arms E0 E1 E2 E2w --workdir D:/tmp/looping
Loads each arm via load_arm_model (cached greedy decoding), CPU fp32 by default. Not a benchmark: sizes are tiny
and the test split is never touched. Chat prompts for chat models, plain completions for base models.
Writes <model-dir>/results/smoke.json.
"""
from __future__ import annotations

import argparse
import json
import math
import shutil
import time
from pathlib import Path

import pyarrow.parquet as pq
import torch
from huggingface_hub import hf_hub_download
from transformers import AutoTokenizer

from build_looped import load_arm_model, load_arms, source_snapshot
from looping import sha256_file

WIKITEXT = {"repo": "Salesforce/wikitext", "revision": "b08601e04326c79dfdd32d625aee71d232d685c3",
            "file": "wikitext-2-raw-v1/validation-00000-of-00001.parquet"}
PPL_TOKENS, PPL_CHUNK = 8192, 2048
GEN_TOKENS = 80
CHAT_PROMPTS = [
    "Explain in two sentences why the sky is blue.",
    "List three prime numbers greater than 20, separated by commas.",
    "Write a haiku about autumn rain.",
    "If a train travels 60 km in 45 minutes, what is its average speed in km/h? Answer briefly.",
]
BASE_PROMPTS = [
    "The sky appears blue because",
    "Three prime numbers greater than 20 are",
    "Autumn rain fell on the old town, and",
    "A train travels 60 km in 45 minutes. Its average speed in km/h is",
]


def rep4(ids: list[int]) -> float:
    grams = [tuple(ids[i:i + 4]) for i in range(len(ids) - 3)]
    return 0.0 if not grams else 1 - len(set(grams)) / len(grams)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model-dir", required=True, type=Path)
    ap.add_argument("--arms", nargs="+", required=True)
    ap.add_argument("--workdir", required=True, type=Path)
    ap.add_argument("--device", default="cpu")
    args = ap.parse_args()
    torch.manual_seed(0)

    arms = load_arms(args.model_dir)
    src = source_snapshot(arms)
    tok = AutoTokenizer.from_pretrained(src)
    wt_path = hf_hub_download(WIKITEXT["repo"], WIKITEXT["file"], repo_type="dataset", revision=WIKITEXT["revision"])
    text = "\n\n".join(pq.read_table(wt_path).column("text").to_pylist())
    wt_ids = tok(text, return_tensors="pt").input_ids[:, :PPL_TOKENS].to(args.device)
    if arms.get("chat_model"):
        prompts = [tok.apply_chat_template([{"role": "user", "content": p}], tokenize=False,
                                           add_generation_prompt=True, enable_thinking=False) for p in CHAT_PROMPTS]
    else:
        prompts = BASE_PROMPTS

    R = {"wikitext": {**WIKITEXT, "sha256": sha256_file(Path(wt_path)), "tokens": int(wt_ids.shape[1]),
                      "chunk": PPL_CHUNK},
         "gen_tokens": GEN_TOKENS, "device": args.device, "dtype": "float32", "arms": {}}
    for name in args.arms:
        model, _ = load_arm_model(arms, name, args.workdir, torch.float32, args.device)
        res: dict = {"spec": arms["arms"][name]}
        with torch.no_grad():
            nll, n, t0 = 0.0, 0, time.perf_counter()
            for s in range(0, wt_ids.shape[1], PPL_CHUNK):
                chunk = wt_ids[:, s:s + PPL_CHUNK]
                out = model(input_ids=chunk, labels=chunk, use_cache=False)
                k = chunk.shape[1] - 1
                nll, n = nll + out.loss.item() * k, n + k
            res["ppl_val_smoke"] = math.exp(nll / n)
            res["ppl_seconds"] = round(time.perf_counter() - t0, 1)
            res["generations"] = []
            for p in prompts:
                ids = tok(p, return_tensors="pt").input_ids.to(args.device)
                g = model.generate(ids, max_new_tokens=GEN_TOKENS, do_sample=False)[0, ids.shape[1]:]
                res["generations"].append({"text": tok.decode(g, skip_special_tokens=True),
                                           "rep4": round(rep4(g.tolist()), 3), "n_tokens": int(g.shape[0])})
        res["mean_rep4"] = round(sum(x["rep4"] for x in res["generations"]) / len(res["generations"]), 3)
        R["arms"][name] = res
        print(f"{name}: ppl={res['ppl_val_smoke']:.3f} rep4={res['mean_rep4']} ({res['ppl_seconds']}s ppl)", flush=True)
        del model
        if (args.workdir / name).exists():
            shutil.rmtree(args.workdir / name)

    out = args.model_dir / "results" / "smoke.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(R, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
