# exp-000-baseline

## Status
done

## Goal
Measure untouched Qwen3-0.6B-Base (arm R0) under depth-looping-v1, and confirm that our harness reproduces the
published baseline (ARC-Easy acc_norm 57.9–58.0, acc ~65.3–65.5, 0-shot) before reading any looped arm.

## Hypothesis
None (baseline). If R0 misses the published baseline by more than 1 pp, stop and diagnose the harness.

## Base Model
Qwen/Qwen3-0.6B-Base @ `da87bfb608c14b7cf20ba1ce41287e8de496c0cd`.

## Results
Replication gate passed (Vast RTX 4090, fp32, lm-eval 0.4.11, batch 16, 2026-12-02): R0 ARC-Easy 0-shot
acc **65.32**, acc_norm **57.95** (n = 2376). These match loop-lab's fp32 baseline exactly and are within 0.2 pp
of the original post. The full 0-shot suite was interrupted when the pod was released; raw logs and partial
outputs are archived outside the repo (`llm-artifacts/depth-looping/pod-run-20261202/`).

Full suite (2026-12-05, batch 32; the gate re-ran at batch 32 with identical numbers): ARC-E acc_norm 57.95,
ARC-C acc_norm 38.14, HellaSwag acc_norm 53.75, WikiText-2 test word perplexity 18.644.
Run 2026-12-05 on a Vast RTX 4090: fp32, lm-eval 0.4.11, MC batch 32, wikitext batch 2, IFEval batch 64, seed 1234. Raw logs in `llm-artifacts/depth-looping/pod-run-20261205/` (outside the repo). Full paired tables are in `../results/analysis/report.md`, per-item records in `../results/eval/`.
