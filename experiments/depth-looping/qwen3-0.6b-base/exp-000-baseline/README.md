# exp-000-baseline

## Status
planned

## Goal
Measure untouched Qwen3-0.6B-Base (arm R0) under depth-looping-v1, and confirm that our harness reproduces the
published baseline (ARC-Easy acc_norm 57.9–58.0, acc ~65.3–65.5, 0-shot) before reading any looped arm.

## Hypothesis
None (baseline). If R0 misses the published baseline by more than 1 pp, stop and diagnose the harness.

## Base Model
Qwen/Qwen3-0.6B-Base @ `da87bfb608c14b7cf20ba1ce41287e8de496c0cd`.

## Results
Not run. A partial probe (200 ARC-E items, GPU fp32, interrupted) is not a result and was not committed.
