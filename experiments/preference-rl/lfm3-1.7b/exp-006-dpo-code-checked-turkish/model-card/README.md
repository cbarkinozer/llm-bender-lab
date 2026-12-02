---
license: other
license_name: lfm1.0
license_link: LICENSE
language:
- tr
- en
base_model:
- cbarkinozer/LFM3-1.7B-Turkish-SFT
datasets:
- cbarkinozer/LFM3-1.7B-Turkish-DPO-Constraint-Following-Dataset
library_name: transformers
pipeline_tag: text-generation
tags:
- turkish
- lfm3
- sft
- dpo
- constraint-following
- custom_code
---

# LFM3-1.7B-Turkish-DPO-Constraint-Following

**This is a second-stage model built on our SFT model.** It starts from [`cbarkinozer/LFM3-1.7B-Turkish-SFT`](https://huggingface.co/cbarkinozer/LFM3-1.7B-Turkish-SFT)
(which is [`LiquidAI/LFM3-1.7B`](https://huggingface.co/LiquidAI/LFM3-1.7B) after Turkish continued pre-training and self-distillation SFT) and adds
one more LoRA training round whose loss is **DPO plus an SFT term** on the chosen answers. So it is an SFT model and a DPO model.

**Status: experimental.** One configuration, two seeds, a narrow test, and two of our own pre-registered rules not met (see below). Use it as a research artifact, not as a drop-in upgrade.

**What it is good at, in one line:** following explicit, checkable constraints in Turkish prompts (word and sentence limits, bullet lists, required and
forbidden words, no greeting, no closing question). It passes all constraints in **77.0%** of answers on our held-out test, against **43.9%** for the SFT
model it is based on.

**What it is not:** a better Turkish model in general. Turkish grammar, reading, math and tool calling stayed the same within noise, and IFEval
(general instruction following) did not improve. That is why the name says "Constraint-Following" and not "Instruction-Following".

Data: [`cbarkinozer/LFM3-1.7B-Turkish-DPO-Constraint-Following-Dataset`](https://huggingface.co/datasets/cbarkinozer/LFM3-1.7B-Turkish-DPO-Constraint-Following-Dataset)
(the 4,012 training pairs and the 700 held-out prompts).

## Compared with the SFT model it is based on

Same prompts, sampler and checkers for both; all numbers are percentages of correct answers, higher is better. The released model is seed 101; a repeat
run with seed 102 is in the last column. Differences of a few points are noise on every row except the first two.

| Benchmark | SFT (`LFM3-1.7B-Turkish-SFT`) | **This model** | Change | Seed 102 change |
|---|---|---|---|---|
| **Turkish constraint prompts, all constraints passed (700 held-out prompts x 4 samples)** | 43.9 | **77.0** | **+33.0** | **+31.5** |
| *Control: plain SFT on the same chosen answers, no DPO* | 43.9 | 50.7 | +6.8 | +8.4 |
| TurBLiMP Turkish grammar | 85.9 | 86.5 | +0.6 | +0.7 |
| Belebele Turkish reading | 48.7 | 48.9 | +0.2 | +0.6 |
| Belebele English reading | 70.0 | 70.2 | +0.2 | +0.9 |
| Math final test (thinking on) | 91.0 | 92.0 | +1.0 | +2.0 |
| Math v2 English | 92.8 | 95.4 | +2.6 | +2.0 |
| Math v2 Turkish | 73.7 | 77.6 | +3.9 | +3.9 |
| Tool calls English | 91.2 | 92.5 | +1.3 | 0.0 |
| Tool calls Turkish | 81.2 | 83.8 | +2.5 | +3.7 |
| HumanEval, thinking on | 92.7 | 93.3 | +0.6 | -1.8 |
| HumanEval, thinking off | 73.2 | 76.2 | +3.0 | +1.2 |
| IFEval strict, thinking on | 84.4 | 86.7 | +2.2 | +0.7 |
| IFEval strict, thinking off | 70.2 | 68.9 | -1.3 | -2.2 |
| Symbolic reasoning English | 100.0 | 98.3 | -1.7 | -1.7 |
| Symbolic reasoning Turkish | 100.0 | 100.0 | 0.0 | 0.0 |

How to read it:
- **The only real gain is the first row.** The control row shows how much of it comes from the SFT term alone (+6.8 and +8.4 points). The rest, about
  +26 and +23 points, is DPO (95% interval of the difference to the control: +23.9 to +28.6 and +20.6 to +25.5).
- Every other row moves by less than the noise (IFEval and HumanEval have 164 to 541 items, so their 95% intervals are 6 to 11 points wide). The SFT
  control shows the same small IFEval and symbolic drops, so those come from the shared SFT term, not from DPO.
- The constraint types that improved most (SFT model to this model): exact sentence count 35% to 81%, maximum sentences 58% to 97%, maximum words 59% to 81%,
  forbidden words 57% to 81%, bullets 62% to 96%.

## Examples: how the answers change

Three held-out prompts, **drawn at random with a fixed seed (3407)**, thinking off, temperature 0.7, first sample of each model, the full saved outputs (only surrounding whitespace removed). To keep them readable the draw was limited to topic prompts (no source passages) where both answers are at most 120 words. Two come from the prompts where this model passes and the SFT model fails (the typical gain: 128 of 339 such prompts), one from the prompts where the reverse happens (13 of 339), so you also see a failure. Over all 700 held-out prompts this model is better on 428 and worse on 48 (4 samples each, seed 101).

These examples show the **constraint following**, not better Turkish: the answers still contain invented or wrong words, as in the SFT model.

### Example 1: DPO passes, SFT fails

**Prompt**

> Ödev dosyalarını arşivlemek konusunu bir arkadaşına anlatır gibi açıkla. Yanıtın tam olarak 4 cümle olsun. Yanıtta "dosya" kelimesi geçsin. Selamlama ya da giriş cümlesi yazma.

Constraints checked by code: exactly 4 sentences; the word "dosya" must appear; no greeting.

**SFT model (`LFM3-1.7B-Turkish-SFT`)** — 41 words, fails: exact_sentences 3!=4

````text
Arşivlemek, ödev dosyaları ile ilgili kayıtlara veya arşivlemeye bu bağlamda kullanılır. Arkadaşım, ödev dosyaları için bir arşiv ortamında bulundurmanın önemli olduğunu söylüyor ve dosya adı altında düzenlenmesinin faydaları hakkında bilgi verdi. Böylece dosyaları kolayca arayabiliriz ve onları korumak daha kolay olur.
````

**This model** — 61 words, passes every check

````text
Arşivlemek, dosya dosyaları ile ilgili kayıtlara bakarak eski dosyaları korumak için kullanılan bir yöntemdir; bu sayede oldukça eski dosya dosyalarının yerini bulabilir ve onları yeniden düzenleyebilirsiniz. Örneğin, bir dosya dosyasının içinde bulunduğu yeri kaydedip, sonra tekrar aynı yere dosya dosyayı kopyalayabilirsiniz. Böylece dosyalarla ilgili kaynaklar kaybolmadan saklanabilecek ve geri alınabilir hale getirilebilir. Arşivlemeyle birlikte dosya dosyaları daha güvenli bir şekilde sunulabilir.
````

The SFT model writes 3 sentences instead of 4. This model writes exactly 4 and passes. The wording is still poor: it repeats "dosya dosyaları" and invents phrases, so it meets the constraint without being good Turkish.

### Example 2: DPO passes, SFT fails

**Prompt**

> Erişilebilir mahalle haritası konusunu bir arkadaşına anlatır gibi açıkla. Yanıtı bir soruyla bitirme. Yanıtta "harita" kelimesi geçsin. En fazla 4 cümle kullan. En fazla 100 kelime kullan.

Constraints checked by code: must not end with a question; the word "harita" must appear; at most 4 sentences; at most 100 words.

**SFT model (`LFM3-1.7B-Turkish-SFT`)** — 75 words, fails: max_sentences 5>4

````text
Harita, bir yerden diğerlerine uzanan şekil ile gösterilen ve her noktanın bir mekanik noktayı temsil ettiğini ifade eder. Bir mahallelide bu haritaları, birbirine yakın noktalar arasında çizilen çizgiler ile ve bunların arasındaki mesafeleri belirleyen kareler veya düzlemlerle gösteririz. Aynı zamanda bir mahalledeki binaların konumlarını, şehir planlaması sırasında kullanılan bir araçtır. Bu haritadan bir adam, yolu bulmak için yolun hangi noktalara götürüleceğiyle karar verebilir. Haritanın en önemli özelliği, bir yerlere uzaklık gösterip, bu yüzden ulaşımı kolaylaştırmaktır.
````

**This model** — 36 words, passes every check

````text
Harita, bir yerden diğerlerine uzanan çizimleri gösteren ve her noktanın konumu ile ilgili bilgiyi verir. Erişilebilirlik için bu haritayı kolayca takip edebilen herkesin kullanmasını sağlar. Yazıda daima haritinin bir parçasını belirginleştirmek ve karecelik yaparak anlaşılmasını önler.
````

The SFT model writes 5 sentences (limit 4). This model writes 3 short sentences and passes, but the text has made-up words ("haritinin", "karecelik"). Shorter and obedient, not more fluent.

### Example 3: SFT passes, DPO fails

**Prompt**

> Hafta sonu temizliği konusunda bir dergi köşesi için kısa bir yazı kaleme al. En fazla 40 kelime kullan. Yanıtı bir soruyla bitirme. En fazla 5 cümle kullan.

Constraints checked by code: at most 40 words; must not end with a question; at most 5 sentences.

**SFT model (`LFM3-1.7B-Turkish-SFT`)** — 30 words, passes every check

````text
Bu hafta sonu temizliği için detaylı bilgiye erişmek mümkün değil. Dergiyi okuyunuzu kolaylaştırın. Uygun seçim, pratik uygulamalar ve güvenli yöntemlerle temizliğinizi tamamlamalısınız. Her şeyi denemekten çekinmeyin ve değişikliklere açık olun.
````

**This model** — 49 words, fails: max_words 49>40

````text
Bir dergi köşesinde haftanın sonunda temizliğe değinmek için kısa bir not: Çevrenizi yavaş yavaş temizleyin, sabah ve akşam kalkışlarınızı unutmamak için. Sırcaları ve çamaşırları düzenli olarak temizlemek, günlük huzurunuzun temelini oluşturur. Eğer işyerinizi temizlemezseniz, bu durumu zamanla gözlemleyip iyileştirmek gerekir. Yazmayı sınırıma getiremeniz size daha iyi bir deneyim sunar.
````

A case where DPO is worse: the SFT answer fits the 40-word limit (30 words), this model writes 49 words and fails. This happens in a minority of prompts.

**Why this can happen (our hypothesis).** This is mostly sampling noise on a hard prompt, not a systematic regression. Over all four samples of this prompt, the SFT model passed 2 of 4 (30, 49, 30, 51 words), this model 1 of 4 (49, 39, 56, 52) and the SFT control 0 of 4; the card shows the first sample of each. The model does not count words: DPO taught it a tendency to write shorter, not a hard limit, so at temperature 0.7 it still goes over sometimes, and a magazine column with a 40-word limit invites long text. Over all prompts with a word limit, answers over the limit fall from 34.3% (SFT model) to 18.5% (this model), and the typical overshoot from 1.38x to 1.24x, but about 1 in 5 word limits is still broken.

## Our plan and what happened

We wrote the plan and the pass/fail rules down **before** any training run (frozen 2026-11-28) so that the result could not be read in our favour afterwards.

- **Question:** does DPO add a gain on Turkish constrained answers *beyond* plain SFT on the same chosen answers, without hurting the capabilities already
  in the SFT model (math, tool calling, Turkish grammar and reading)?
- **Design:** three arms from the same parent (the SFT model, the SFT control, the DPO model), 700 held-out prompts, 4 samples each, two seeds, one metric (all
  constraints passed per prompt, paired bootstrap over prompts), a guard suite, and a blind read of 40 answers for reward hacking.

| Pre-registered rule | Result |
|---|---|
| 1. DPO beats the SFT control by at least +3 points, interval above 0, both seeds | **pass** (+26.2 and +23.1) |
| 2. DPO beats the SFT model it is based on by at least +3 points, both seeds | **pass** (+33.0 and +31.5) |
| 3. Length and style: mean words within 0.8-1.25 of the control; very short answers at most 5% | **fail**: answers are about 22% shorter than the control's (72 vs 93 words, ratio 0.78); very short answers 5.6% in seed 101 (limit 5%), 4.9% in seed 102 |
| 4. Guards: lower end of the paired interval of every guard above -2 points | **fail as written**: the small test sets make the intervals too wide to prove it, though no guard fell by more than 3.3 points and the SFT control moves the same way |
| 5. Blind read of 40 answers finds no reward hacking | pass on an AI-made read (not an independent human check) |
| 6. Run integrity (finite loss, exact adapter reload) | pass |

The rules say a model must pass 1 to 5 for a headline release. It did not, so we are **not** presenting it as a better Turkish model. We publish it because
the rest of the evidence is good (large gain over a matched control, no regression beyond noise, no hacking found, same gain on training and held-out
prompts), with the failed rules shown here. Per-guard intervals and all other results are in the experiment folder linked below.

## Model details

| | |
|---|---|
| Based on | [`cbarkinozer/LFM3-1.7B-Turkish-SFT`](https://huggingface.co/cbarkinozer/LFM3-1.7B-Turkish-SFT), commit `6e4f0b7658b115a28da971f82ff4009f63bed612` |
| Data | 4,012 preference pairs built from that model's **own samples** (8 per prompt): chosen = an answer that passes every code check, rejected = one that fails. No other model and no model judge. |
| Method | LoRA (rank 16), loss = DPO (beta 0.05) + SFT on the chosen answers, 1 epoch, learning rate 2e-5; adapter merged into the parent, bfloat16 |
| Control | the same trainer with the DPO weight set to 0 (SFT on the same chosen answers), same seeds |
| Released seed | 101 (the first seed; seed 102 gave the same picture) |
| Weights | merged bfloat16, `model.safetensors` sha256 `a1cd483974896687d52350792c016bd62b016bcb38c68ea7c7242f91360f66dd` |
| Architecture | unchanged from LFM3-1.7B (24 layers: 13 gated short convolutions, 5 sliding-window attention, 6 global attention) |
| License | [LFM Open License v1.0](https://huggingface.co/LiquidAI/LFM3-1.7B/blob/main/LICENSE), same as the original model |

Code, rules and results: `cbarkinozer/llm-bender-lab`, `experiments/preference-rl/lfm3-1.7b/exp-006-dpo-code-checked-turkish`.

## What is and is not claimed

Claimed: better Turkish instruction following **with verifiable constraints of the kinds listed above**, measured with code checks on prompts of the same style as
the training prompts.

Not claimed: general instruction following (IFEval did not improve), better Turkish writing, factual accuracy, English constraint following (not measured; all
training and test prompts are Turkish), or that people prefer the answers (no human preference test). The checks that score the answers are the same nine
checkers that built the training pairs, so part of the gain is learning those checkers.

## Overfit and leak checks

The gain over the control is the same on 300 training prompts (+26.4) as on held-out prompts (+26.2), and the same on training prompts that had pairs and
those that had none. Overlap with the training answers is 0.03% of 8-grams. We also checked for keyword stuffing (repeating a required word to pass a "must include" check): this model repeats such words less than the SFT model, not more (answers using the required word 4 or more times: 33.7% against 47.0%).

## Limitations

- Answers are **shorter** than the SFT model's. For prompts without a length limit this may or may not be what you want.
- The gain is measured on the constraint types seen in training. Other constraint types and general instruction following did not improve.
- Free Turkish writing quality was not measured here and stays the weak point of the SFT model: it can invent words and get facts wrong.
- One sampling temperature (0.7) in the held-out test, thinking off. Thinking mode was not tested for this skill.
- Two seeds of one configuration, picked on a small dev sweep.
- Same size limits as the original: not recommended for agentic coding, long multi-step reasoning or knowledge-heavy tasks.

## Inference

The model keeps the original chat template. Thinking is on by default; pass `enable_thinking=False` to turn it off (the constraint results above are thinking off).
It uses custom code, so `trust_remote_code=True` is needed.

```python
from transformers import AutoModelForCausalLM, AutoTokenizer
repo = "cbarkinozer/LFM3-1.7B-Turkish-DPO-Constraint-Following"
tok = AutoTokenizer.from_pretrained(repo)
model = AutoModelForCausalLM.from_pretrained(repo, trust_remote_code=True, dtype="bfloat16", device_map="auto")
msgs = [{"role": "user", "content": "Mevsimlerin neden oluştuğunu en fazla 60 kelimeyle açıkla. Selamlama kullanma."}]
inputs = tok.apply_chat_template(msgs, add_generation_prompt=True, return_tensors="pt", return_dict=True,
                                 enable_thinking=False).to(model.device)
out = model.generate(**inputs, max_new_tokens=400, do_sample=True, temperature=0.7)
print(tok.decode(out[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True))
```

No GGUF files are provided.

## Citation

If you use this model, please cite it as:

```bibtex
@misc{cbarkinozer2026constraintfollowing,
  author       = {cbarkinozer},
  title        = {LFM3-1.7B-Turkish-DPO-Constraint-Following: DPO on code-checked Turkish constraint prompts, on top of an SFT model},
  year         = {2026},
  publisher    = {Hugging Face},
  howpublished = {\url{https://huggingface.co/cbarkinozer/LFM3-1.7B-Turkish-DPO-Constraint-Following}}
}
```
