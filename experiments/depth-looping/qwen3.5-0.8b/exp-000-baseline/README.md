# exp-000-baseline

## Status
done

## Goal
Measure the untouched Qwen3.5-0.8B (arm E0) under `configs/evaluation/depth-looping-v1.yaml`, so every
looped arm has a paired, identical-item comparison.

## Hypothesis
None (baseline). No training, no modification.

## Base Model
Qwen/Qwen3.5-0.8B @ `2fc06364715b967f1860aea9cf38778875588b17` (post-trained hybrid checkpoint, loaded text-only
as `Qwen3_5ForCausalLM`).

## Evaluation
depth-looping-v1: three loglikelihood tasks 0-shot (ARC-E, ARC-C, HellaSwag), WikiText-2 test perplexity, IFEval,
repetition probe, prefill/decode throughput, peak memory, size. Per-item outputs are logged for paired tests.

## Results
Run 2026-12-05 on a Vast RTX 4090: fp32, lm-eval 0.4.11, MC batch 32, wikitext batch 2, IFEval batch 64, seed 1234. Raw logs in `llm-artifacts/depth-looping/pod-run-20261205/` (outside the repo). Full paired tables are in `../results/analysis/report.md`, per-item records in `../results/eval/`.

| Task | E0 |
|---|---:|
| ARC-Easy acc_norm (0-shot) | 61.57 |
| ARC-Challenge acc_norm (0-shot) | 37.54 |
| HellaSwag acc_norm (0-shot) | 49.62 |
| WikiText-2 test word perplexity | 22.396 |
| IFEval prompt-level strict (chat, thinking off) | 53.60 |
| Repetition probe: mean rep-4 / loop fraction | 0.052 / 0.00 |
| fp32 HF batch-1 prefill / decode tok/s | 6997 / 37.7 |

A separate CPU-vs-GPU precision parity check was not run. All arms used identical fp32 GPU settings, and on Qwen3
the same harness reproduced the published fp32 numbers exactly.
