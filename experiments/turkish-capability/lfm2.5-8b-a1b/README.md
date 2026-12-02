# LFM2.5-8B-A1B Turkish MoE QLoRA CPT

Owner goal (2026-12-01): gain practical experience with a larger MoE and QLoRA
using raw-text CPT on the **instructed/reasoning-tuned** checkpoint, not Base.
Measure Turkish adaptation, but this is primarily a method-learning experiment.

- `exp-000-baseline`: untouched checkpoint under the matched NF4 load.
- `exp-001-qlora-cpt`: nominal 100M new-tokenizer raw tokens, fresh QLoRA adapter.
- `exp-002-cpt-sft`: prepared SFT on the final 2,624-row LFM3 pack, continuing
  the CPT adapter; BF16 LoRA memory probe then NF4 fallback, awaiting GPU address.

The corpus is rebuilt and reviewed. CPU controls, CUDA smoke, tiny-overfit,
throughput and full baseline checks passed. Full CPT completed successfully on
2026-12-01:3,055 updates in196.16 minutes. The owner-budgeted post-training
evaluation uses the historical LFM3 stratified100, grammar1600 and held-out
Wiki/Web cohorts; the interrupted candidate500 outputs remain preserved.
Evaluation completed at23:11 Istanbul. Grammar improves64.13%→82.38%, while
task following and generation termination deteriorate severely. See
[the completed comparison](exp-001-qlora-cpt/SCREEN100-RESULTS.md).
