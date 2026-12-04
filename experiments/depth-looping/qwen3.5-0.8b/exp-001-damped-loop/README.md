# exp-001-damped-loop

## Status
running: prototype validated, smoke test done, full evaluation (depth-looping-v1) not started.

## Goal
Find out whether re-running layers 8–11 a second time, with damped residual steps and no training, improves
Qwen3.5-0.8B over the untouched model, and whether damping is what makes it safe.

## Hypothesis
H1: E2 (8–11 ×2, α = 0.5) beats E0 on the 0-shot loglikelihood macro-average (ARC-E, ARC-C, HellaSwag; trimmed
from six tasks on 2026-12-04, before any result), without an IFEval drop greater
than 2 pp. H2: E1 (no damping) is worse than E2. Falsified if E2 − E0 <= 0 on the macro-average, or if the
Holm-corrected per-task tests show no positive task.
Prior evidence is weak: LFM3-1.7B *base* gained, and the paper's Qwen3 gains are +0.3 to +0.6 pp. This model is a
post-trained hybrid, which neither source tested.

## Parent Experiment
exp-000-baseline (E0).

## What Changed
Changed: 24 → 28 layers. Layers 8–11 run twice, and their branch outputs are scaled by α on both passes
(E1 α = 1, E2 α = 0.5). Supplementary E2w uses window-level damping (paper Eq. 10), runtime-only.
Unchanged: every weight value except the 16 scaled branch-output matrices, tokenizer, chat template,
evaluation protocol, base revision.

## Base Model
Qwen/Qwen3.5-0.8B @ `2fc06364715b967f1860aea9cf38778875588b17`. E2 checkpoint: 835.4M text params (+4 layers),
1.91 GB safetensors (bf16, including the vision tower and MTP head).

## Validation (`../results/validation-E2.json`, CPU fp32, all 16 hard checks pass)

| Check | Result |
|---|---|
| source snapshot SHA-256 unchanged (before/after build and validation) | pass |
| identity spec rebuilds the original state dict bit-exactly | pass |
| built tensors == expected copies × scale, bit-exact, dtypes kept (F32 `A_log`, gated norm) | pass |
| α = 0.5 lossless in bf16 (`2·W_damped == W`) | pass |
| no shared tensor storage; 16 scaled tensors (2 per layer × 4 × 2 passes) | pass |
| config `layer_types` / `num_hidden_layers`; loaded `layer_idx` 0..27 unique | pass |
| disabling (passes 1, α 1) reproduces baseline logits | max abs Δ = 0.0 |
| exported checkpoint vs independent runtime reference (shared modules + output hooks) | max abs Δ = 0.0 |
| cached vs uncached greedy decode (4 prompts × 32 tokens) | tokens identical |
| cached-step vs full-forward logits | 3.8e-5 (baseline's own gap 2.8e-5) |
| window == branch mode at α = 1 | 3.1e-5 |
| window vs branch at α = 0.5 (observation) | up to 2.86 logits: different models |
| hybrid pattern still matches `full_attention_interval = 4` (llama.cpp fallback) | yes |

## Smoke test (`../results/smoke.json`, not a benchmark)
WikiText-2 **validation**, first 8192 tokens, 4 × 2048 chunks. 4 chat prompts, greedy, 80 tokens, uncached.

| Arm | PPL | Δ vs E0 | mean rep-4 |
|---|---:|---:|---:|
| E0 | 12.128 | – | 0.003 |
| E1 (naive) | 13.802 | +13.8% | 0.000 |
| E2 (branch α 0.5) | 12.252 | +1.0% | 0.016 |
| E2w (window α 0.5) | 12.131 | +0.02% | 0.016 |

All arms gave coherent output with no degenerate loops (the rep-4 of 0.065 comes from one LaTeX derivation
cut off at 80 tokens). Every arm, the baseline included, got the "primes > 20" prompt wrong. E1 answered the
speed question "10 km/h" (correct: 80). These are single items and anecdotal only.

Smoke reading: unlike the LFM3 base-model report (−4.5% PPL), damped looping does **not** lower perplexity
here. Branch damping is slightly worse and window damping is neutral, while naive looping clearly hurts. With 8k
tokens, one split and no CI, this justifies running the full evaluation, but it does not count as a result.
Note that perplexity on a chat-tuned model is a weak proxy for the task accuracies.

## Evaluation
depth-looping-v1 (`configs/evaluation/depth-looping-v1.yaml`), paired with E0 on identical items.

## Results
Pending.

## Conclusion
Pending.

## Next Step
1. Pin the lm-eval revision, confirm it loads Qwen3.5 under transformers 5.25.0, and run the precision parity check.
2. Run E0 (exp-000), then E2, then E1, deleting each checkpoint after evaluation. E2w needs a small lm-eval
   wrapper around `runtime_loop`, and only for loglikelihood tasks (it is uncached).
3. GGUF: convert E2 with llama.cpp `convert_hf_to_gguf.py` at a pinned commit, check `block_count` (28 + MTP)
   and the recurrent-layer pattern, then compare llama.cpp logits and perplexity against HF.
