# exp-001-damped-loop

## Status
done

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
Run 2026-12-05 on a Vast RTX 4090: fp32, lm-eval 0.4.11, MC batch 32, wikitext batch 2, IFEval batch 64, seed 1234. Raw logs in `llm-artifacts/depth-looping/pod-run-20261205/` (outside the repo). Full paired tables are in `../results/analysis/report.md`, per-item records in `../results/eval/`. All arms pass validation (`../results/validation/`).
E2s was built after the fp32 fix for α = 0.75 (see `../../qwen3-0.6b-base/README.md`).

| Arm | ARC-E Δ pp [CI] | ARC-C Δ pp | HellaSwag Δ pp | macro Δ pp [CI] | PPL Δ% | IFEval strict Δ pp [CI] | decode rel |
|---|---:|---:|---:|---:|---:|---:|---:|
| E1 naive | −3.49* | −3.41* | +0.37 | −2.18 [−2.89, −1.48] | +7.99 | – | 0.87 |
| **E2 headline** | +1.09 (p_holm 0.077) | −0.09 | −0.11 | +0.30 [−0.22, +0.83] | +1.28 | **−8.87** [−12.75, −4.99] | 0.83 |
| E2w window | +0.67 | −0.68 | +0.11 | +0.03 [−0.40, +0.45] | −0.30 | – | – |
| E2L layer, window | +1.52* | +0.09 | −0.06 | +0.51 [+0.09, +0.93] | +0.29 | **−7.76** [−11.83, −3.88] | 0.86 |
| E2s shrink only | +1.77* | −0.17 | −0.64* | +0.32 [−0.14, +0.77] | +0.61 | – | – |

Base E0: ARC-E 61.57, ARC-C 37.54, HellaSwag 49.62 (acc_norm), PPL 22.396, IFEval strict 53.60. * = Holm p < 0.05.
Repetition: no degenerate loops in any arm (loop fraction 0.00), rep-4 0.052 → 0.063–0.075.

- **H1: rejected.** The E2 macro CI includes 0, no task is Holm-significant, and IFEval drops 8.87 pp (guard: 2 pp).
- **H2: supported.** E1 (no damping) is clearly worse than E2: macro −2.18, perplexity +8%.
- Shrinkage alone (E2s) gives the largest ARC-E gain. Same pattern as Qwen3 R5.
- The best supplementary arm, E2L, has a small positive macro (+0.51, CI excludes 0) but still loses 7.8 pp on IFEval.

## Conclusion
Training-free damped looping does not improve Qwen3.5-0.8B. The 0-shot macro is flat. The only consistent gain
(ARC-E, about +1 to +1.8 pp) is reproduced by shrinking the branches without looping. The looped chat model also
follows instructions clearly worse. The Qwen3 replication shows the same mechanism, so on this post-trained hybrid
the LFM3-style gain does not transfer.

## Next Step
No further arms planned. The E2 checkpoint can be shared as a documented negative result (exportable, stock
loaders). GGUF conversion is no longer a priority.
