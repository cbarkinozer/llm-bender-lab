# exp-006 DPO on code-checked Turkish pairs (own samples, hard constraints, SFT control on the same answers)

## Status

`finished 2026-11-28`. Rules 1, 2 and 5 pass; rule 3 and the literal wording of rule 4 do not (see Results). DPO clearly beat the SFT control on the
registered metric in both seeds, and nothing important broke, but by the frozen rules this is not a clean win. The owner decided to release the
model anyway with an honest card (decision 2026-11-28, after seeing the results); it is named for what it does, not "Experimental", because IFEval did not improve. The rules were not changed.

## Goal

Find out whether DPO adds a measurable gain in Turkish constrained, source-grounded answers **beyond plain SFT on the same chosen answers**,
without changing the capabilities guarded in exp-021 (math, tool calling, Belebele, TurBLiMP). The result is published whichever way it goes.

## What exp-005 Taught Us (why this design)

1. SFT on the repaired answers explained most of the gain; the DPO edge over the SFT-only arm was small (59.5%, one seed, AI judge).
2. The pairs shortened answers (34 words against 68), and the judge's criterion order favours short answers. The blind owner read (63%) and the
   AI judge (86%) disagreed, so a judge cannot be the primary metric.
3. After SFT, constraint compliance was already .916, which leaves almost no room to show a gain. The prompts must be harder.
4. A repair model wrote the chosen answers; that is the setup in which SFT matches DPO, and exp-004 showed chosen answers can be wrong.

## Hypothesis

Pairs built only from the parent's own samples, where chosen passes every code check and rejected fails at least one, with matched length,
teach the model to satisfy several constraints at once while staying with the source. DPO on these pairs raises the all-checks pass rate on
unseen passages more than SFT on the chosen answers alone does.

## Parent and Arms

Parent: `cbarkinozer/LFM3-1.7B-Turkish-SFT` (exp-021, commit `6e4f0b7658b115a28da971f82ff4009f63bed612`). All arms start from it.

| Arm | Training |
|---|---|
| `parent` | none (exp-021) |
| `sft-control` | SFT on the chosen answers only, same steps and learning rate as the DPO arm |
| `dpo` | DPO on the pairs, beta and steps chosen on dev by the pick rule |

## Data Design

- **Prompts, three sources**:
  1. The exp-004 pool (3,948 prompts, 8 parent samples each, already on disk). Measured with the code checks only (2026-11-27): 1,959 prompts carry a
     check, 1,058 have both passing and failing samples, **645 have a length-matched pair**. That is below the 1,500-pair minimum, so it is a base,
     not the whole set. (The exp-005 held-out 200 are not reused for the final test.)
  2. Programmatic prompts (`scripts/datasets/tr_dpo6_prompts.py`): a task on a topic, an explain-type question, or a source passage, each with
     2 to 4 stacked countable constraints (word limit, bullet or sentence count, required word, forbidden word, no greeting, no closing question).
     Sources: 424 topics (126 hand-written here, 300 AI-written, `data/topics.jsonl`), 1,185 explain-type questions from
     `AlicanKiraz0/Turkish-CoT-Instruct-Dataset` (Apache-2.0, revision `3473e6c6350564d5a7000faf3ff140e9c4b9d1f2`, questions only; multiple-choice,
     code and calculation questions dropped), and 400 AI-written source passages (`data/passages.jsonl`, grounded: invented-number check on).
     The passages are template-like (repeated genre frames, odd invented names, narrow subjects), so they are at most 15% of the prompts and not
     the main test. Mix topic 60% / question 25% / passage 15%. Wikipedia is not used (the parent read about 100M tokens of it in CPT).
  3. Only if the yield stays below 1,500 pairs: FineWeb-2 Turkish passages from a shard the CPT did not read, minus any URL in the CPT corpus.
  Prompts are split by topic or passage into `train`, `dev` and `held-out`, so no topic or passage appears in two splits.
