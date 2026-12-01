# LFM2.5-8B-A1B Turkish MoE QLoRA CPT

Owner goal (2026-12-01): gain practical experience with a larger MoE and QLoRA
using raw-text CPT on the **instructed/reasoning-tuned** checkpoint, not Base.
Measure Turkish adaptation, but this is primarily a method-learning experiment.

- `exp-000-baseline`: untouched checkpoint under the matched NF4 load.
- `exp-001-qlora-cpt`: nominal 100M new-tokenizer raw tokens, fresh QLoRA adapter.

The corpus is rebuilt and reviewed. CPU controls, CUDA smoke, tiny-overfit,
throughput and full baseline checks passed. Full CPT launched 2026-12-01
14:30 UTC; post-training evaluation and comparison follow successful training.
