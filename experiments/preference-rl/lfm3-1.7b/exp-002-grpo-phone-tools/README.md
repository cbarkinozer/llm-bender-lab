# exp-002-grpo-phone-tools

## Status

`done` (2026-11-29). Design written 2026-11-24, before any result of this run existed. Pre-run checks passed (see the table below; the
tiny overfit check needed a second, redesigned attempt). The full 150-step run was resumed (`...-run2`) and completed in 4h02m wall clock
(14511 s training + eval before/after), all four pre-registered success rules pass. See Results, Regressions and Conclusion below.

**Caveat found after the fact:** this run trains GRPO directly on the plain base model (`LiquidAI/LFM3-1.7B`), not on the lab's
post-trained pipeline (CPT, then SFT, then RL). That is a deviation from the lab's usual post-training order (RL belongs after SFT, not
instead of starting from base). exp-007 repeats this exact recipe on top of `cbarkinozer/LFM3-1.7B-Turkish-SFT` to get the apples-to-apples
comparison; treat exp-002's numbers below as a GRPO-on-base reference point, not as the final answer on whether this reward/recipe helps
the lab's actual deployed model lineage.

## Goal

A first, hands-on GRPO run (a learning experiment): improve tool calling with reinforcement learning against a rule-based reward, with
no preference pairs and no judge model. Understand what GRPO does (a group of answers per request, advantage = reward minus the group
mean, KL penalty towards the original model) and what its logs mean.

## Hypothesis

150 GRPO steps raise the exact-match rate on requests for tools seen in training (`test`), and part of that gain carries over to
requests for 10 held-out tools (`test_unseen`), without the model learning to always call a tool (the `no_tool` and `clarify`
categories must not collapse).

## Parent Experiment

`exp-000-baseline`.

## What Changed

LoRA GRPO training on the 2,500 training requests (the 375 requests that need no tool call, `no_tool` and `clarify`, are shown twice,
because without that RL learns that always calling a tool pays). Everything else equals exp-000.

## Base Model

`LiquidAI/LFM3-1.7B`, revision `0dc4268b561499c648c7ba7c9466bf3d8d01517a`, bfloat16, thinking mode off. LoRA on the original model; the
KL reference is the same model with the adapter off.

## Dataset

`LiquidAI/phone-assistant-tools` (Apache-2.0), revision `02100f57ab94eda248909b83a79e9d46a590d038`. A request with the phone's date,
time and locale, in 16 languages (no Turkish), and the gold calls. Every prompt carries all 108 tool schemas (about 8,100 tokens).
Categories: `single`, `multi` (several calls), `lookalike` (a tool that resembles another), `no_tool` (answer directly), `clarify`
(ask for a missing detail), `partial` (do what is possible and say what is not). `test_unseen` asks for 10 tools never right in
training; five are lookalikes of training tools.

## Training Setup