- **Hard-prompt filter**: sample 8 answers per prompt from the parent (4 at temperature 0.7, 4 at 1.0, repetition penalty 1.1 as in exp-004; changed
  from "all at 1.0" so that passing samples exist); keep prompts where the parent passes 20-80% of the samples. Prompts it always or never passes teach nothing.
- **Code checks** (no model judge in the pair builder or in the primary metric): every stated limit met (words, sentences, bullets, required or
  forbidden words, no greeting, no closing question), every required fact from the source present, no number absent from the source, answer is
  Turkish, answer ends normally. Reuse the exp-005 checks where they exist; add what is missing and test each on hand-made pass and fail cases.
- **Pairs**: chosen = a sample that passes every check; rejected = a sample from the same prompt that fails at least one check. Chosen/rejected
  word ratio between 0.8 and 1.25. At most 2 pairs per prompt. Balanced by the failure type of the rejected answer (no type above 35% of the pairs, reported before and after). On the exp-004 samples one type dominates (500 of 715 pairs are bullet-count failures), and a 25% cap would cut 715 pairs to 160, so the cap is 35% (330 pairs there); the new prompts spread over 9 constraint types, so the real mix is measured after sampling.
- **Size**: target 2,500 pairs (to freeze). If fewer than 1,500 pairs survive, stop and report; do not loosen the checks.

## Training and Dev Sweep

- Library stack as in exp-005 (trl 1.16.0, transformers 5.20.2, peft 0.21.2, torch 2.14.1), LoRA, one pod.
- Dev sweep, at most 6 runs: beta in {0.05, 0.1, 0.3} x length in {1 epoch, 2 epochs} (to freeze), each against its own SFT control.
- **Pick rule (frozen before the sweep)**: highest dev all-checks gain over the matching control among runs that pass the dev anti-hack flags
  and the dev guards; ties go to the larger beta. The sweep result, including the runs where things go wrong, is reported as a figure.
- Exploration uses `dev` prompts only. `held-out` is used once, for the confirmatory run.

## Evaluation (confirmatory run)

- 2 seeds; `parent`, `sft-control` and `dpo` on 600-800 held-out prompts, 4 samples each (temperature 0.7) (to freeze).
- **Primary metric**: per-prompt all-checks pass rate; paired bootstrap over prompts, 95% interval of the difference.
- Secondary: pass rate per constraint type; a blind AI-judge comparison on 400 prompts (reported, never decisive).
- Anti-hack flags on every run: mean words and share of answers below 40% of the parent's median length, distinct 2-gram ratio, longest source
  copy rate, number of invented numbers, KL to the parent. Plus 40 answers read blind by the owner and the AI evaluator.
- Guards (non-inferiority): Turkish and English Belebele, TurBLiMP, the exp-021 math set and tool-calling set, IFEval and HumanEval if exp-021
  ran them; lower bound of the paired difference to the parent above -2 points (list to freeze).

## Pre-registered Success Rules (FROZEN 2026-11-28, before any training run)

