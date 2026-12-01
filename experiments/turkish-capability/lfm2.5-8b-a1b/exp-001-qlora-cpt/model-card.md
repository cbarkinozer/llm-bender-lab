---
base_model: LiquidAI/LFM2.5-8B-A1B
base_model_relation: adapter
library_name: peft
pipeline_tag: text-generation
language:
- tr
license: other
license_name: lfm1.0
license_link: LICENSE
tags:
- lfm2.5
- liquid
- moe
- qlora
- peft
- continued-pretraining
- turkish
- research
- transformers
- unsloth
datasets:
- wikimedia/wikipedia
- HuggingFaceFW/fineweb-2
---

# LFM2.5-8B-A1B-Turkish-CPT

Turkish continued-pretraining **QLoRA research adapter** for
[LiquidAI/LFM2.5-8B-A1B](https://huggingface.co/LiquidAI/LFM2.5-8B-A1B),
trained on approximately **100M raw tokens** on one NVIDIA RTX 4090 24GB.
This is an independent experiment by **cbarkinozer**, not a Liquid AI release.

**Main finding:** Turkish text prediction and grammar discrimination improved,
while instruction following, task scores and generation termination deteriorated
severely. This is an intermediate research adapter for possible subsequent
instruction tuning, **not an improved general-purpose Turkish assistant**.

## What is released

The default adapter is the last completed epoch: **99,990,332 raw training tokens**,
100,049,045 shifted supervised tokens, 48,876 packed sequences and 3,055 updates.
Only the final CPT adapter and tokenizer assets are released. Full base weights,
merged weights, optimizer states, raw corpora and benchmark transcripts are excluded.

Starting checkpoint: **`LiquidAI/LFM2.5-8B-A1B`**, revision
`dd83f5cb02aa2938b66bba9a9998d38d0517c1f3`.
This is the instructed/reasoning-tuned checkpoint, **not the `-Base` variant**.
No Turkish SFT, DPO, GRPO or rationale supervision was applied. Training used raw
text, one EOS per document, and all-token causal language-model loss.

The 8B-total/approximately-1B-active MoE has 32 experts in each of 22 sparse
layers, plus two dense layers. All **44 fused expert parameter tensors** were
NF4-quantized and adapter-covered. Routers, embeddings and the output head stayed
frozen. The adapter has **217,710,592 trainable parameters**.

## Language-modeling and grammar results

Lower NLL is better; higher grammar accuracy is better. Before/after loads use
the same NF4 base, BF16 computation and pinned runtime.

| Checkpoint | Wikipedia NLL ↓ | Web NLL ↓ | TurBLiMP macro accuracy ↑ |
|---|---:|---:|---:|
| Starting model, NF4 | 6.8794 | 7.5186 | 64.13% |
| 100M CPT, NF4 + adapter | 2.3584 | 2.6825 | 82.38% |

Grammar improves **18.25 percentage points**. Within-model NLL decreases by
**65.72% on Wikipedia** and **64.32% on web text**. These changes do not measure
equivalent percentages of improvement in overall Turkish ability.

Text evaluation uses 100 held-out Wikipedia and 100 FineWeb2 TEST documents.
Raw text has no inserted BOS/EOS; the first token per document is unscored.
Windows have length 2048 and at most 2047 new targets. NLL is token-weighted:
59,817 Wikipedia and 73,918 web scored tokens. The web cohort is a convenience
sample, not a population estimate.

Grammar uses the same cleaned 1,600-pair TurBLiMP subset as the earlier LFM3
study: 100 pairs for each of 16 phenomena. Score BOS + raw sentence, no EOS,
using summed log probability. The grammatical sentence must score strictly
higher; ties are incorrect. Report the mean of the 16 accuracies. This measures
grammatical discrimination, not free-form correction or writing naturalness.

## Instruction-following and task regressions

Exactly the same historical 100 question IDs as the earlier LFM3 screening:
20 each for GECTurk, TQuAD, Turkish XQuAD, English→Turkish translation and MLSUM-TR.

| Checkpoint | TQuAD F1 ↑ | XQuAD F1 ↑ | Translation chrF ↑ | Summary ROUGE-L ↑ | Normal EOS /100 | Output limit /100 |
|---|---:|---:|---:|---:|---:|---:|
| Starting model | 0.2048 | 0.1642 | 33.51 | 0.0986 | 100 | 0 |
| 100M CPT | 0.0070 | 0.0001 | 0.97 | 0.0092 | 18 | 82 |

F1/ROUGE-L are fractions in [0,1]; chrF uses 0–100. GECTurk exact match is 0 for
both arms; exact match can miss valid alternative corrections. Metrics are not
interchangeable or a pooled accuracy. All capped/failed-to-stop outputs remain
in scoring. Normal EOS does not establish correctness.

Matched LFM2.5 generation: **temperature 0.2, top_k 80, top_p 1.0,
repetition_penalty 1.05**, maximum 4096 new tokens, context 12288, batch size 1,
NF4/BF16, native chat template and native reasoning behavior. Seed is 3407 plus
the original CETVEL500 row index; reused saved rows must match prompt and seed.
Unsloth static generation and compilation are disabled for evaluation; the eager
dynamic-cache path was used identically before/after. Raw reasoning is retained
locally; answer metrics score the final after `</think>`, with unfinished explicit
thinking flagged. No LFM3-specific thinking switch is assumed.

The untouched model was evaluated on all 500 historical questions. The candidate
500 run was interrupted for the owner's time budget, retaining partial outputs.
The final report uses the pre-existing stratified100 IDs, reusing identical
completed rows and generating the missing rows. **No complete candidate500 score
is claimed**, and rows were not selected by observed score.

### Turkish writing probe

| Measure | Starting model | 100M CPT |
|---|---:|---:|
| Prompts | 40 | 40 |
| Automatic constraints passed | 10/12 | 0/12 |
| Normal EOS | 40/40 | 5/40 |
| Output limit | 0/40 | 35/40 |
| Mean final-answer words | 103.95 | 1549.65 |

Constraint checks are not a naturalness score. Limited agent-assisted inspection
found unrelated news/promotional prose, repeated claims and failure to answer the
requested task. For example, a photosynthesis explanation became repetitive family
communication prose. No independent human or blind preference rating is claimed.

## Context: previous LFM3 CPT study

Reference: [cbarkinozer/LFM3-1.7B-Turkish-CPT](https://huggingface.co/cbarkinozer/LFM3-1.7B-Turkish-CPT).

| Model | Grammar before → after 100M | Gain |
|---|---|---:|
| LFM3-1.7B, BF16 LoRA | 71.75% → 86.81% | +15.06 pp |
| LFM2.5-8B-A1B, NF4 QLoRA | 64.13% → 82.38% | +18.25 pp |

LFM2.5 gains more from a lower starting point; **LFM3 has the higher final grammar
score**. Both studies observed severe assistant regressions after raw-text CPT.
The LFM3 generation preset differs (temperature0.1/top_k50/rp1.1, BF16 vLLM,
thinking disabled, batch4, loop guard and timeout). Cross-model generation is
context, not a controlled ranking. Model architecture, tokenizer, precision,
adapter rank, schedules and filtering also differ. LFM3 used a cumulative
10M→50M→100M trajectory; LFM2.5 used a fresh single100M run. Do not rank models
by raw token NLL across different tokenizers or interpret this as a causal MoE,
quantization or model-size ablation.

## Data and training recipe

- Turkish Wikipedia `20231101.tr`, revision
  `b04c8d1ceb2f5cd4588862100d08de323dccfbaa`: the original 3,000 training IDs,
  **2,201,862 raw tokens**.
- FineWeb2 `tur_Latn` TRAIN, revision
  `af9c13333eb981300149d5ca60a8e9d659b276b9`: four pinned shards
  `data/tur_Latn/train/000_00000.parquet` through `000_00003.parquet`,
  **97,788,470 raw tokens**. Wikipedia is approximately 2.20% of raw tokens.

Source links: [Wikipedia](https://huggingface.co/datasets/wikimedia/wikipedia),
[FineWeb2](https://huggingface.co/datasets/HuggingFaceFW/fineweb-2).
The corpus contains **107,589 documents**. Train/dev/test IDs are separate.
Language/prose filters, deduplication, host controls and protected-text overlap
screening were used. Sample review removed nine observed bad rows/7,940 tokens.
Exact and five-word containment screening found no flagged overlap with the frozen
CETVEL500, writing40 or grammar1600 packets, but cannot establish absence of
semantic, paraphrased, translated or upstream-pretraining contamination.

The bounded four-shard sample is news-heavy and contains residual informal,
marketing and dated claims. It is not balanced editorial Turkish or exhaustively
human-certified text. Sampling/filtering details matter; proportions alone do not
reconstruct the corpus. Source text is not redistributed or relicensed here.

| Setting | Value |
|---|---|
| Method | QLoRA raw-text CPT; one epoch |
| Base precision | NF4 double quantization, including all fused experts; BF16 compute |
| Adapter | Rank32, alpha16, RSLoRA, dropout0, no bias training |
| Targets | q/k/v/out projections, convolution in/out, dense w1/w2/w3; fused expert gate_up/down parameters |
| Frozen | Routers, embeddings, output head |
| Context / packing | 2048; wrapped EOS-delimited blocks, masked tail padding |
| Microbatch / accumulation | 1 /16; effective16 sequences |
| Optimizer | AdamW8bit; weight decay0; max grad norm1 |
| Schedule | Cosine; peak LR5e-5; 306 warmup updates (10%) |
| Seed | 3407 |
| Selection | Last completed epoch; no benchmark-driven checkpoint selection |
| Hardware / runtime | One RTX4090 24GB; 196.16 minutes training |
| Peak allocated / reserved | 14,218,506,752 /14,738,784,256 bytes |

Wrapped documents share causal attention and convolution state across EOS; EOS
is a separator, not an attention reset. Training runtime excludes setup,
tokenization, preflight, evaluation and transfers. Smoke, tiny-overfit and
throughput checks passed, including fused expert coverage and finite gradients.

## Loading and inference

**Use the pinned Unsloth/Zoo MoE runtime in `reproducibility/requirements-gpu.txt`.**
This fused-parameter adapter is not a claim of compatibility with every generic
PEFT loader, converter or inference engine. Training/evaluation used PyTorch
2.9.1+cu128, Transformers5.18.0, PEFT0.21.3, bitsandbytes0.49.2, and the exact
Unsloth/Zoo commits in the recipe. See `runtime.json` for package versions.
The reference PyTorch causal-convolution fallback was used. BF16 merged export
and other quantization formats were not evaluated.

```python
import os
os.environ['UNSLOTH_DISABLE_STATIC_GENERATION'] = '1'
os.environ['UNSLOTH_COMPILE_DISABLE'] = '1'
from unsloth import FastLanguageModel  # Import before torch/transformers/PEFT.
import torch
from transformers import BitsAndBytesConfig
from peft import PeftModel
from huggingface_hub import snapshot_download

base_id = 'LiquidAI/LFM2.5-8B-A1B'
revision = 'dd83f5cb02aa2938b66bba9a9998d38d0517c1f3'
adapter = snapshot_download(
    'cbarkinozer/LFM2.5-8B-A1B-Turkish-CPT',
    allow_patterns=['adapter*', 'tokenizer*', 'chat_template.jinja'],
)  # Authenticate with your own HF account for this private repository.
model, tokenizer = FastLanguageModel.from_pretrained(
    model_name=base_id, revision=revision, use_exact_model_name=True,
    max_seq_length=12288, dtype=torch.bfloat16, load_in_4bit=True,
    quantization_config=BitsAndBytesConfig(
        load_in_4bit=True, bnb_4bit_quant_type='nf4',
        bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=torch.bfloat16,
    ),
    device_map={'': 0}, trust_remote_code=False,
    use_gradient_checkpointing='unsloth', attn_implementation='sdpa',
)
model = PeftModel.from_pretrained(model, adapter, is_trainable=False)
model.config.output_router_logits = False
FastLanguageModel.for_inference(model)
model.eval()
prompt = tokenizer.apply_chat_template(
    [{'role': 'user', 'content': 'Fotosentez nedir? Kısaca açıkla.'}],
    tokenize=False, add_generation_prompt=True,
)
inputs = tokenizer(prompt, add_special_tokens=False, return_tensors='pt').to('cuda')
with torch.inference_mode():
    output = model.generate(
        **inputs, do_sample=True, temperature=0.2, top_k=80, top_p=1.0,
        repetition_penalty=1.05, max_new_tokens=256, use_cache=True,
        eos_token_id=model.generation_config.eos_token_id,
        pad_token_id=tokenizer.pad_token_id,
    )
print(tokenizer.decode(output[0, inputs.input_ids.shape[1]:], skip_special_tokens=False))
```

The example's256-token cap is a bounded inspection example, not the4096-token
benchmark protocol. Expect poor assistant behavior and repetitive output.

## Limitations, provenance and license

- One seed and one run; no variance estimate or statistical significance claim.
- Previously inspected diagnostic/development cohorts, not pristine final tests.
- No matched English retention, safety, bias or factuality evaluation. Higher
  grammar accuracy does not establish truthfulness, usefulness or safe deployment.
- No SFT recovery result is available. Such a stage would need its own baseline
  and evaluation; recovery is not guaranteed.
- Safetensor values, adapter shape/count, checksums, and cloud/local copies were
  checked. The final adapter was reloaded and evaluated on the training host.
  Publication adds a pinned base revision to adapter metadata without changing
  tensors. No new GPU reload from the uploaded private repository is claimed.

Liquid AI developed the original model; Wikipedia contributors, FineWeb2/web
authors and benchmark creators retain their respective rights. No affiliation
with or endorsement by Liquid AI is implied. The upstream **LFM Open License
v1.0** is included verbatim as `LICENSE`; it is not Apache/MIT. See its terms.
`NOTICE` identifies this independent modification. Source corpora and benchmarks
retain their upstream terms; they are not redistributed here.

`evaluation/` contains aggregate scores and protocol identities, without raw
benchmark prompts or answers. `reproducibility/` contains the recipe, revisions,
environment and training summary. `SHA256SUMS` covers all payload files except
itself. Source: [llm-bender-lab](https://github.com/cbarkinozer/llm-bender-lab).
Training dashboard: [100M MoE QLoRA CPT](https://forge.coreweave.com/wandb/c-barkinozer/lfm25-moe-turkish-cpt/runs/5vdd0mro)
(may require access).

```bibtex
@misc{cbarkinozer2026lfm25cpt,
  author = {cbarkinozer},
  title = {LFM2.5-8B-A1B-Turkish-CPT: A Turkish MoE QLoRA CPT Experiment},
  year = {2026},
  publisher = {Hugging Face},
  howpublished = {\url{https://huggingface.co/cbarkinozer/LFM2.5-8B-A1B-Turkish-CPT}}
}
```
