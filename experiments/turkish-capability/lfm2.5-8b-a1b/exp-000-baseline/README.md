# exp-000-baseline

Status: complete; baseline run-03 passed on 2026-12-01. Untouched instructed/reasoning-tuned
`LiquidAI/LFM2.5-8B-A1B`, commit `dd83f5cb02aa2938b66bba9a9998d38d0517c1f3`,
under the same NF4 expert load as exp-001. No training occurs here.

`config.yaml` is a complete baseline snapshot. Execute exp-001's `--mode baseline`
with its canonical config; receipts/raw outputs live in its ignored
`results-local/baseline/run-03/`. Training gates bind that exact receipt identity.

Evaluate CETVEL500, cleaned TurBLiMP1600, the same40 Turkish writing prompts,
separate held-out Wikipedia/FineWeb raw NLL, and five instruction probes.
Generated answers sample at temperature0.2, top_k80, repetition_penalty1.05,
top_p1.0, native EOS and max4096 new tokens. Use the same conditions after CPT.
Likelihood tests do not sample. Retain reasoning/final answers and truncation
counts separately. See exp-001's README for blind-review and comparison commands.

Historical LFM3 scores cannot substitute for this model's untouched baseline.
The existing CETVEL cohort is previously inspected development/comparison data;
TurBLiMP is a cleaned subset. No official or pristine-benchmark claim is made.

Recorded scores are in `baseline-results.json`. These describe this NF4 execution
and prompt cohort only. A small inspection of baseline answers found weak Turkish
morphology, mixed English, overlong QA responses and factual mistakes. Constraint
pass rates do not establish naturalness or factual accuracy. GEC exact match can
miss valid alternatives; it also requires manual error analysis.
