# exp-004-routed-mix-sft

## Status

`completed`: trained, screened, selected, fully evaluated and published as
[`cbarkinozer/LFM2.5-8B-A1B-Turkish-SFT`](https://huggingface.co/cbarkinozer/LFM2.5-8B-A1B-Turkish-SFT) (2026-12-04).

## Goal

Keep the Turkish gains of the LFM3-target SFT (exp-002 CPT arm) while keeping the skills that the self-distill SFT (exp-003) preserved better.

## Hypothesis

On the 100-item screen, exp002-cpt was ahead on Turkish (Belebele TR, Turkish math, TurBLiMP), and exp-003 kept the original's English and coding skills better (for example HumanEval with thinking off, 74 vs 62).
The Turkish gain likely comes from the LFM3 Turkish rows, and the skill loss from LFM3 targets on English/code rows.
Choosing the target by prompt language should then land near exp002-cpt on Turkish and near exp-003 on skills.
This is untested. Part of the Turkish gain may also come from the LFM3 English rows.

## Parent Experiments

- `exp-002-cpt-sft`, CPT arm: source of the Turkish rows.
- `exp-003-selfdistill-sft`: source of the English rows. Its screen was complete before this experiment was designed.

## What Changed

**Only the training data changed.** Recipe, parent adapter, `paired-card-v01.json`, protocol and evaluation are byte-identical or asserted equal to exp-003.

| | exp-002 CPT arm | exp-003 | exp-004 |
|---|---:|---:|---:|
| rows | 2,624 | 1,831 | 2,418 |
| Turkish rows | 823 (LFM3) | 236 (self-distill) | 823 (LFM3) |
| English rows | 1,801 (LFM3) | 1,595 (self-distill) | 1,595 (self-distill) |
| optimizer updates | 328 | 229 | 303 |
| supervised tokens | 2,714,920 | 935,843 | 1,940,781 |

- 206 English exp-021 prompts have no approved self-distill answer and are dropped.
- The 236 Turkish self-distill answers are not used.
- All 290 tool rows are English self-distill rows, so the data has one tool-call style.

## Base Model

`LiquidAI/LFM2.5-8B-A1B@dd83f5cb02aa2938b66bba9a9998d38d0517c1f3` plus the CPT adapter `cbarkinozer/LFM2.5-8B-A1B-Turkish-CPT@7ee70224…`, as in exp-002 and exp-003.

## Dataset

`scripts/datasets/prepare_lfm25_routed_sft.py` reads both frozen packs, checks their hashes, and routes each exp-021 prompt by language. It reuses the exp-002 converter for the LFM3 rows and the exp-003 converter for the self-distill rows.

- `data-local/routing.jsonl` records the target source of every row.
- Every one of the 2,418 native and tokenized rows (input ids and labels) is identical to the same id in exp-002 or exp-003.
- Token lengths: median 520, P99 5,730, max 7,875 (context 8,192). No truncation.
- No exact-prompt or 13-word overlap with the evaluation packets.
- `sample-review.json` records the AI assistant's read of the rendered examples; this is not a human review.

Known data limitations:

- Two teacher styles coexist, split by prompt language. The LFM3 Turkish math reasoning is mostly English, and 245 Turkish rows have no reasoning block.
- Row count and category mix differ from both parents, so this is not a clean single-variable ablation.

## Training Setup

Same runner and gates as exp-003 (`--exp <this folder> --protocol paired-card-v01 --arm cpt`): smoke, tiny overfit, benchmark and likelihood baseline, then one epoch.

## Evaluation

The same 540-request screen as exp-002 and exp-003, compared with `original`, `exp002-cpt` and `exp003-selfdistill`.
The owner's plan: the arm that looks best on the screen gets the full card evaluation and is the one published.

## Results

GPU run on one RTX 4090 (2026-12-04): all gates passed, 303 updates in 587 s, mean training loss 0.62. The merge passed its FP32
algebra gate and the BF16 export was evaluated with vLLM 0.30.0, batch 32.

**Screen (100 items per cell, 50 for Belebele and TR GSM; tool rows rescored with the dotted-name scorer fix):**

| Benchmark | original | exp002-cpt (LFM3 answers) | exp-003 (self-distill) | exp-004 (routed) |
|---|---:|---:|---:|---:|
| TurBLiMP | 67.6 | 78.4 | 74.6 | 78.4 |
| Belebele TR | 28 | 40 | 24 | 44 |
| math152 TR | 41 | 54 | 49 | 52 |
| TR GSM | 30 | 54 | 40 | 44 |
| Tool TR | 60 | 56 | 76 | 50 |
| Belebele EN | 58 | 60 | 68 | 70 |
| EN GSM | 90 | 94 | 86 | 90 |
| Tool EN | 86 | 90 | 92 | 94 |
| HumanEval on / off | 80 / 74 | 74 / 62 | 78 / 74 | 82 / 66 |
| IFEval on / off | 86 / 74 | 80 / 72 | 80 / 70 | 82 / 68 |

The owner picked exp-004 for the full card: Belebele TR mattered more than Turkish tool calls.

**Full card (`paired-card-v01`, 2,747 generations plus likelihood sets), original vs exp-004:**

| Benchmark | original | exp-004 | change |
|---|---:|---:|---:|
| TurBLiMP (1,600) | 65.9 | 73.0 | +7.1 |
| Belebele TR (900) | 28.9 | 36.8 | +7.9 |
| math152 TR (152 x 4) | 41.4 | 51.8 | +10.4 |
| TR GSM final (100 x 4) | 44.8 | 54.8 | +10.0 |
| Tool TR (80) | 66.3 | 52.5 | -13.8 |
| Belebele EN (900) | 58.8 | 67.1 | +8.3 |
| EN GSM final (100 x 4) | 87.8 | 86.0 | -1.8 |
| Tool EN (80) | 93.8 | 95.0 | +1.2 |
| HumanEval on / off (164) | 82.3 / 72.6 | 75.6 / 65.2 | -6.7 / -7.3 |
| IFEval strict on (270) / off (541) | 87.4 / 73.8 | 84.1 / 69.1 | -3.3 / -4.6 |
| Writing naturalness 1-5 (40) | 1.57 | 2.60 | +1.03 |
| Writing invented words per answer | 9.53 | 2.30 | -7.23 |
| Writing task correctness | 0.19 | 0.40 | +0.21 |

The writing rows are a blind rating by a fresh AI-assistant session that saw only the shuffled A/B sheet; one AI rater, not a human.
Full-card GPU time was 4 h 38 min (batch 32).

## Regressions

- HumanEval -7 points and IFEval -3 to -5 points on the full sets; the 100-item screen hid most of this.
- Turkish tool calls -14 points: the LFM3 Turkish rows contain no tool calls, so the model often answers Turkish tool prompts in prose.
- Turkish math answers are about twice as long (about 2,500 against 1,250 tokens) and 42/608 and 36/400 hit the 8,192-token cap
  unfinished (original: 0 and 3).

## Conclusion

The hypothesis held for Turkish: routing Turkish prompts to the LFM3 targets kept exp002-cpt's Turkish gains (best Belebele TR of the
three arms) and English self-distill targets gave the best Belebele EN. It held only partly for skills: coding and instruction following
still dropped on the full sets. Pure self-distillation (exp-003) did not improve Turkish reading because the original LFM2.5 produced too
few acceptable Turkish answers (236 rows, mostly math).

## Next Step

Turkish tool-call rows, a reasoning-length cap on Turkish math targets, and a second self-distill round from this model's own Turkish
answers. Results, adapter and the published card source are in `results-local/` (not in git) and `model-card/`, `dataset-card/`.