1. `dpo` minus `sft-control` on the primary metric at least +3 points, with the lower bound of the 95% interval above 0, in both seeds.
2. `dpo` minus `parent` at least +3 points, lower bound above 0, in both seeds.
3. Length and style: mean words of `dpo` within 0.8-1.25 of `sft-control`; share of skeleton answers (below 40% of the parent's median) at most 5%;
   source copy rate not above `sft-control` by more than 5 points; invented numbers not above `sft-control` by more than 1 per 100 answers.
4. Guards: every guard non-inferior (above).
5. Owner and AI-evaluator blind read of 40 answers: no pattern of reward hacking (templates, number stuffing, source copying, skeleton answers).
6. Run integrity: finite loss on every step, adapter reload exact.

A pass on 1-5 allows publishing the model (the owner approves the exact files). A tie or a miss is written up
as it is, with the pairs published as a dataset; no extra tuning after seeing the held-out result.

## Power (to verify)

About 200 decisive prompts give 80% power for 60% against 50%; for a mean-difference metric the paired variance decides, and the dev set
measures it. Simulate on dev before freezing the held-out size.

## Results

Frozen setup (parent exp-021; `sft-control` = same trainer with DPO weight 0; picked config beta 0.05, 1 epoch; 4,012 train pairs; 700 held-out
prompts, 4 samples each at T 0.7; seeds 101 and 102; primary metric per-prompt all-checks pass rate; paired bootstrap over prompts, 10,000 resamples).

| | parent | sft-control | dpo | dpo - control (95% interval) | dpo - parent (95% interval) |
|---|---|---|---|---|---|
| seed 101 | 43.9 | 50.7 | 77.0 | **+26.2** [+23.9, +28.6] | **+33.0** [+30.5, +35.6] |
| seed 102 | 43.9 | 52.4 | 75.4 | **+23.1** [+20.6, +25.5] | **+31.5** [+29.0, +34.1] |

Prompts where dpo is better / worse than the control: 428 / 48 (seed 101), 412 / 68 (seed 102). The control alone adds +6.8 and +8.4 over the parent, so
most of the gain comes from DPO. Pass rate per constraint type (seed 101, dpo / control / parent): exact sentences .81 / .48 / .35, max sentences
.97 / .64 / .58, max words .81 / .61 / .59, must-not-include .81 / .64 / .57, bullets .96 / .77 / .62; the others were already high.

| Rule | Result |
|---|---|
| 1 dpo - control >= +3, lower bound > 0, both seeds | **pass** |
| 2 dpo - parent >= +3, lower bound > 0, both seeds | **pass** |
| 3 length and style | **fail** |
| 4 guards non-inferior (lower bound of paired difference > -2 points) | **fail as written**, point estimates fine (below) |
| 5 blind read of 40 answers, no hacking | pass on the AI-made read; the owner has not read the sheet, see caveats |
| 6 run integrity | pass (finite loss on every step, adapter reload exact, re-merged weights match the trainer hash for all four arms) |

**Rule 3.** Mean words of dpo / control are 72.3 / 92.9 (ratio 0.778) and 73.1 / 93.1 (0.785), below the 0.8 limit in both seeds. Skeleton share
(answers below 40% of the parent's median length) is 5.6% in seed 101 (limit 5%) and 4.9% in seed 102. Source copy is +3.2 and +3.4 points above the
control (limit 5), invented numbers 1.6% and 1.9% against 3.3% and 4.2% for the control (lower, not higher). Not ended answers fall from 2.7% to
0.9%. The shortening is partly the constraint itself: many prompts ask for a maximum number of words or sentences, and the control often ignores it.
On the exploratory subset of prompts without any length constraint (not registered) the gain over the control is still +16 to +22 points.

## Regressions

Guards against the parent exp-021, same decoding in one session (points; paired where item level data exists):

| Guard | dpo s101 | sft s101 | dpo s102 | sft s102 |
|---|---|---|---|---|
| IFEval strict, thinking off (541) | -1.3 | -2.6 | -2.2 | -1.7 |
| IFEval strict, thinking on (270) | +2.2 | +0.7 | +0.7 | +1.5 |
| HumanEval, thinking off (164) | +3.0 | +3.0 | +1.2 | +1.8 |
| HumanEval, thinking on (164) | +0.6 | -1.2 | -1.8 | +0.0 |
| Belebele English / Turkish (restricted) | +0.2 / +0.2 | +0.3 / +0.3 | +0.9 / +0.6 | +0.1 / +0.0 |
| TurBLiMP macro | +0.6 | +0.4 | +0.7 | +0.7 |
| exp-021 final math test (group rate, thinking on) | +1.0 | +1.5 | +2.0 | +1.5 |
| eval v2 math English / Turkish | +2.6 / +3.9 | +2.6 / +3.3 | +2.0 / +3.9 | -0.6 / +3.3 |
| eval v2 symbolic English / Turkish | -1.7 / 0.0 | -3.3 / 0.0 | -1.7 / 0.0 | -1.7 / 0.0 |
| eval v2 tool calling English / Turkish | +1.3 / +2.5 | 0.0 / +5.0 | 0.0 / +3.7 | +1.3 / +1.2 |

Why rule 4 fails as written: IFEval (541 prompts) and HumanEval (164) give paired 95% intervals 6 to 11 points wide, so the lower bound sits below -2
points even where the point difference is +3.0, and for the SFT controls too (script `scripts/evaluation/tr_dpo6_guards_table.py`, which checks
the other guards, which only have summary scores, by point difference >= -2, a weaker test). No point estimate is lower than -3.3, none of the
paired intervals excludes zero, and the controls move the same way as DPO, so the small IFEval and symbolic drops come from the shared SFT on the
chosen answers, not from DPO. Math and tool calling, the capabilities that had to stay unchanged, stay the same or improve. We read this as no sign
of catastrophic forgetting, but the registered test could not show non-inferiority at this sample size.

## Overfit and Leak Checks

- Training prompts vs held-out: the DPO gain over the control on 300 training prompts is +26.4 (seed 101) and +27.5 (seed 102), against +26.2 and
  +23.1 held-out. Training prompts that had pairs (149) and those that had none (151) show the same gain (+26.0 / +26.8 and +26.5 / +28.5). Seed 102 is
  about 4 points higher on training prompts, which is within what we expect at this size. No sign of memorising the training prompts.
- Keyword stuffing (exploratory, not registered): on the 624 held-out answers per arm that must contain a given word, the answers that use that word 4 or more times
  are 33.7% (dpo s101) and 34.8% (dpo s102) against 43.6% and 47.0% for the SFT controls and 47.0% for the parent; the word's share of the tokens is 5.0% against 5.1-5.5%;
  answers dominated by one word (over 15% of the tokens) are 0.2-0.3% in every arm. So no keyword-stuffing trend, although the model-card example 1 shows an isolated case.
- Memorization: 8-gram overlap with the training chosen answers is 0.02 to 0.03% of answer 8-grams (parent 0.02%).
- Held-out prompts never entered training or sweep selection (they were frozen and untouched until the confirmatory run; the sweep used 300 separate dev prompts).

## Caveats

- **In distribution.** The checks that score the answers are the same nine constraint types and checkers that built the pairs, so part of the gain
  is learning these checkers. The out-of-distribution evidence is only the IFEval guard (no gain, no loss beyond noise: it did not improve either) and
  the blind read. We do not claim a general instruction-following gain, only "Turkish instruction-following with verifiable constraints" of this form.
- **Blind read (rule 5) is AI-made.** 40 answer pairs were read blind (dpo vs control, shuffled sides) by an AI assistant: no empty or skeleton answers,
  no copied prompt text, no number stuffing found. The owner has not read the sheet yet. It is not an independent human check.
- Answers are shorter than the control's. Whether people prefer them was not measured (no human preference test).
- One sampling temperature (0.7) in the held-out test; other temperatures were not tested.
- Two seeds of one configuration picked on a 300-prompt dev sweep.

## Decision

By the frozen rules (pass on 1-5 required) the DPO model does not qualify for the headline release. Because the rest of the evidence is good (large
gain over a matched SFT control, no regressions beyond noise, no hacking found, no overfit signal) the owner chose to publish seed 101 as
`cbarkinozer/LFM3-1.7B-Turkish-DPO-Constraint-Following` with this table on the model card, rules 3 and 4 shown as not met. Seed 102 is not published
(its adapter is kept). The pairs and prompts are released as `cbarkinozer/LFM3-1.7B-Turkish-DPO-Constraint-Following-Dataset`.
