# exp-000-baseline

## Status
planned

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
Not run. Smoke-scale WikiText-2 *validation* perplexity for E0 is in `../results/smoke.json` (not a benchmark).

## Next Step
Pin the harness revision, run the precision parity check, freeze depth-looping-v1, then run E0.
