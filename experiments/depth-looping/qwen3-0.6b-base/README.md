# depth-looping / qwen3-0.6b-base

Replication control for `../qwen3.5-0.8b`. Training-free damped looping has published, independently reproduced
numbers on this model. Reproducing them with our code checks the whole pipeline (surgery, wrappers, harness,
scoring) before we read anything into the Qwen3.5 results. The controls then test *why* the published gain appears.

## Published target (all Qwen3-0.6B-Base, layers 12–15, K = 2, layer mode, `x ← x + 0.5(L(x) − x)`)

| Source | ARC-E acc_norm base → loop | Other |
|---|---|---|
| Burtenshaw (post + write-up) | 58.00 → 61.15 | ARC-E acc 65.49 base |
| loop-lab (fp32, GTX 1660 Ti) | 57.95, +3.07 [+2.19, +3.96] | 87 fixed / 43 broken; ARC-C acc_norm +0.34 (n.s.) |
| arc-loops (bf16, H100) | 57.9 → 61.2 (+3.3) | ARC-C +0.3, PIQA +0.1, HellaSwag −0.2 (n.s.); block mode ARC-E +3.1, HellaSwag −0.7 |
| Paper (Chen et al. 2026) | 16-task macro 47.87 → 48.43 | heavy-ball variant; [8–11] overfit its screen (+1.33) and lost on MMLU (−1.21) |

loop-lab's controls are the reason this directory exists:
- Shrinking layers 12–15's updates **without looping** already gains (×0.7: +1.32 pooled ARC).
- The loop beats ×0.75 only narrowly (p = 0.04 on ARC-E).
- Under letter-format scoring the loop's gain vanishes (+0.20, CI includes 0).
- WikiText-2 perplexity gets slightly worse (21.11 → 21.21).

So the published effect may be partly calibration or shrinkage rather than extra depth. Sources were read from the
repos' READMEs on 2026-12-02; their code was not reachable at the time.

## Model

Qwen/Qwen3-0.6B-Base @ `da87bfb608c14b7cf20ba1ce41287e8de496c0cd`. 28 dense layers, pre-norm, plain RMSNorm gain
`w·x̂`, bias-free `o_proj` / `down_proj` (checked fail-loud), tied embeddings. The base checkpoint is used
because every published number is on Base.

## Arms (`arms.yaml`, fixed 2026-12-02 before any benchmark result)

| Arm | Passes | α | Damping | Order | Role |
|---|---:|---:|---|---|---|
| R0 | 1 | 1.0 | – | – | original model |
| R1 | 2 | 0.5 | window | layer | **published recipe** (replication target) |
| R2 | 2 | 0.5 | window | block | paper block mode (arc-loops: ARC-E +3.1) |
| R3 | 2 | 0.5 | branch | block | exportable form = Qwen3.5 E2 analogue |
| R4 | 2 | 0.5 | branch | layer | exportable layer mode |
| R5 | 1 | 0.75 | branch | – | shrinkage control, no extra depth |
| R6 | 2 | 1.0 | branch | block | naive loop |

All arms use window 12–15. Questions answered by the comparisons:
- R1 vs R0: does the replication succeed?
- R3/R4 vs R1: does the exportable form keep the gain?
- R1 vs R5: is it depth or shrinkage?
- R6: what does looping without damping do?

## Validation status

| Arm | Result |
|---|---|
All six arms pass (`results/validation/`). R1–R4 and R6 match the runtime reference exactly (Δ = 0.0).
R5 first failed (Δ = 0.041): α = 0.75 is not exact in bf16, so the stored scaled weights were rounded.
`looping.py` now stores such tensors in fp32. After that R5 passes (Δ = 6e-5) and its GPU results were re-run.
The rounded-weight R5 results are kept outside the repo (`pod-run-20261205/superseded/`).

## Evaluation

`configs/evaluation/depth-looping-v1.yaml`, same as Qwen3.5 except no IFEval or chat probes (base model).
The primary replication metric is ARC-Easy acc_norm, 0-shot, all 2376 test items, lm-eval ARC prompt, paired vs R0.

## Experiment registry

| ID | Status | Main change | Notes |
|---|---|---|---|
| exp-000-baseline | done | R0 | ARC-E acc_norm 57.95, matches published fp32 |
| exp-001-replication | done | R1–R6 | replication holds; the gain is mostly shrinkage, not depth |
