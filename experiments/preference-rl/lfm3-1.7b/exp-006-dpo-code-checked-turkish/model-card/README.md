---
license: other
license_name: lfm1.0
license_link: LICENSE
language:
- tr
- en
base_model:
- cbarkinozer/LFM3-1.7B-Turkish-SFT
library_name: transformers
pipeline_tag: text-generation
tags:
- turkish
- lfm3
- dpo
- instruction-following
- experimental
- custom_code
---

# LFM3-1.7B-Turkish-SFT-DPO-Experimental

**An experiment, not a finished model.** It is [`cbarkinozer/LFM3-1.7B-Turkish-SFT`](https://huggingface.co/cbarkinozer/LFM3-1.7B-Turkish-SFT)
(itself a Turkish-improved [`LiquidAI/LFM3-1.7B`](https://huggingface.co/LiquidAI/LFM3-1.7B)) with one extra round of DPO that teaches it to
**follow checkable constraints in Turkish prompts**: word and sentence limits, bullet lists, required and forbidden words, no greeting, no closing question.

- On 700 held-out Turkish constraint prompts it passes **all constraints in 77.0% / 75.4% of answers** (two seeds), against 43.9% for the parent and
  50.7% / 52.4% for a plain SFT control trained on the same answers.
- Math, tool calling, Turkish grammar and reading stayed the same or improved slightly.
- **It did not meet all of its own pre-registered success rules** (answers got about 22% shorter than the control's, and the guard test could not show
  non-inferiority at the available sample size). It is published anyway, as an experiment, with those results shown below.

## What is and is not claimed

Claimed: better **Turkish instruction following with verifiable constraints of the kinds listed above**, measured with code checks on prompts of the
same style as the training prompts.

Not claimed: general instruction following (IFEval did not improve), better Turkish writing quality, factual accuracy, or that people prefer the answers.
The checks that score the answers are the same nine checkers that built the training pairs, so part of the gain is learning those checkers. No human
preference test was done.

## How it was made

| | |
|---|---|
| Parent | `cbarkinozer/LFM3-1.7B-Turkish-SFT`, commit `6e4f0b7658b115a28da971f82ff4009f63bed612` |
| Data | 4,012 preference pairs built from the **parent's own samples** (8 per prompt): chosen = an answer that passes every code check, rejected = one that fails. No other model and no model judge. |
| Method | LoRA (rank 16) DPO, beta 0.05, 1 epoch, learning rate 2e-5, plus an SFT term on the chosen answers; adapter merged into the parent, bfloat16 |
| Control | same trainer with the DPO weight set to 0 (SFT on the same chosen answers), same seeds |
| Release | seed 101 (the first seed; seed 102 gave the same picture) |
| Weights | merged, bfloat16, `model.safetensors` sha256 `a1cd483974896687d52350792c016bd62b016bcb38c68ea7c7242f91360f66dd` |
| License | [LFM Open License v1.0](https://huggingface.co/LiquidAI/LFM3-1.7B/blob/main/LICENSE), same as the original model |

Setup, rules and all results are in the repository: `cbarkinozer/llm-bender-lab`, `experiments/preference-rl/lfm3-1.7b/exp-006-dpo-code-checked-turkish`.
The pass/fail rules were written down before any training run and were not changed afterwards.

## Results

700 held-out prompts, 4 samples each (temperature 0.7, thinking off), all-checks pass rate per prompt, paired bootstrap over prompts.

| | parent | SFT control | this model | this model minus control (95% interval) |
|---|---|---|---|---|
| seed 101 (released) | 43.9% | 50.7% | **77.0%** | **+26.2** [+23.9, +28.6] |
| seed 102 | 43.9% | 52.4% | 75.4% | **+23.1** [+20.6, +25.5] |

The largest gains are on sentence and word limits, bullet lists and forbidden words (seed 101: exact sentence count .81 vs .48 for the control and .35 for the
parent; maximum sentences .97 vs .64; maximum words .81 vs .61; forbidden words .81 vs .64).

### Pre-registered rules

| Rule | Result |
|---|---|
| Gain over the SFT control at least +3 points, interval above 0, both seeds | pass |
| Gain over the parent at least +3 points, interval above 0, both seeds | pass |
| Length and style: mean words within 0.8-1.25 of the control | **fail** (ratio 0.78 and 0.79; the model writes about 72 words where the control writes 93) |
| Length and style: share of very short answers at most 5% | **fail in seed 101** (5.6%), pass in seed 102 (4.9%) |
| Source copying and invented numbers not above the control | pass (invented numbers 1.6% vs 3.3%) |
| Guards not worse than the parent by more than 2 points (lower end of the paired interval) | **fail as written** (see below) |
| Blind read of 40 answers finds no reward hacking | pass on an AI-made read; not an independent human check |
| Run integrity (finite loss, adapter reload exact) | pass |

### Guards (points versus the parent, seed 101; the SFT control moves the same way)

| Guard | This model |
|---|---|
| Belebele English / Turkish reading | +0.2 / +0.2 |
| TurBLiMP Turkish grammar (macro) | +0.6 |
| Math final test (thinking on) | +1.0 |
| Math v2 English / Turkish | +2.6 / +3.9 |
| Tool calling English / Turkish | +1.3 / +2.5 |
| Symbolic English / Turkish | -1.7 / 0.0 |
| IFEval strict, thinking off (541) / on (270) | -1.3 / +2.2 |
| HumanEval, thinking off / on (164) | +3.0 / +0.6 |

The guard rule failed only because the IFEval and HumanEval test sets are small: their paired 95% intervals are 6 to 11 points wide, so the lower end
is below -2 points even where the difference is +3. No point estimate is lower than -3.3 for any trained arm, no paired interval excludes zero, and the
SFT controls show the same small IFEval and symbolic drops, so those come from the shared SFT step, not from DPO. We read this as no sign of
forgetting, but the test could not prove it.

### Overfit and leak checks

The gain over the control is the same on 300 training prompts (+26.4) as on held-out prompts (+26.2), and the same on training prompts that had pairs and
those that had none. Overlap with the training answers is 0.03% of 8-grams.

## Limitations

- Answers are **shorter** than the parent's. For prompts without a length limit this may or may not be what you want.
- The gain is measured on constraint types seen in training. Unlisted constraint types and general instruction following (IFEval) did not improve.
- Free Turkish writing quality was not measured here and is still the weak point of the parent model: it can invent words and get facts wrong.
- One sampling temperature (0.7) in the held-out test, thinking off. Thinking mode was not tested for this skill.
- Two seeds of one configuration, picked on a small dev sweep.
- Same size limits as the original: not recommended for agentic coding, long multi-step reasoning or knowledge-heavy tasks.

## Inference

The model keeps the original chat template. Thinking is on by default; pass `enable_thinking=False` to turn it off (the results above are thinking off).
It uses custom code, so `trust_remote_code=True` is needed.

```python
from transformers import AutoModelForCausalLM, AutoTokenizer
repo = "cbarkinozer/LFM3-1.7B-Turkish-SFT-DPO-Experimental"
tok = AutoTokenizer.from_pretrained(repo)
model = AutoModelForCausalLM.from_pretrained(repo, trust_remote_code=True, dtype="bfloat16", device_map="auto")
msgs = [{"role": "user", "content": "Mevsimlerin neden oluştuğunu en fazla 60 kelimeyle açıkla. Selamlama kullanma."}]
inputs = tok.apply_chat_template(msgs, add_generation_prompt=True, return_tensors="pt", return_dict=True,
                                 enable_thinking=False).to(model.device)
out = model.generate(**inputs, max_new_tokens=400, do_sample=True, temperature=0.7)
print(tok.decode(out[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True))
```

No GGUF files are provided for this experimental release.
