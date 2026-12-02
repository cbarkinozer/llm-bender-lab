"""Correctness checks for one arm (CPU, fp32, deterministic). Builds the arm's checkpoint into --workdir.

  python validate_looped.py --model-dir ../qwen3.5-0.8b --arm E2 --workdir D:/tmp/looping
Exits non-zero if any hard check fails. Soft observations are recorded, not asserted.
Writes <model-dir>/results/validation/<arm>.json.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

import torch
from safetensors.torch import load_file
from transformers import AutoModelForCausalLM, AutoTokenizer

from build_looped import load_arm_model, load_arms, load_source, snapshot_hashes, source_snapshot
from looping import LoopSpec, arch_of, build_state_dict, runtime_loop, spec_from, text_model_of

PROMPTS = [
    "The capital of France is",
    "Question: Which gas do plants absorb from the air during photosynthesis?\nAnswer:",
    "def fibonacci(n):\n    \"\"\"Return the n-th Fibonacci number.\"\"\"\n",
    "In 1905 Albert Einstein published four papers that changed physics. The first of them explained",
]
GEN_TOKENS = 32
CACHE_ABS_TOL = 2e-3  # Qwen3.5: chunked (prefill) vs recurrent (decode) delta-rule kernels differ numerically


def logits(model, ids):
    with torch.no_grad():
        return model(input_ids=ids, use_cache=False).logits.float()


def maxdiff(a, b) -> float:
    return (a - b).abs().max().item()


def _cache_of(o):
    return o.cache if getattr(o, "cache", None) is not None else o.past_key_values


def cache_check(model, tok) -> dict:
    """Greedy decode with cache vs without; teacher-forced gap between cached step logits and a full forward."""
    out = {"token_match": True, "max_abs_logit_gap": 0.0}
    for p in PROMPTS:
        ids = tok(p, return_tensors="pt").input_ids
        with torch.no_grad():
            g_c = model.generate(ids, max_new_tokens=GEN_TOKENS, do_sample=False, use_cache=True)
            g_n = model.generate(ids, max_new_tokens=GEN_TOKENS, do_sample=False, use_cache=False)
            out["token_match"] &= bool(torch.equal(g_c, g_n))
            o = model(input_ids=ids, use_cache=True)
            cache, steps = _cache_of(o), [o.logits[:, -1].float()]
            for t in g_c[0, ids.shape[1]:-1]:
                o = model(input_ids=t.view(1, 1), past_key_values=cache, use_cache=True)
                cache = _cache_of(o)
                steps.append(o.logits[:, -1].float())
            full = logits(model, g_c[:, :-1])[0, ids.shape[1] - 1:]
            out["max_abs_logit_gap"] = max(out["max_abs_logit_gap"], maxdiff(torch.cat(steps), full))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model-dir", required=True, type=Path)
    ap.add_argument("--arm", required=True)
    ap.add_argument("--workdir", required=True, type=Path)
    args = ap.parse_args()

    torch.manual_seed(0)
    torch.use_deterministic_algorithms(True)
    arms = load_arms(args.model_dir)
    spec = spec_from(arms["arms"][args.arm])
    exp = spec.export_spec()
    src = source_snapshot(arms)
    before = snapshot_hashes(src)
    R: dict = {"arm": args.arm, "spec": arms["arms"][args.arm], "checks": {}, "observations": {}}
    C, O = R["checks"], R["observations"]

    model, manifest = load_arm_model(arms, args.arm, args.workdir)
    ckpt = args.workdir / args.arm
    src_cfg, src_t = load_source(src)
    arch = arch_of(src_cfg)
    src_types = arch.layer_types(src_cfg)
    lmap = spec.layer_map(len(src_types))

    # --- tensor-level checks (stored dtype, exact)
    ident, _ = build_state_dict(src_t, LoopSpec(spec.start, spec.end, 1, 1.0), arch, src_types)
    C["identity_build_bitexact"] = ident.keys() == src_t.keys() and all(torch.equal(ident[k], src_t[k]) for k in src_t)
    del ident
    if manifest is not None:
        built = load_file(ckpt / "model.safetensors")
        expect, prov = build_state_dict(src_t, spec, arch, src_types)
        C["built_keys_match_expected"] = built.keys() == expect.keys()
        C["built_tensors_bitexact"] = all(torch.equal(built[k], expect[k]) and built[k].dtype == expect[k].dtype
                                          for k in expect)
        scaled = [r for r in prov if r["scale"] != 1.0]
        C["scaled_tensor_count"] = len(scaled) == (2 * spec.passes * spec.width if exp.damping != 1.0 else 0)
        if exp.damping == 0.5:
            C["damping_lossless"] = all(torch.equal(built[r["key"]].float() * 2, src_t[r["source"]].float())
                                        for r in scaled)
        ptrs = [t.untyped_storage().data_ptr() for t in built.values()]
        C["no_shared_storage"] = len(set(ptrs)) == len(ptrs)
        cfg = arch.text_cfg(json.loads((ckpt / "config.json").read_text(encoding="utf-8")))
        C["config_num_layers"] = cfg["num_hidden_layers"] == len(lmap)
        if "layer_types" in cfg:
            C["config_layer_types"] = cfg["layer_types"] == [src_types[i] for i in lmap]
        O["interval_pattern_consistent"] = manifest["interval_pattern_consistent"]
        del built, expect
    del src_t

    tm = text_model_of(model)
    C["loaded_layer_count"] = len(tm.layers) == len(lmap)
    inner = [getattr(l, "layer", l) for l in tm.layers]
    C["loaded_layer_idx_unique"] = [
        (l.linear_attn if hasattr(l, "linear_attn") else l.self_attn).layer_idx for l in inner
    ] == list(range(len(lmap)))
    C["window_wrappers_installed"] = (sum(hasattr(l, "alpha") for l in tm.layers)
                                      == (len(spec.window_positions()) if spec.mode == "window" and spec.damping != 1
                                          else 0))

    # --- forward checks (fp32 CPU)
    tok = AutoTokenizer.from_pretrained(src)
    base = AutoModelForCausalLM.from_pretrained(src, dtype=torch.float32).eval()
    d_disable = d_ref = d_naive = d_other = d_base = 0.0
    agree = []
    other_mode = "branch" if spec.mode == "window" else "window"
    for p in PROMPTS:
        ids = tok(p, return_tensors="pt").input_ids
        lb = logits(base, ids)
        with runtime_loop(base, LoopSpec(spec.start, spec.end, 1, 1.0)):
            d_disable = max(d_disable, maxdiff(logits(base, ids), lb))
        with runtime_loop(base, spec):
            lr = logits(base, ids)
        ll = logits(model, ids)
        d_ref, d_base = max(d_ref, maxdiff(ll, lr)), max(d_base, maxdiff(ll, lb))
        agree.append((ll.argmax(-1) == lb.argmax(-1)).float().mean().item())
        with runtime_loop(base, LoopSpec(spec.start, spec.end, spec.passes, 1.0, "branch", spec.order)):
            nb = logits(base, ids)
        with runtime_loop(base, LoopSpec(spec.start, spec.end, spec.passes, 1.0, "window", spec.order)):
            d_naive = max(d_naive, maxdiff(logits(base, ids), nb))
        if spec.damping != 1.0:
            with runtime_loop(base, LoopSpec(spec.start, spec.end, spec.passes, spec.damping, other_mode, spec.order)):
                d_other = max(d_other, maxdiff(logits(base, ids), lr))
    C["disabled_reproduces_baseline"] = d_disable == 0.0
    C["loaded_matches_runtime_reference"] = d_ref <= 1e-4
    C["window_equals_branch_when_undamped"] = d_naive <= 1e-4
    O.update(max_abs_disable=d_disable, max_abs_loaded_vs_runtime=d_ref, max_abs_window_vs_branch_naive=d_naive,
             **{f"max_abs_vs_{other_mode}_same_alpha": d_other}, max_abs_vs_base=d_base,
             next_token_argmax_agreement_vs_base=sum(agree) / len(agree))

    cb, cl = cache_check(base, tok), cache_check(model, tok)
    O["cache_base"], O["cache_arm"] = cb, cl
    C["cache_tokens_match"] = cl["token_match"]
    C["cache_logit_gap_within_tol"] = cl["max_abs_logit_gap"] <= max(CACHE_ABS_TOL, 10 * cb["max_abs_logit_gap"])

    del model
    if ckpt.exists():
        shutil.rmtree(ckpt)
    C["source_snapshot_unchanged"] = snapshot_hashes(src) == before
    R["passed"] = all(bool(v) for v in C.values())
    out = args.model_dir / "results" / "validation" / f"{args.arm}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(R, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"arm": args.arm, "passed": R["passed"], "failed": [k for k, v in C.items() if not v],
                      **{k: O[k] for k in ("max_abs_loaded_vs_runtime", "max_abs_vs_base")}}))
    sys.exit(0 if R["passed"] else 1)


if __name__ == "__main__":
    main()
