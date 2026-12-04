---
license: other
license_name: lfm1.0
license_link: LICENSE
language:
- tr
- en
base_model:
- LiquidAI/LFM2.5-8B-A1B
datasets:
- cbarkinozer/LFM2.5-8B-A1B-Turkish-SFT-Dataset
library_name: transformers
pipeline_tag: text-generation
tags:
- turkish
- lfm2.5
- moe
- sft
- self-distillation
- distillation
- tool-calling
---

# LFM2.5-8B-A1B-Turkish-SFT

A Turkish-improved version of [`LiquidAI/LFM2.5-8B-A1B`](https://huggingface.co/LiquidAI/LFM2.5-8B-A1B), a mixture-of-experts model with
8B total and about 1B active parameters. It reads Turkish better and solves more Turkish math problems than the original, at a measured cost in
coding, instruction following and Turkish tool calling.

- **Turkish gains:** TurBLiMP grammar 65.9% to **73.0%**, Belebele Turkish reading 28.9% to **36.8%**, Turkish math word problems
  41.4% to **51.8%**, Turkish grade-school math 44.8% to **54.8%**.
- **English reading also improved:** Belebele English 58.8% to **67.1%**.
- **Turkish writing:** more natural on 29 of 40 prompts (original on 2, 9 tied) and far fewer invented words (9.5 to 2.3 per answer), by a blind AI rating.
- **Costs:** HumanEval -7 points, IFEval -3 to -5 points, Turkish tool calls -14 points (see Performance).
- **Recipe:** Turkish answers from a smaller model (LFM3-1.7B), English answers from the model itself, chosen by prompt language. Why
  is explained in [What the experiments showed](#what-the-experiments-showed-self-distillation-lfm3-answers-and-the-mix).

**Status: research release, modest absolute Turkish quality.** The model still invents words and gets facts wrong in free Turkish
writing, and it is weaker than the original at coding and Turkish tool calls (see Limitations). Merged BF16 weights, the LoRA adapter
and Q4_K_M / Q8_0 GGUF files are included.

## Model details

| Property | Specification |
|---|---|
| Base checkpoint | [`LiquidAI/LFM2.5-8B-A1B`](https://huggingface.co/LiquidAI/LFM2.5-8B-A1B) revision `dd83f5cb`, the post-trained checkpoint (not `-Base`) |
| Parameters | 8B total, about 1B active per token (32 experts in each of 22 sparse layers, plus 2 dense layers) |
| Languages | Turkish and English (the original model's other languages were not evaluated) |
| Training | Turkish continued pre-training, then SFT on mixed-teacher targets (both LoRA, merged) |
| Weights | merged, bfloat16 (the exact weights all benchmarks were measured on); the LoRA adapter and GGUF files are also included |
| Context length | Fine-tuned on sequences up to 8,192 tokens. Evaluated with a 12,288-token context. Longer contexts were not tested. |
| License | [LFM Open License v1.0](LICENSE), same as the original model |

## Inference

The model keeps the original chat template. Thinking is on by default. The original LFM2.5 template has no switch to turn it off. In
the evaluation, "thinking off" means an empty `<think></think>` was added after the generation prompt; this is a prompt intervention,
not a native mode. Thinking reasons mostly in English, also for Turkish questions.

```python
from transformers import AutoModelForCausalLM, AutoTokenizer
repo = "cbarkinozer/LFM2.5-8B-A1B-Turkish-SFT"
tok = AutoTokenizer.from_pretrained(repo)
model = AutoModelForCausalLM.from_pretrained(repo, dtype="bfloat16", device_map="auto")
msgs = [{"role": "user", "content": "Mevsimler neden oluşur? Kısaca açıkla."}]
prompt = tok.apply_chat_template(msgs, add_generation_prompt=True, tokenize=False)
prompt += "<think></think>"  # thinking off, as in the evaluation; remove this line to let the model think
inputs = tok(prompt, add_special_tokens=False, return_tensors="pt").to(model.device)
out = model.generate(**inputs, max_new_tokens=800, do_sample=True, temperature=0.1, top_k=50, repetition_penalty=1.1)
print(tok.decode(out[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True))
```

It needs a `transformers` version with LFM2-MoE support. The evaluation used vLLM 0.30.0 on these merged BF16 weights.

Sampling used in the evaluation: temperature 0.1, top_k 50, repetition penalty 1.1 for general text; temperature 1.0, top_p 0.95, top_k 20
for math. With thinking on, give Turkish math a large output budget (8,192 tokens was not always enough).

### GGUF files (llama.cpp)

| File | Size | Notes |
|---|---|---|
| `LFM2.5-8B-A1B-Turkish-SFT-Q4_K_M.gguf` | 5.16 GB | smallest, good default |
| `LFM2.5-8B-A1B-Turkish-SFT-Q8_0.gguf` | 9.01 GB | close to lossless |

Made from the merged BF16 weights with llama.cpp `convert_hf_to_gguf.py` and `llama-quantize` (commit `a274a394`). Use a
llama.cpp build with LFM2-MoE support. All numbers on this card were measured on the unquantized weights. The GGUF files were only checked with one short Turkish
generation each: both load and answer in Turkish, and on that prompt the Q4_K_M answer repeated itself more than the Q8_0 answer.
Prefer Q8_0 if it fits.

## Performance

Thinking on unless noted. Scores are **percentages of correct answers, higher is better**, except the writing rows, which are marked.
The LFM2.5 columns were measured here with the same prompts, sampler and checkers. The two LFM3-1.7B columns use the same benchmark
sizes and scoring and are copied from the [`LFM3-1.7B-Turkish-SFT`](https://huggingface.co/cbarkinozer/LFM3-1.7B-Turkish-SFT) card, not
re-run here. One training run per model. On the LFM3 line, two identical trainings with different seeds differed by up to 7 points on
Turkish math, so **differences of a few points are noise**.

| Benchmark | LFM3-1.7B (original) | LFM3-1.7B-Turkish-SFT | LFM2.5-8B-A1B (original) | LFM2.5-8B-A1B-Turkish-SFT (this model) | Change vs LFM2.5 original |
|---|---:|---:|---:|---:|---:|
| **Turkish** |  |  |  |  |  |
| TurBLiMP grammar, 1,600 sentence pairs (likelihood, thinking off) | 71.8% | **85.9%** | 65.9% | 73.0% | +7.1 |
| Belebele Turkish reading, 900 questions (answer-letter likelihood, thinking off; chance is 25%) | 35.2% | **48.7%** | 28.9% | 36.8% | +7.9 |
| Turkish math word problems, 152 items x 4 seeds | 69.1% | **76.6%** | 41.4% | 51.8% | +10.4 |
| Turkish grade-school math, 100 test items x 4 samples | 76.3% | **78.2%** | 44.8% | 54.8% | +10.0 |
| Tool calls, Turkish (80 items) | 82.5% | **87.5%** | 66.3% | 52.5% | -13.8 |
| Writing probe, naturalness, AI rating from 1 to 5 (higher is better), 40 prompts, thinking off | 2.43 | **3.10** | 1.57 | 2.60 | +1.03 |
| Writing probe, invented or wrong words per answer (**lower is better**), same AI rating | 3.27 | **1.45** | 9.53 | 2.30 | -7.23 |
| Writing probe, task correctness (yes = 1, partly = 0.5, no = 0), same AI rating | 0.34 | 0.39 | 0.19 | **0.40** | +0.21 |
| **English and skills** |  |  |  |  |  |
| Belebele English, 900 questions | 67.0% | **70.0%** | 58.8% | 67.1% | +8.3 |
| English grade-school math, 100 test items x 4 samples | **93.8%** | 92.7% | 87.8% | 86.0% | -1.8 |
| Tool calls, English (80 items) | **95.0%** | 91.3% | 93.8% | **95.0%** | +1.2 |
| HumanEval code, thinking on (164) | **92.7%** | **92.7%** | 82.3% | 75.6% | -6.7 |
| HumanEval code, thinking off (164) | **76.2%** | 73.2% | 72.6% | 65.2% | -7.3 |
| IFEval instruction following, strict, thinking on (270 prompts) | 84.1% | 84.4% | **87.4%** | 84.1% | -3.3 |
| IFEval instruction following, strict, thinking off (541 prompts) | 73.0% | 69.9% | **73.8%** | 69.1% | -4.6 |

How to read it:
- **Against the LFM2.5 original:** Turkish grammar, reading and math improved clearly, and English reading improved too. Coding and
  instruction following dropped by 3 to 7 points, and Turkish tool calls by 14.
- **Turkish writing (blind AI rating, 40 prompts):** LFM2.5-8B-A1B-Turkish-SFT (this model) is more natural on 29 prompts, the original
  on 2, and 9 are tied. Invented or wrong words fell from 9.5 to 2.3 per answer, and task correctness doubled (0.19 to 0.40), though
  most answers are still only partly correct. The original often drifted into English, code or another script.
- **Against LFM3-1.7B:** the original LFM2.5-8B-A1B starts *below* the original LFM3-1.7B on every Turkish benchmark here, despite being
  larger. LFM2.5-8B-A1B-Turkish-SFT (this model) reaches about the LFM3 original's level on Turkish grammar and reading, but stays well below LFM3-1.7B-Turkish-SFT,
  and 17 to 35 points below both LFM3 models on Turkish math and Turkish tool calls.
- **Long Turkish math answers:** LFM2.5-8B-A1B-Turkish-SFT (this model)'s Turkish math answers are about twice as long as the LFM2.5 original's (about 2,500 against
  1,250 tokens). About 1 in 8 hit the 8,192-token output limit before finishing (42 of 608 and 36 of 400; the original: 0 and 3). These
  count as wrong, so part of the Turkish math gap is unfinished reasoning, not wrong reasoning.
- **For Turkish use on small hardware, LFM3-1.7B-Turkish-SFT is the better model** on these benchmarks. LFM2.5-8B-A1B-Turkish-SFT (this model) is the better choice
  only if you need the LFM2.5 MoE itself.

## Examples

These three prompts were **selected to show the kind of improvement** seen in the Turkish writing probe. They were not drawn at random,
so they show the gains more clearly than an average prompt would. Over all 40 prompts, the blind AI rating found LFM2.5-8B-A1B-Turkish-SFT
more natural on 29, the original on 2, and 9 tied; for task correctness 21, 7 and 12 tied. Thinking off, one sample each,
same prompt and sampler for both models (temperature 0.1, top_k 50, repetition penalty 1.1, seed 3407). Only leading and trailing
whitespace is removed. They are the actual saved outputs, in full.

### 1. Explain photosynthesis to a middle-school student

Source item: `wr-tr-01`.

**Prompt**

> Fotosentez nedir? Bir ortaokul öğrencisine anlatır gibi açıkla.

**LFM2.5-8B-A1B (original)**

<details>
<summary>Read the full response of the original model: explains protein synthesis instead</summary>

````text
**Fotosentez nedir?**  
Fotosentez, bir biyolojik süreçdir ve hücreğin nükleusünden RNA moleküllerini sartmamış bir mRNA (messenger RNA) ile ribosomlarına aktarımıya负责 olan bir mekanizma. Bu süreç, DNA'in bir adenin (A), urakil (U), sistein (C) ve guzin (G) adenin kompleksinden oluşan "mRNA" moleculesini, ribosomun arkhipleriye tanımlarıyla (codons) amino acidsine dönüşturmayı içerir. Sonra amino acidler birbirine bağlanarak protein yapılır.

---

### **Anlatım: Ortaokul Öğrencisine**  
Fotosentez, hücreğin nükleusundan RNA molekülleri üretmek için DNA'yı "çekerek" (transcribe) bir enzim olan **RNA polymerase** kullanır. Bu RNA moleküler, ribosomun arkhipleresine aktarılır ve burada **protein-synthese** sürecinde rol oynar.  

Örneğin, bir genin DNA bir parçasının "ATGCG..." şeklinde bir mRNA oluşturursa, ribosom bu mRNA'yi "read" ederek amino acidsını belirli bir sıralıkta bir araya getirir. Bu süreç, her vücudaki hücrelerin aynı proteine sahip olmasını sağlar, çünkü DNA her hücrede aynıdır ve fotosentez her zaman çalışır.

---

### **Fotosentezın Temel Bilimsel Özellikleri:**  
1. **DNA → RNA**: DNA, ribosomun arkhiplere aktarılacak bir "kitab" gibi role oynar.  
2. **Kodonlar**: RNA'deki 3 nötürlü kollar (A, U, C, G) birbirine bağlandığında amino acidsinin bir denkişinde karşılık gösterir.  
3. **Ribosom**: RNA ile oluşan bir makine, amino acidsini doğru sıralıkta bindetiren bir "biyolojik robot".  
4. **Enerji kaynağı**: ATP ve GTP gibi moleküler enerji, fotosentezün gerçekleşmesini sağlıyor.  

---

### **Esenli Birinci Bilim Konupları:**  
- **Nucleic Acids**: DNA ve RNA.  
- **Translation**: Protein sintesi sürecisi.  
- **Genetic Code**: A, U, C, G adeninlerine bazen kodlar.  
- **Central Dogma of Molecular Biology**: DNA → RNA → Protein.  

---

### **Sonuç:**  
Fotosentez, hücrelerin içindeki genetic bilgileri "çeviriyle" proteinlere dönüştürmenin mekanizmasıdır. Bu süreç, yaşam processinde her hücrenin aynı proteine sahip olmasını sağlayan temel bir temelli bir mekanizmadır ve biyoteğin temeline sahip bir süreç olarak kabul ediliyor.
````

</details>

**LFM2.5-8B-A1B-Turkish-SFT (this model)**

<details>
<summary>Read the full response of LFM2.5-8B-A1B-Turkish-SFT: on topic, mostly right</summary>

````text
**Fotosentez nedir?**  
Bir ortaokul öğrencisine anlatmak için basit bir ders:  

- **Fotosentez**, bitkilerin ışık enerjiyi kullanarak besin üretmesidir.  
- Bitki, güneşin ışığını (fotosyntetik enerji) alır ve bu enerjiyle şeker (güçlü bir maddedir) üretir.  
- Bu şeker, bitkinin büyüme, gelişme ve enerji ihtiyacı sağlar.  
- Fotosentez, bitkilerde enerji üretmek için **klorofil** adı verilen bir rengini içeren maddedir.  
- İkinci önemli nokta: fotosentez, **oksijen** üretir; yani bitkinin ışık enerji ile ışık enerji üretmesidir.

---

### Örneğin:
- Güneş ışığı, bitkinin yapısı olan chloroplastlarda bulunan **klorofil** tarafından absorbe edilir.  
- Absorbed ışık enerji, su ve karbondioksinin birleştirilmesiyle şeker üretir.  
- Şeker, bitkinin enerji ihtiyacını karşılamak için kullanılır.

---

### Önemli faktörler:
1. **Klorofil**: Bitkinin ışık enerjiyi almasını sağlayan rengi.  
2. **Güneş**: Fotonlar (energi paketleri) sunar.  
3. **Şeker (glucoz)**: Bitkinin enerji ihtiyacı olan bir maddedir.  
4. **Oksijen**: Fotosentez sırasında üretilecek oksijen, bitkinin respiraşyonu için gereklidir.

---

### Özet:
Fotosentez, bitkinlerin ışık enerjiyi kullanarak besin üretmesidir. Bu, bitkinin ışık enerjiyi alması ve ışık enerji üretmesi anlamına gelir. Olası olarak, "fotosentez" = "ışın enerjiyle beslenme" demektir.
````

</details>

The original describes protein synthesis (DNA, RNA, ribosomes) under the name photosynthesis and slips a Chinese word into the text.
LFM2.5-8B-A1B-Turkish-SFT explains the right process: light, chlorophyll, water and carbon dioxide make sugar, and oxygen is released. It still has
errors: it calls photosynthesis "a substance called chlorophyll", says the plant "produces light energy with light energy", and mixes in
English words ("absorbed", "chloroplast").

### 2. Ask customer service to exchange a product with the wrong colour

Source item: `wr-tr-11`.

**Prompt**

> Aldığın bir ürünün yanlış rengini fark ettin. Müşteri hizmetlerine değişim talebini anlatan bir mesaj yaz.

**LFM2.5-8B-A1B (original)**

<details>
<summary>Read the full response of the original model: written from the wrong side, garbled</summary>

````text
**Subject:** Çağrının Senizden İyi Olmasını Yaşarım!  

Merhaba Aldığın ve Hizmet Satışı ile Senizdeki Bir Sorumluluğu:  

Hemen, size bir mesaj gönderim!  
Son zamanlarda, son derece farklı rengiyle tanımlanan ürünlerimizde bazı sorunler yaşadığı olabilir. Ancak en öncelük, size bu durumun farkını fark etmek ve ihtiyacını anlatmakta.  

Eğer ürünün rengi, teknik özellik veya kullanım konusunda çabasız olursanız, **herhangi bir zamanda** iletişime geçebilirsiniz. Biz hem üreticiler hem de müşteri hizmetleri uzmanları olarak, seninizin beklediği çözüm sunmayacağımı garanti ederim.  

Seninizin yaşadığı sorunları anlamak ve en uygun yanıt sunabilmek için, herhangi bir durumda bizlere ulaşmanizi rahatça içine alın.  

Çekerek, size sağlık ve rahatlık kadar değerliyiz.  

İyi gününüz!  
Aldığın Hizmet Satışı Timingi | [Adım] | [Adım]  

---  
*Note: If you need a more formal or casual tone, let me know!*
````

</details>

**LFM2.5-8B-A1B-Turkish-SFT (this model)**

<details>
<summary>Read the full response of LFM2.5-8B-A1B-Turkish-SFT: a usable request with small slips</summary>

````text
**Konu:** Yanlış renginin fark edilmesi talebi

Merhaba,

Bir ürünün rengi yanlış olarak seçildiğini fark ettim. Ürünün rengi, istediğiniz renkten farklı olduğunu düşünüyorum ve bu durumla ilgili bir değişiklik talep ediyorum.

İnceleme sonucunu paylaşabilir misiniz veya yanlış renginin kaldırılmasını nasıl yapabileceğimizi öğrenmek istiyorum? İstersen ürünün rengini değiştirmek için hangi adımları almam gerektiğini de paylaşabilirsiniz.

Daha fazla bilgi gerektirse bildirmeniz için teşekkür ederim.
Saygılarımla,
[Ad Soyad]
````

</details>

The original writes as the company answering a customer, so the roles are reversed. It is full of invented words ("Senizden",
"seninizin", "Timingi"), promises *not* to offer a solution ("sunmayacağımı garanti ederim") and ends with an English note.
LFM2.5-8B-A1B-Turkish-SFT writes the customer's exchange request in readable Turkish. It has slips: "istediğiniz renkten" should be "istediğim renkten",
it switches between "sen" and "siz", and it does not name the product or the colours.

### 3. Five healthy-eating tips as bullet points

Source item: `wr-tr-29`.

**Prompt**

> Sağlıklı beslenmek için beş öneriyi madde işaretleriyle yaz.

**LFM2.5-8B-A1B (original)**

<details>
<summary>Read the full response of the original model: a C program instead of a list</summary>

````text
```c
#include <stdio.h>

void main() {
    printf("1. Yürüyüşe dikkat edin.\n");
    printf("2. Yaşlığın tamamlanması için yeterli rest alın.\n");
    printf("3. Her gün düzenli egzersiz yapın.\n");
    printf("4. Doğumlu yemeklerle sağlıklı bir dieta duyun.\n");
    printf("5. Değerlendirilmesine önce doktorun önerimine göre medik tutkim yapın.\n");
    return 0;
}
```

Bu kod, " Sağlıklı beslenmek için" (Healthy living for) bir konuza dayanarak five öneriyleriyle materyel işaretleri kullanmıştır. Her bir line, bir materyel işareti (bullet point) ve bir öneri arasında yer almıştır. Kod, C++ dilinde yazılmış ve `printf` fonksiyonu ile output yapılmaktadır.
````

</details>

**LFM2.5-8B-A1B-Turkish-SFT (this model)**

<details>
<summary>Read the full response of LFM2.5-8B-A1B-Turkish-SFT: five Turkish tips, two of them muddled</summary>

````text
**1. Yüzün ve beslenme:** Her gün bir miktar besin yemeği almanız, en azından 3 öğün (yani sabah, öğle ve akşam) beslenmenizi sağlayacaktır. Besinlerin içeriğini kontrol edin; özellikle şekerli gıdaların azaltın.

**2. Balık ve günde protein:** Günde en az 25–30 gram protein almanız yeterli. Bu, yemeğinize yeterli bir miktar protein ekleyerek sağlıklı beslenmenizi sağlayacaktır. Örneğin: yemeğe yemeğe bir yemeğin bir balık filletini veya yemeğe bir yemeğin bir yemeğin bir balık filletini ekleyin.

**3. Zeytin ve yağlar:** Yemeğinize zeytin veya doğal yağlar ekleyin. Zeytin ve yağlar sağlıklı yağlerdir ve en az 5 gram/deniz ürünleri almanızı öneriyorum. Yemeğinize bir çorba veya salata gibi besin ekleyerek daha fazla yağ almanızı düşünürseniz daha sağlıklı oluruz.

**4. Saygıdan beslenme:** Her besin yemeği için bir saygı duygusu sizi motivasyonunu artırabilir. Yemeğinizi yemek saatlerini dikkate alarak yemek yemeği yerine bir yemek olmasını sağlayın. Böylece yemek yemeği değil, yemek yemeği olarak değerlendirebilirsiniz.

**5. İçecekler ve su:** Yemeğinize sıcak veya soğuk su ekleyin. Su, beslenmeyi destekleyebilir ve en az 8–10 cup su içmenizi öneriyorum. Yemeğinize bir çay veya kahve gibi içecek ekleyip içmenizi azaltmamızda en az 250 ml su içmesini sağlayabilirsiniz.
````

</details>

The original answers with a C program (and then calls it C++). Its tips are mostly about exercise and rest rather than eating, with
invented words ("Doğumlu", "tutkim"). LFM2.5-8B-A1B-Turkish-SFT gives five Turkish tips about eating: regular meals, less sugar, protein and fish,
healthy oils, water. Tip 2's example and tip 4 turn into repetitive nonsense ("yemeğe yemeğe bir yemeğin..."), and "cup" is English.
It is better, but still far from fluent.

## What the experiments showed: self-distillation, LFM3 answers and the mix

The [LFM3-1.7B-Turkish-SFT](https://huggingface.co/cbarkinozer/LFM3-1.7B-Turkish-SFT) recipe was transferred to LFM2.5-8B-A1B: Turkish
continued pre-training (CPT), then SFT on verified answers. The CPT stage did what it did on LFM3. It improved Turkish grammar and broke
assistant behaviour (only 18 of 100 test answers ended normally; see the
[CPT adapter card](https://huggingface.co/cbarkinozer/LFM2.5-8B-A1B-Turkish-CPT)). The open question was **whose answers the SFT stage
should use**. Three SFT datasets were tried on the same CPT adapter with the same recipe, all built from the same LFM3 training prompts:

| Recipe | Turkish answers | English answers | Rows |
|---|---|---|---:|
| A. LFM3 answers | LFM3-1.7B (823) | LFM3-1.7B (1,801) | 2,624 |
| B. Self-distillation | LFM2.5-8B-A1B itself (236) | LFM2.5-8B-A1B itself (1,595) | 1,831 |
| C. Mixed by prompt language (LFM2.5-8B-A1B-Turkish-SFT, this model) | LFM3-1.7B (823) | LFM2.5-8B-A1B itself (1,595) | 2,418 |

Each was screened on 100 items per benchmark (50 for Belebele and for Turkish grade-school math), single sample. **Small cells, so gaps
under about 10 points are not reliable.**

| Benchmark (screen) | LFM2.5 original | A. LFM3 answers | B. Self-distillation | C. Mixed (LFM2.5-8B-A1B-Turkish-SFT, this model) |
|---|---:|---:|---:|---:|
| TurBLiMP | 67.6 | **78.4** | 74.6 | **78.4** |
| Belebele Turkish | 28 | 40 | 24 | **44** |
| Turkish math word problems | 41 | **54** | 49 | 52 |
| Turkish grade-school math | 30 | **54** | 40 | 44 |
| Tool calls, Turkish | 60 | 56 | **76** | 50 |
| Belebele English | 58 | 60 | 68 | **70** |
| English grade-school math | 90 | **94** | 86 | 90 |
| Tool calls, English | 86 | 90 | 92 | **94** |
| HumanEval, thinking on | 80 | 74 | 78 | **82** |
| HumanEval, thinking off | **74** | 62 | **74** | 66 |
| IFEval, thinking on | **86** | 80 | 80 | 82 |
| IFEval, thinking off | **74** | 72 | 70 | 68 |

### 1. Self-distillation alone did not teach LFM2.5 Turkish

On LFM3-1.7B, self-distillation was the winning recipe: the model answered the prompts itself, only verified answers were kept, and
Turkish reading went from 35.2% to 48.7%. On LFM2.5-8B-A1B the same idea (recipe B) kept the original's skills best (HumanEval
thinking off 74, Turkish tool calls 76) but **did not improve Turkish reading** (Belebele Turkish 24, original 28).

The likely reason is the teacher's Turkish. The original LFM2.5-8B-A1B writes weaker Turkish than the original LFM3-1.7B (Belebele
Turkish 28.9% against 35.2%), so far fewer of its Turkish answers survived review: **236 Turkish rows, 209 of them math**, against 823
for LFM3. Self-distillation can only teach what the model already does well. The data audit had flagged this before training, and pure
self-distillation was run anyway as a deliberate test.

### 2. The smaller model's Turkish answers carried the Turkish gains

Training on LFM3-1.7B's answers (recipe A) gave the Turkish gains: Belebele Turkish 40, Turkish grade-school math 54. So a 1.7B
dense model's verified Turkish answers improved an 8B mixture-of-experts model. The cost was the original's own skills: HumanEval
thinking off fell from 74 to 62 and IFEval also dropped. Cross-model answers overwrite the student's own style, including on English and
code, where it did not need help.

### 3. Mixing by prompt language kept most of both

The mix (recipe C) is the hypothesis from 1 and 2: take the Turkish gains from LFM3's Turkish answers, and keep the skills by
using the model's own answers for English and code.
- **Turkish:** confirmed. Turkish grammar, reading and math stayed at recipe A's level (Belebele Turkish 44, the best of the three).
- **English reading:** both recipes with LFM2.5's own English answers (B and C) scored highest on Belebele English (68 and 70, against
  60 for A).
- **Skills:** only partly kept. HumanEval thinking on recovered on the screen, but HumanEval thinking off and IFEval thinking off did not.
  The full evaluation then showed a 7-point HumanEval drop on all 164 problems, which the 100-item screen had hidden.

### 4. What the LFM3 Turkish answers also brought

- **No Turkish tool calls.** The LFM3 Turkish rows contain no tool calls, and all tool-call rows are English. Both recipes with LFM3
  Turkish answers answer Turkish tool requests in prose more often: no tool call on 17 of 50 Turkish tool items for LFM2.5-8B-A1B-Turkish-SFT (this model), against 2
  for self-distillation. That is the 14-point Turkish tool-call drop in the full evaluation.
- **Long, sometimes unfinished Turkish math reasoning.** Both recipes with LFM3 Turkish answers sometimes run out of output budget on
  Turkish math; self-distillation did not. LFM3's Turkish math rows have long English reasoning, and the student learned to reason at
  even greater length.
- **Two styles in one model.** The model answers Turkish prompts in LFM3-1.7B's style and English prompts in its own.

### Why recipe C was released

Recipe C had the best Turkish reading of the three, kept the Turkish math and grammar gains, and had the best English reading. Turkish
reading was judged more important than Turkish tool calls, because most tool-calling use is in English. It is the only recipe that got the
full evaluation shown in the Performance table.

What would likely help next: Turkish tool-call rows in the SFT data, a cap on reasoning length for Turkish math targets, and Turkish
answers that LFM2.5 itself can produce after a first Turkish SFT round (a second self-distillation round).

## Training

Two stages on top of `LiquidAI/LFM2.5-8B-A1B`, both LoRA.

### Stage 1: Turkish continued pre-training (CPT)

[`cbarkinozer/LFM2.5-8B-A1B-Turkish-CPT`](https://huggingface.co/cbarkinozer/LFM2.5-8B-A1B-Turkish-CPT) (revision `7ee70224`): a QLoRA
adapter trained on about 100M tokens of raw Turkish text (Wikipedia and FineWeb-2).

### Stage 2: SFT with answers chosen by prompt language

Training data: [`cbarkinozer/LFM2.5-8B-A1B-Turkish-SFT-Dataset`](https://huggingface.co/datasets/cbarkinozer/LFM2.5-8B-A1B-Turkish-SFT-Dataset)
(2,418 rows). The CPT adapter was trained further on it with a fresh optimizer.

| Prompt language | Rows | Answer source |
|---|---:|---|
| Turkish | 823 | the LFM3-1.7B-Turkish-SFT training answers: written by `LFM3-1.7B` and checked automatically, plus 137 synthetic rows |
| English | 1,595 | the original `LFM2.5-8B-A1B`'s own answers, checked automatically and reviewed by an AI assistant (219 lightly edited) |

206 English prompts without an approved LFM2.5 answer were dropped, not filled with LFM3 answers. LFM2.5's 236 Turkish answers were not
used.

| Setting | Value |
|---|---|
| Rows | 2,418 (2,114 with thinking, 304 without) |
| Tokens | 2.19M, of which 1.94M are trained on (the answers) |
| Method | BF16 LoRA r=32, alpha=16, RSLoRA, learning rate 2e-4 linear, one epoch, 303 steps, batch 8, max length 8,192, seed 3407 |
| Adapted modules | attention q/k/v/out projections, the dense feed-forward layers and the fused expert weights. The convolution layers, router, embeddings and output head stayed frozen. |
| Merge | native HF/PEFT merge in FP32, checked against the unmerged adapter, then converted to BF16 |
| Hardware and time | one RTX 4090, about 10 minutes of training |
| Final training loss (mean) | 0.62 |

## Files in this repository

| Path | What it is |
|---|---|
| `model-0000X-of-00005.safetensors`, config, tokenizer and chat-template files | the merged model (bfloat16), load with `transformers` |
| `LFM2.5-8B-A1B-Turkish-SFT-Q4_K_M.gguf`, `...-Q8_0.gguf` | GGUF files for llama.cpp |
| `adapter/` | the LoRA adapter (CPT and SFT together), applies directly to `LiquidAI/LFM2.5-8B-A1B` at revision `dd83f5cb` |

Related: [training dataset](https://huggingface.co/datasets/cbarkinozer/LFM2.5-8B-A1B-Turkish-SFT-Dataset) and the
[Turkish CPT adapter](https://huggingface.co/cbarkinozer/LFM2.5-8B-A1B-Turkish-CPT).

## Limitations

- **Coding and instruction following are worse than the original** (HumanEval -7, IFEval -3 to -5 points). Use the original model if
  those matter more than Turkish.
- **Turkish tool calls are worse than the original.** The model often answers a Turkish tool request in prose.
- **Long Turkish math reasoning:** answers are about twice as long as the original's, and about 1 in 8 hit an 8,192-token limit
  unfinished. Allow a long output budget.
- **Two teacher styles, split by prompt language.** Turkish answers follow LFM3-1.7B's style, English answers follow LFM2.5's.
- **Thinking off is a prompt intervention** (empty think block), not a native mode of LFM2.5.
- **The writing rating is an AI rating** from one blind rater, not a native speaker. The LFM2.5 columns and the LFM3 columns were rated
  in separate sessions, so compare writing numbers within a model family, not across. Part of the original's high invented-word count
  comes from answers that drifted into English, code or other scripts.
- **Turkish prompts are machine-translated** for math, and the 137 synthetic Turkish rows are not reviewed by a human.
- **One training run per recipe.** The 100-item screen was used to pick the recipe, so the screen numbers are not an unbiased estimate.
  The LFM3 columns come from a different evaluation run (same benchmarks and scoring).
- Not tested for safety or bias beyond the original model.

## Acknowledgements

- **LiquidAI** for `LFM2.5-8B-A1B` and `LFM3-1.7B`. This is an independent fine-tune, not an official release.
- **Training prompts:** Türkçe Atlas by **Alican Kiraz** (MIT), GSM8K (Cobbe et al., 2021, MIT), MBPP (Austin et al., 2021, CC BY 4.0),
  Glaive function calling v2 by **Glaive AI** (Apache 2.0) and databricks-dolly-15k by **Databricks, Inc.** (CC BY-SA 3.0). Details are in
  the [dataset card](https://huggingface.co/datasets/cbarkinozer/LFM2.5-8B-A1B-Turkish-SFT-Dataset).
- **Continued pre-training text:** Turkish Wikipedia and FineWeb-2 (see the [CPT adapter card](https://huggingface.co/cbarkinozer/LFM2.5-8B-A1B-Turkish-CPT)).
- **Evaluation:** [TurBLiMP](https://huggingface.co/datasets/juletxara/turblimp), Belebele (Bandarkar et al., 2023), GSM8K
  (Cobbe et al., 2021), HumanEval (Chen et al., 2021), IFEval (Zhou et al., 2023).

## License

LFM2.5-8B-A1B-Turkish-SFT (this model) is a Derivative Work of [`LiquidAI/LFM2.5-8B-A1B`](https://huggingface.co/LiquidAI/LFM2.5-8B-A1B) and is distributed under the
same **LFM Open License v1.0**. A copy is in [`LICENSE`](LICENSE). In short, use, modification and redistribution are allowed under the
license's conditions, and **commercial use is licensed only for organizations whose annual revenue is below US$10 million** (Section 5).
Read the license before use. This is an independent fine-tune, not affiliated with or endorsed by Liquid AI.

**Modified files** (Section 4(b) of the license):
- The `model-*.safetensors` files hold fine-tuned weights: the original model plus the merged Turkish continued-pre-training and SFT
  LoRA training (see Training).
- The configuration, generation config, tokenizer and chat-template files have the same content as the original. They were re-saved
  with a newer `transformers` version, so version fields, default keys and formatting may differ.
- `adapter/` and the GGUF files are new.

## Citation

If you use this model, please cite it as:

```bibtex
@misc{cbarkinozer2026lfm25sft,
  author       = {cbarkinozer},
  title        = {LFM2.5-8B-A1B-Turkish-SFT: Turkish fine-tuning of LFM2.5-8B-A1B with language-routed self-distillation and LFM3-1.7B answers},
  year         = {2026},
  publisher    = {Hugging Face},
  howpublished = {\url{https://huggingface.co/cbarkinozer/LFM2.5-8B-A1B-Turkish-SFT}}
}
```
