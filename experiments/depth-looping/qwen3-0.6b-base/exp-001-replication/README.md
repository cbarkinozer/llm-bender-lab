# exp-001-replication

## Status
done

## Goal
Reproduce the published training-free looping gain on Qwen3-0.6B-Base with our code, then test what drives it.

## Hypothesis
H1 (replication): R1 improves ARC-Easy acc_norm over R0 by roughly 3 pp (published +3.07 to +3.3, CI excludes 0).
H2 (depth vs shrinkage): R1 beats R5 (shrink only) on ARC-Easy acc_norm. Falsified if R1 − R5 <= 0.
H3 (form): the exportable forms R3/R4 keep at least half of R1's ARC-E gain. Informs whether Qwen3.5 E2 is a fair
test of the published recipe.
Secondary: report all depth-looping-v1 tasks for every arm; expect no clear gains outside ARC-E (published).

## Parent Experiment
exp-000-baseline (R0).

## What Changed
Window 12–15, per arm: passes, α, damping form (branch/window), order (block/layer). See `../arms.yaml`.
Unchanged: weights outside the window, tokenizer, evaluation protocol, base revision.

## Results
Run 2026-12-05 on a Vast RTX 4090: fp32, lm-eval 0.4.11, MC batch 32, wikitext batch 2, IFEval batch 64, seed 1234. Raw logs in `llm-artifacts/depth-looping/pod-run-20261205/` (outside the repo). Full paired tables are in `../results/analysis/report.md`, per-item records in `../results/eval/`.

| Arm | ARC-E Δ pp [CI] | ARC-C Δ pp | HellaSwag Δ pp | macro Δ pp [CI] | WikiText PPL Δ% |
|---|---:|---:|---:|---:|---:|
| R1 published recipe | **+3.07** [+2.19, +4.00] | +0.34 | −0.18 | +1.08 [+0.54, +1.62] | +0.81 |
| R2 block, window | +2.82 | −0.34 | −0.70* | +0.59 | +0.57 |
| R3 block, branch | **+8.71** [+7.24, +10.19] | +1.28 | −1.69* | +2.77 [+1.96, +3.58] | +2.87 |
| R4 layer, branch | +4.12 | +0.94 | −0.59* | +1.49 | +1.63 |
| R5 shrink only (×0.75) | **+4.08** [+2.95, +5.18] | +1.02 | −1.19* | +1.30 [+0.65, +1.93] | +1.75 |
| R6 naive loop | +2.23 | −0.51 | −0.80* | +0.31 | +8.26 |

R0: ARC-E 57.95, ARC-C 38.14, HellaSwag 53.75 (acc_norm), PPL 18.644. * = Holm p < 0.05 (ARC-E is p_holm < 0.001
for every arm; ARC-C is n.s. for every arm).

- **H1 (replication): supported.** R1 gives ARC-E 61.03 (+3.07), against the published 61.15–61.2. The CI excludes 0.
- **H2 (depth beats shrinkage): falsified.** R5 (one pass, branch outputs ×0.75, no extra depth) reaches 62.04,
  above R1 (61.03). R1 − R5 = −1.01 pp, descriptive (no direct R1-vs-R5 paired test was run).
- **H3 (exportable form keeps the gain): supported.** R3 +8.71 and R4 +4.12, both above R1.
- **Secondary:** no arm gains on ARC-C. HellaSwag drops for every arm except R1 (n.s.). Perplexity worsens for every arm.
- **Repetition (base model, greedy):** R1 cuts repetition sharply (rep-4 0.453 → 0.248, loop fraction 0.31 → 0.06).
  R3: 0.327 / 0.25. Decode is 8–12% slower (fp32, HF, batch 1).

## Conclusion
The published ARC-E gain reproduces exactly. However, it does not need extra depth: shrinking the window's residual
updates alone gives at least as much. The gain is also confined to ARC-E, and costs a little on HellaSwag and
perplexity. That fits loop-lab's suspicion: this looks like calibration or shrinkage, not added reasoning depth.

## Next Step
Optional: a direct paired R1-vs-R5 test, and a shrinkage sweep (α 0.6–0.9, one pass) to see where the ARC-E gain peaks.
