# exp-002-loop-position

## Status
planned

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
Not run.

## Next Step
Start after exp-001 completes. Build one arm at a time.
