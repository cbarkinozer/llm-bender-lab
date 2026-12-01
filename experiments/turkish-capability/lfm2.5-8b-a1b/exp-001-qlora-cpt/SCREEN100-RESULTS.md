# LFM2.5 100M CPT: comparison with LFM3

Completed the historical100-question screen, grammar1600, held-out Wikipedia/web100 each and writing40.

| Model | Wiki NLL before → after | Web NLL before → after | Grammar before → after | Grammar gain |
|---|---|---|---|---|
| LFM3-1.7B BF16 LoRA | 3.2619 → 2.3366 | 3.8894 → 2.6178 | 71.75% → 86.81% | +15.06 pp |
| LFM2.5-8B-A1B NF4 QLoRA | 6.8794 → 2.3584 | 7.5186 → 2.6825 | 64.12% → 82.38% | +18.25 pp |

LFM3-1.7B BF16 LoRA: within-model NLL reductions are 28.37% on Wikipedia and 32.69% on web text.
LFM2.5-8B-A1B NF4 QLoRA: within-model NLL reductions are 65.72% on Wikipedia and 64.32% on web text.

| Model | TQuAD F1 | XQuAD F1 | Translation chrF | Summary ROUGE-L | EOS /100 |
|---|---|---|---|---|---|
| LFM3 starting | 0.1306 | 0.0891 | 32.27 | 0.1431 | 100 |
| LFM3 100M CPT | 0.0053 | 0.0034 | 2.69 | 0.0131 | 26 |
| LFM2.5 starting | 0.2048 | 0.1642 | 33.51 | 0.0986 | 100 |
| LFM2.5 100M CPT | 0.0070 | 0.0001 | 0.97 | 0.0092 | 18 |

The before/after comparison within each model is the primary evidence. The cross-model generation columns use different inference protocols; they do not establish a controlled winner.

GECTurk exact match, termination details, writing constraints, source hashes and settings are in `screen100-results.json`. All incomplete outputs remain in scoring.

## Findings

On the matched grammar subset, LFM2.5 gains 18.25 percentage points versus LFM3's 15.06. Its final accuracy is 82.38% versus LFM3's 86.81%. A larger gain from a lower starting point does not mean a higher final level.

For this LFM2.5 recipe, 4/4 QA/translation/summary overlap metrics decrease after CPT. Normal EOS termination changes from 100/100 to 18/100. See `MANUAL-GENERATION-REVIEW.md` for task drift and repetitive prose examples; automatic writing constraints are separate from naturalness.

The practical MoE/NF4 QLoRA training objective was completed on one 24GB RTX 4090. The language-modeling gains are research evidence for possible subsequent instruction tuning, not evidence that an untested recovery stage will succeed.

## Interpretation limits

- Same historical stratified100 IDs, 20/task; same 1600 grammar pairs and held-out source documents.
- LFM2.5 before/after uses identical NF4 loading, native template, temperature0.2/top_k80/top_p1/repetition_penalty1.05/max_new4096; original500-index seeds retained.
- LFM3 uses published BF16 vLLM settings: temperature0.1/top_k50/repetition_penalty1.1, thinking disabled, batch4, exact-loop guard and request timeout. Cross-model generation is contextual, not a controlled ranking.
- Do not rank models by raw token NLL across tokenizers. Relative within-model changes have different starting points and are not causal size/MoE comparisons.
- LFM2.5 is a fresh single100M QLoRA run; LFM3 is a cumulative10M→50M→100M LoRA trajectory with phase-specific schedules/optimizers. Rank, learning rate, precision and corpus filtering also differ.
- Single seed; previously inspected development cohort. No statistical significance or pooled Turkish-ability score.
- Full candidate CETVEL500 was interrupted for the owner time budget; partial outputs retained. The100 screen reuses identical completed rows, without selecting by observed score.
- Writing constraints are automatic checks, not a human naturalness rating. Blind writing sheet is retained separately.

LFM3 reference: https://huggingface.co/cbarkinozer/LFM3-1.7B-Turkish-CPT
