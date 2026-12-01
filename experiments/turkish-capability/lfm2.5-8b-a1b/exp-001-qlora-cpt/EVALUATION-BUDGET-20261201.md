# Owner-requested evaluation time budget

On2026-12-01, after the full CPT finished, the owner allowed two more hours and
requested a comparison to the published LFM3 CPT model card. The earlier
45–65-minute evaluation estimate was wrong: candidate generations frequently
reach4096 new tokens, about36 seconds/request, unlike the much shorter baseline.
This is a measured behavior regression, not evidence of a stalled GPU.

## Revised scope

- Preserve the completed CPT adapter, final resumable checkpoint and training receipts.
- Interrupt the candidate CETVEL500 process, retaining all complete outputs and
  its original source snapshot. Mark its manifest interrupted rather than complete.
- Use the exact100 IDs in the historical `cpt-eval-fast100-v02.json`:20/task,
  identical to the LFM3 model card's matched100 screen. Selection predates this run.
- Recompute held-out Wiki100/Web100 NLL and grammar1600 first. Persist each
  result before generation, so the primary CPT measurements survive interruption.
- Reuse complete candidate500 rows only if row fields and original-index seed
  match. Reuse the corresponding untouched NF4 baseline rows. Generate the
  missing screen rows and writing40 with unchanged settings and original seeds.
- Produce task-separated before/after metrics, termination counts, a blind
  writing sheet and the contextual LFM3 comparison. Retain truncations in scoring.

The new runner is `scripts/evaluation/run_lfm25_screen100.py`. It does not alter
training, the adapter, the frozen corpus, generation limits or sampling settings.
Its new source snapshot/provenance distinguish it from the original evaluation.
The source bundle used to train remains in the training run snapshot; do not
claim the revised evaluator was the original training bundle.

## Comparison limits

LFM2.5 before/after remains matched NF4, temperature0.2, top_k80, top_p1,
repetition_penalty1.05, max_new_tokens4096 and native template. The100 rows keep
their original500-index seeds to permit exact saved-output reuse. This differs
from the old LFM3 screening's generation order/seed mapping.

The published LFM3 table uses BF16 vLLM, temperature0.1/top_k50/rp1.1,
thinking disabled, batch4, a loop guard and a per-request timeout. Its raw
generation scores provide context; they are not a controlled cross-model ranking.
The owner-selected LFM2.5 preset is retained instead of silently changing it.
Grammar uses the same1600 pairs and likelihood policy. Report final level and
percentage-point gain separately. Raw per-token NLL across different model
tokenizers is not a common ranking scale; within-model relative NLL reductions
also have different starting points and confounded training recipes.

No human naturalness grade, statistical significance, full candidate500 result,
controlled model-size/MoE ablation or general assistant improvement is claimed.
Three CPU controls check seed identity, generation-free saved-row reuse and
rejection of differing screening cohorts;
the original seven CPU data/label controls also pass.

## Supplemental probe encoding issue

Review found mojibake in the two Turkish strings in config's five ad-hoc
`chat_probes`. Those two probes are unsuitable for Turkish quality conclusions.
They are separate from the hash-verified CETVEL500/100 and writing40 packets,
which supply the report's generation evidence. Preserve the frozen historical
config and outputs; the budgeted runner uses the clean benchmark/writing packets
and does not rerun those ad-hoc probes. Correct and version the strings before
any future use of that supplemental probe list.
