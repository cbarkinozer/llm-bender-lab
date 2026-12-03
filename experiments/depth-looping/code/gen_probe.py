"""Repetition probe + efficiency (prefill/decode throughput, peak memory, size) for one arm.

  python gen_probe.py --model-dir ../qwen3.5-0.8b --arm E2 --workdir /workspace/work --device cuda
Writes <model-dir>/results/probe/<arm>.json. Throughput is relative evidence only: every arm uses the identical
stack (fp32, HF eager loop, no fused DeltaNet kernels), so compare arms, not absolute numbers with other engines.
"""
from __future__ import annotations

import argparse
import json
import shutil
import statistics
import time
from pathlib import Path

import torch
from transformers import AutoTokenizer

from build_looped import load_arm_model, load_arms, source_snapshot

SEED = 1234
GEN_TOKENS = 256
PREFILL_TOKENS, DECODE_TOKENS, WARMUP, REPEATS = 512, 128, 2, 5
# Fixed before any run (2026-12-02). Open-ended prompts where degenerate looping is likely to show up.
CHAT_PROMPTS = [
    "Write a short story about a lighthouse keeper who finds a message in a bottle.",
    "Explain how a refrigerator works to a ten-year-old.",
    "Describe your ideal weekend in detail.",
    "List twenty different fruits, one per line.",
    "Write a product description for a reusable water bottle.",
    "What are the pros and cons of working from home? Give a balanced answer.",
    "Summarize the plot of Romeo and Juliet.",
    "Write a poem about the ocean with at least four stanzas.",
    "Give step-by-step instructions for making a cup of tea.",
    "Explain the difference between weather and climate.",
    "Write a formal email requesting a meeting with a professor.",
    "Count from one to thirty in words.",
    "Describe the water cycle.",
    "What advice would you give to a new university student?",
    "Write a dialogue between a cat and a dog about breakfast.",
    "Explain what a prime number is and give examples.",
]
BASE_PROMPTS = [
    "Once upon a time, a lighthouse keeper found a message in a bottle. It said",
    "A refrigerator works by",
    "My ideal weekend starts on Saturday morning, when",
    "Here is a list of twenty fruits:\n1.",
    "Introducing our new reusable water bottle:",
    "Working from home has advantages and disadvantages. On the one hand,",
    "Romeo and Juliet is a tragedy by William Shakespeare. The story begins",
    "The ocean, vast and deep,",
    "To make a cup of tea, first",
    "Weather and climate are different because",
    "Dear Professor Smith,\n\nI am writing to",
    "One, two, three,",
    "The water cycle describes",
    "My advice to a new university student is",
    "Cat: Good morning! What's for breakfast?\nDog:",
    "A prime number is",
]


def ngram_stats(ids: list[int]) -> dict:
    grams4 = [tuple(ids[i:i + 4]) for i in range(len(ids) - 3)]
    grams2 = [tuple(ids[i:i + 2]) for i in range(len(ids) - 1)]
    loop = False  # any 4-gram repeated >= 4 times back to back
    for p in range(1, 33):  # period of the repeating unit
        run = 0
        for i in range(p, len(ids)):
            run = run + 1 if ids[i] == ids[i - p] else 0
            if run >= 3 * p and run >= 12:
                loop = True
                break
        if loop:
            break
    return {"rep4": 0.0 if not grams4 else 1 - len(set(grams4)) / len(grams4),
            "distinct2": 0.0 if not grams2 else len(set(grams2)) / len(grams2), "loop": loop}


