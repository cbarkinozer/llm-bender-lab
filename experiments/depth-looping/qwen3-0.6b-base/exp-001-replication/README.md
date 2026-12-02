# exp-001-replication

## Status
planned. R1 and R3 validated; benchmarks need a GPU.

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
Not run.

## Next Step
Validate R2, R4, R5, R6 on the GPU host, then run R0 first and check the replication criterion.