| Setting | Value |
|---|---|
| Method | LoRA GRPO, rule-based reward, transformers generation (no vLLM) |
| Reward | 1.0 for exactly the gold calls (for no-call requests: no call); otherwise 0.2 x F1 of the tool names |
| Group | 8 answers per request, 4 requests and 32 answers per optimizer step |
| Steps | 150 (the notebook's default; its text says 200 steps reach about 80% on training tools and 76% on held-out tools) |
| Completion length / temperature | 256 tokens / 1.0 |
| LR / schedule | 1e-5, constant after 5 warmup steps |
| KL penalty beta | 0.04 |
| LoRA | r 32, alpha 64, dropout 0, attention, conv and MLP projections |
| Seed | 42 |
| Libraries | trl 1.16.0, transformers 5.20.2, peft 0.21.2, torch 2.14.1 |

The cost is the open question. Each prompt is about 8,100 tokens, each step generates 32 answers and trains on 32 sequences of about
8,300 tokens. A rough estimate is 1 to 3 minutes per step, so 3 to 7 hours for 150 steps; the smoke test replaces this estimate with a
measurement before we spend it.

### Pre-run checks (playbook sections 7, 8, 21)

| Check | How | State |
|---|---|---|
| Pipeline with a random miniature model on CPU (prompts, parser, reward function, trainer, eval, adapter save) | `run_pref_grpo_phone_tools.py --tiny-test` (short tool list) | passed 2026-11-24 |
| Scorer correct on all gold rows and on the chat template round trip | `scripts/evaluation/check_phone_tools_scoring.py` | passed (3,307 gold rows, 2,786 round trips, 28 comparator cases) |
| Smoke test on the real model: 5 steps, speed and peak memory | pod stage `grpo-smoke` | trained and evaluated (about 85 s per step, about 24 GB peak); stopped by the adapter-reload probe, which had too small an effect after only 5 steps (`noise_over_effect` 1.56 against the 0.2 limit); not a pipeline fault |
| Tiny RL overfit, first attempt: 4 requests for 12 steps, the mean reward must rise by at least .05 | pod stage `grpo-overfit` | **failed** (reward .784 to .800): 3 of the 4 requests were already always solved (all 8 answers 1.0, a zero-variance group has no advantage, no gradient) and the 4th stayed at partial credit; the check had no headroom, it did not show that the pipeline cannot learn |
| Tiny RL overfit, redesigned: 8 requests, seed 43, same pass rule | pod stage `grpo-overfit2` | **passed** 2026-11-28 (reward .745 to .841, last step 1.0). Changed after seeing the first failure: more requests so that mixed-outcome groups exist; the rule itself was not changed |
| Baseline on the whole test splits | stage `grpo-run2` evaluates the untouched model first | done: `test` 67.9%, `test_unseen` 61.0% (`results/baseline/`; identical to the interrupted first attempt, sha256 equal) |

## Evaluation

As in exp-000: `test` (499) and `test_unseen` (300), exact match with the scorer in `scripts/evaluation/phone_tools_scoring.py`,
overall and per category, Wilson 95% intervals, every output kept. The run also writes the 8 hand-checked showcase requests with the
original and the trained calls side by side. Parse failures (completions whose tool-call text cannot be read) count as no call and are
counted separately.

Pre-registered success rules (differences smaller than the intervals are not claimed):
1. Exact match on `test`: at least baseline + 10 points.
2. Exact match on `test_unseen`: higher than the baseline (any gain larger than its interval).
3. `no_tool` and `clarify`, both splits: each not more than 5 points below the baseline.
4. Run integrity: finite gradients on every step, adapter reload exact.

What to watch in the training log: mean `reward` (1.0 means every answer in the batch is exactly right), `reward_std` and `frac_reward_zero_std` (a group whose
answers all get the same reward teaches nothing, so the zero-std share should not be near 1), `completions/mean_length`,
`kl` (distance from the original model), `step_time` (seconds per step).

## Results

Exact match, greedy decoding, Wilson 95% intervals (the pre-registered rule: differences smaller than the intervals are not claimed).

| Category | `test` (499) original | `test` trained | `test_unseen` (300) original | `test_unseen` trained |
|---|---|---|---|---|
| all | 67.9% [63.7, 71.9] | **83.4% [79.9, 86.4]** | 61.0% [55.4, 66.4] | **78.3% [73.3, 82.6]** |
| single | 72.4% (250) | 82.0% | 68.5% (127) | 84.3% |
| multi | 75.7% (74) | 87.8% | 51.9% (52) | 65.4% |
| lookalike | 69.3% (75) | 96.0% | 65.1% (43) | 81.4% |
| no_tool | 87.5% (40) | 95.0% | 92.3% (26) | 92.3% |
| clarify | 34.3% (35) | 68.6% | 45.9% (37) | 64.9% |
| partial | 12.0% (25) | 48.0% | 0.0% (15) | 73.3% |

Overall `test` and `test_unseen` gains have non-overlapping Wilson intervals (a real effect, not sampling noise). At category level, `single`
and `partial` are solid on both splits; `clarify`/`lookalike` are solid on `test` but, at n=37/43 on `test_unseen`, the CI still overlaps the
baseline even though the point estimate rose a lot — directionally consistent, just not individually significant at that sample size. No
category's interval moved down.

**Run integrity (rule 4):** finite gradients on all 150/150 steps (the `FiniteGradients` callback never fired its assertion). Reload parity
`{'tokens': 295, 'effect': 0.0676, 'noise': 0.0101, 'noise_over_effect': 0.150, 'max_noise': 0.2}` — the adapter reloaded from disk behaves
like the trained model, well inside tolerance. `learning_check`: mean reward of the last third of logged steps (0.809) exceeds the first
third (0.751) by the required 0.05, `passed: true`. Two transient CUDA OOM warnings (one around step 15-16, one during the post-training
eval) self-recovered with no crash; `parse_errors` were `{}` (zero) both before and after training. Training took 14511 s (4h02m) for 150
steps, total wall clock including both evals 16928 s (4h42m); peak GPU memory 24.36 GB of 24.56 GB available, LoRA added 32.2M trainable
parameters, `sdpa` attention.

**Showcase (8 hand-checked requests):** original matched 3/8, trained matched 5/8. Both clarify fixes are genuine: "Can you find hotel
rooms in Savannah, GA for two guests?" (gold: no call, a hotel search needs dates first) went from calling `search_hotels` with an invented
check-in/out date to correctly asking nothing be called; "comparte mi ubicación" (share my location — to whom?) went from calling
`share_location` with an empty `recipient` to correctly making no call. One multi-call item stayed wrong in both the original and the
trained model for an unrelated reason: "one sixty-eight pounds" was parsed as `68` instead of `168` by both, a number-parsing issue
unaffected by this training.

**Qualitative sample (id-matched original vs. trained predictions, `test`):** 84 fixed, 7 regressed, 76 still wrong, 332 still right (net
+77, matching the exact k delta 339→416). The 7 regressions are minor and non-systemic, not a collapse of any category: 3 cases where the
trained model now makes no call when it should have (en/ja/en — possibly a small side-effect of showing `no_tool`/`clarify` rows twice in
training), 1 hallucinated extra call alongside a correct one, 1 transliteration drift (Chinese place names rendered in Pinyin instead of
Hanzi), and 2 small argument-value slips (a dropped decimal point, a wrong unit). The 84 fixes look like genuine tool-selection learning
rather than reward hacking, e.g. `list_reminders`→`delete_reminder`, `play_podcast`→`play_radio`, and one schema-correct argument-name fix
(`app: speakerphone` → `speakerphone: true`, matching the tool's actual parameter name).

## Regressions

None against the four pre-registered rules: `no_tool` and `clarify` rose on both splits instead of dropping (rule 3), and every other
category's interval moved up or stayed flat. The only regressions found are the 7/499 (1.4%) item-level slips described above under
Showcase/qualitative sample — argument-level noise, not a systemic failure mode, and too small a count to read a pattern into beyond "the
model occasionally goes silent on a request it used to call a tool for."

## Conclusion

The hypothesis holds on this base model: 150 GRPO steps produced a large, statistically robust gain on `test` (+15.4 points, exceeding the
+10 point bar) and an even larger relative gain on `test_unseen` (+17.3 points, well outside the baseline's interval) — more transfer to
held-out tools than the hypothesis required. `no_tool` and `clarify` did not collapse; they improved substantially, which was the main risk
being watched. Run integrity is clean (finite grads, exact adapter reload, zero parse errors). All four pre-registered success rules pass.

The open question, found only after this run finished, is the one flagged in Status: GRPO was applied to the plain base model, skipping the
lab's usual CPT → SFT → RL order. These numbers show GRPO-on-base works well in isolation, but they are not yet evidence about what this
recipe does on top of the lab's actual SFT checkpoint, which is the version that matters for deployment. exp-007 reruns the identical
recipe on `cbarkinozer/LFM3-1.7B-Turkish-SFT` to answer that.

## How to resume (new pod or the same one)

The pod address is never stored in Git. On a Vast RTX 4090 (24 GB) pod with an SSH key at `~/.ssh/id_ed25519_lfm3_bilingual`:

```bash
export LFM3_POD_HOST=<host> LFM3_POD_PORT=<port>
bash scripts/training/pod_preference_rl.sh up "grpo-run2"      # uploads the scripts, bootstraps the venv if needed, runs the full 150-step run
bash scripts/training/pod_preference_rl.sh status               # step, ETA, GPU memory
bash scripts/training/pod_preference_rl.sh fetch results-dir    # packages and downloads the runs, sha256 verified
```

`grpo-run2` writes to `runs/exp-002-grpo-phone-tools-run2` and is skipped if that folder exists. If the pod disk still holds the stopped attempt it was renamed
`...-run2-stopped-step13` (and on a new pod there is nothing to rename). The launcher may hang on its last `nohup ssh` line although the job started: check with `status`.
Then score the result against the four rules above, write the Results/Regressions/Conclusion sections, and keep the stopped attempt's log.

## Next Step

If it works: a longer run (the notebook says accuracy keeps improving), a seed repeat, GRPO on the MoE model, and a Turkish tool-calling
check using our own Turkish tool-call evaluation items.