def timed(fn, device: str) -> float:
    if device.startswith("cuda"):
        torch.cuda.synchronize()
    t = time.perf_counter()
    fn()
    if device.startswith("cuda"):
        torch.cuda.synchronize()
    return time.perf_counter() - t


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model-dir", required=True, type=Path)
    ap.add_argument("--arm", required=True)
    ap.add_argument("--workdir", required=True, type=Path)
    ap.add_argument("--device", default="cuda")
    args = ap.parse_args()
    torch.manual_seed(SEED)

    arms = load_arms(args.model_dir)
    tok = AutoTokenizer.from_pretrained(source_snapshot(arms))
    model, manifest = load_arm_model(arms, args.arm, args.workdir, torch.float32, args.device)
    chat = bool(arms.get("chat_model"))
    prompts = ([tok.apply_chat_template([{"role": "user", "content": p}], tokenize=False, add_generation_prompt=True,
                                        enable_thinking=False) for p in CHAT_PROMPTS] if chat else BASE_PROMPTS)
    R: dict = {"arm": args.arm, "spec": arms["arms"][args.arm], "device": args.device, "dtype": "float32",
               "gen_tokens": GEN_TOKENS, "chat": chat, "generations": []}

    with torch.no_grad():
        for p in prompts:
            ids = tok(p, return_tensors="pt").input_ids.to(args.device)
            g = model.generate(ids, max_new_tokens=GEN_TOKENS, do_sample=False)[0, ids.shape[1]:].tolist()
            R["generations"].append({"prompt": p, "text": tok.decode(g, skip_special_tokens=True),
                                     "n_tokens": len(g), **ngram_stats(g)})
        gens = R["generations"]
        R["repetition"] = {"mean_rep4": statistics.mean(x["rep4"] for x in gens),
                           "mean_distinct2": statistics.mean(x["distinct2"] for x in gens),
                           "loop_fraction": sum(x["loop"] for x in gens) / len(gens),
                           "mean_tokens": statistics.mean(x["n_tokens"] for x in gens)}

        # efficiency: batch 1, fixed random token ids (same seed for every arm)
        g = torch.Generator().manual_seed(SEED)
        pre = torch.randint(1000, 20000, (1, PREFILL_TOKENS), generator=g).to(args.device)
        if args.device.startswith("cuda"):
            torch.cuda.empty_cache()
            torch.cuda.reset_peak_memory_stats()
        f_pre = lambda: model(input_ids=pre, use_cache=False)  # noqa: E731
        f_dec = lambda: model.generate(pre[:, :32], max_new_tokens=DECODE_TOKENS, min_new_tokens=DECODE_TOKENS,  # noqa: E731
                                       do_sample=False)
        for _ in range(WARMUP):
            f_pre(), f_dec()
        t_pre = [timed(f_pre, args.device) for _ in range(REPEATS)]
        t_dec = [timed(f_dec, args.device) for _ in range(REPEATS)]
        R["efficiency"] = {
            "prefill_tokens_per_s": PREFILL_TOKENS / statistics.median(t_pre),
            "decode_tokens_per_s": DECODE_TOKENS / statistics.median(t_dec),  # includes a 32-token prefill
            "prefill_times_s": t_pre, "decode_times_s": t_dec,
            "peak_cuda_memory_gib": (torch.cuda.max_memory_allocated() / 2**30) if args.device.startswith("cuda")
            else None,
        }
    tm_params = sum(p.numel() for p in model.parameters())
    R["size"] = {"loaded_params": tm_params,
                 "text_params_checkpoint": None if manifest is None else manifest["text_params"],
                 "num_hidden_layers": len(getattr(model.model, "language_model", model.model).layers)}
    ck = args.workdir / args.arm / "model.safetensors"
    src_st = sorted(source_snapshot(arms).glob("*.safetensors"))
    R["size"]["safetensors_bytes"] = ck.stat().st_size if ck.exists() else sum(p.stat().st_size for p in src_st)

    out = args.model_dir / "results" / "probe" / f"{args.arm}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(R, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"arm": args.arm, **R["repetition"], **{k: v for k, v in R["efficiency"].items()
                                                             if not k.endswith("_s")}, **R["size"]}))
    del model
    if (args.workdir / args.arm).exists():
        shutil.rmtree(args.workdir / args.arm)


if __name__ == "__main__":
    main()
