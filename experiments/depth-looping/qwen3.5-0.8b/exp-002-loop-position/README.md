# exp-002-loop-position

## Status
done

## Goal
Find out whether the effect of damped looping depends on window depth.

## Hypothesis
If depth looping helps, the gain depends on window position. The paper's sub-1B depth-fraction band is
0.25–0.56. Depth spans `start/24 – (end+1)/24`: 4–7 = 0.17–0.33, 8–11 = 0.33–0.50 (inside the band),
12–15 = 0.50–0.67, 16–19 = 0.67–0.83 (outside). Expect E2 >= E3, E4 > E5, with the late window regressing most.
Falsified if E5 >= E2 on the primary macro-average.

## Parent Experiment
exp-001-damped-loop (E2 is the position reference).

## What Changed
Window: 8–11 → {4–7, 12–15, 16–19}. Unchanged: passes 2, α 0.5, branch mode, evaluation-v1, base revision.
All windows are aligned to the 4-layer DeltaNet/attention period (each ends on a full-attention layer).

## Evaluation
depth-looping-v1, paired against E0 (Holm across tasks) and descriptively against E2.

## Results
Run 2026-12-05 on a Vast RTX 4090: fp32, lm-eval 0.4.11, MC batch 32, wikitext batch 2, IFEval batch 64, seed 1234. Raw logs in `llm-artifacts/depth-looping/pod-run-20261205/` (outside the repo). Full paired tables are in `../results/analysis/report.md`, per-item records in `../results/eval/`.

| Arm | Window | macro Δ pp [CI] | ARC-E Δ pp | ARC-C Δ pp | HellaSwag Δ pp | PPL Δ% |
|---|---|---:|---:|---:|---:|---:|
| E3 | 4–7 | −0.40 [−1.03, +0.23] | +0.93 | −1.37 | −0.75* | +4.77 |
| E2 | 8–11 | +0.30 [−0.22, +0.83] | +1.09 | −0.09 | −0.11 | +1.28 |
| E4 | 12–15 | −0.24 [−0.82, +0.35] | +1.35* | −1.71* | −0.36 | +4.35 |
| E5 | 16–19 | −0.85 [−1.43, −0.27] | −0.84 | −1.19 | −0.52* | +4.75 |

\* = Holm p < 0.05 vs E0.

Not falsified: E5 (−0.85) < E2 (+0.30), and the predicted order E2 ≥ E3 and E4 > E5 holds. But no window beats
E0 on the macro. Outside 8–11, perplexity worsens 4–5%, and the late window hurts most.

## Conclusion
Position matters, but only in how much looping hurts. The paper's depth band (8–11) is the least harmful window,
not a helpful one.
