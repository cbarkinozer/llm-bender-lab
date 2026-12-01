# exp-001-qlora-cpt

Private Hugging Face release:
[`cbarkinozer/LFM2.5-8B-A1B-Turkish-CPT`](https://huggingface.co/cbarkinozer/LFM2.5-8B-A1B-Turkish-CPT),
revision `7ee70224d16c7921075cb4d8300b9afd4a0b63ed`.
`private-release.json` records verified visibility and adapter integrity.
The adapter-only release includes the [model card](model-card.md), tokenizer,
upstream license, aggregate evaluation and reproducibility metadata. Base weights,
optimizer states, corpora and benchmark transcripts are excluded.

## Status and goal

GPU smoke, tiny-overfit, throughput and full untouched baseline checks passed.
**Full CPT completed successfully: 3,055 updates, 196.16 minutes.** Post-training
evaluation started automatically at17:47 UTC. The owner subsequently imposed a
two-hour remaining evaluation budget: preserve the partial500 outputs and run
the exact historical LFM3 stratified100 IDs, grammar1600, held-out Wiki/Web and
writing40. **That evaluation completed at 20:11 UTC (23:11 Istanbul); all 29
evaluation files and all 45 training files are hash-verified locally.**
See [SCREEN100-RESULTS.md](SCREEN100-RESULTS.md), `screen100-results.json`,
`training-results.json` and `evaluation-recovery.json`.

Grammar improves64.13%→82.38% (+18.25pp), but the100-question screen has only
18 normal EOS completions versus100 before CPT. All four QA/translation/summary
overlap metrics decline. Writing constraints fall from10/12 to0/12; only5/40
writing outputs end normally. This is a completed MoE QLoRA learning experiment,
not an improved Turkish assistant. No additional SFT or publication was run.

Recovered adapter: `results-local/cloud-final-train/adapter/`.
Final resumable state: `results-local/cloud-final-train/checkpoint-3055/`.
Evaluation answers, token IDs and blind writing sheet: `results-local/cloud-screen100/`.
The interrupted500 outputs remain in `results-local/cloud-interrupted500/`.
Weights and raw evaluation packets/answers are ignored local artifacts.

See `EVALUATION-BUDGET-20261201.md` for the scope change. Goal: practical larger-model MoE QLoRA CPT on
**LiquidAI/LFM2.5-8B-A1B**, the instructed/reasoning-tuned checkpoint. Its Base
variant is not used. Parent/comparator: exp-000-baseline on this exact model.

Model revision: `dd83f5cb02aa2938b66bba9a9998d38d0517c1f3`.

## Relationship to the supplied notebooks

Both local notebooks actually use LFM2.5-1.2B-Base in BF16, with
Transformers4.57.3 / TRL0.22.2. Their hashes/settings are in `notebook-review.json`.
The text-completion format is appropriate: raw text plus EOS and text-wide loss.
The translation notebook localizes article headings for Korean and then performs
separate Korean SFT. Those headings and the SFT stage are not part of this run.

| Setting | Text-completion example | This experiment |
|---|---|---|
|Checkpoint|1.2B Base|Owner-selected instructed 8B MoE|
|Training data|2,500 TinyStories rows|107,589 Turkish documents; nominal100M tokens|
|Objective|Text completion, EOS|Raw text, one EOS/document, all nonpadding shifted targets|
|Sequence length|2,048|2,048|
|Effective batch|2 x accumulation8 =16|1 x accumulation16 =16|
|Epochs|1|1|
|Learning rate|5e-5|5e-5|
|Warmup|10%|10%|
|Schedule / optimizer|cosine / AdamW8bit|cosine / AdamW8bit|
|Weight decay / dropout|0 /0|0 /0|
|Adapter|rank128, alpha32, RSLoRA|rank32, alpha16, RSLoRA|
|RSLoRA scaling|32/sqrt(128) =2.828|16/sqrt(32) =2.828|
|Embedding/head adaptation|Enabled, lower embedding LR|Frozen to control memory and retain the existing recipe's choice|
|Base weights|BF16|NF4, including all44 fused expert tensors; BF16 compute|

MoE adapters cover all32 experts in each of22 sparse layers, so rank is reduced
rather than multiplying rank128 across every expert. Actual trainable count and
44-wrapper coverage must be measured on GPU. Routers stay frozen. Attention,
convolution and the two dense MLP layers are also targeted. Exact module names
come from this model, including `out_proj` and fused expert parameters.

The example's2,500 rows are a small demonstration, not a100M training budget.
Our raw document count is about43x larger. Packing changes the row unit, so the
operational quantities are48,876 packed sequences,100,049,045 shifted supervised
tokens and3,055 optimizer updates at effective batch16. The final update may
contain fewer microbatches. The example does not report enough token statistics
to assert an exact token-exposure ratio. This is a scaled learning experiment,
not a reproduction of its result or a controlled model-size ablation.

## MoE quantization support

The notebooks' old stack cannot simply be reused for fused MoE training.
Unsloth/Zoo source commits are pinned in config and requirements. Zoo commit
`fc41a2466be324eb86b866dd4d04b2f8960a5024` contains both
`temporary_patches/moe_utils_bnb4bit.py` (fused expert NF4 loading/PEFT shapes)
and `temporary_patches/lfm2_moe.py` (LFM2-MoE Split-LoRA backward support).
Unsloth is pinned at `119d89cdacdde2d515b5dbad19a309c38e624f1c`.
This is source evidence, not measured 4090 compatibility. The runner refuses to
continue if any of44 expert tensors remains dense, expert adapters are missing,
or finite/nonzero expert gradients are absent. No BF16 fallback is automatic.

References:
- https://github.com/unslothai/unsloth-zoo/blob/fc41a2466be324eb86b866dd4d04b2f8960a5024/unsloth_zoo/temporary_patches/lfm2_moe.py
- https://github.com/unslothai/unsloth-zoo/blob/fc41a2466be324eb86b866dd4d04b2f8960a5024/unsloth_zoo/temporary_patches/moe_utils_bnb4bit.py

## Frozen data

Active corpus: `data-local/corpus-v02`. It contains99,990,332 raw tokens under
this model's pinned tokenizer:2,201,862 Wikipedia and97,788,470 FineWeb tokens.
The raw document count is107,589. EOS adds107,589 tokens; padding is masked.
`corpus-statistics.json` records exact exposure and hashes.

The builder recovers the original3,000 Wikipedia training IDs,100 dev IDs,
100 Wikipedia eval IDs and100 FineWeb TEST eval IDs. It verifies exact original
split hashes against pinned source Parquet. It fills the budget with fresh
screened Turkish FineWeb TRAIN prose from the original pinned revision/four
shards. This is a new corpus, not the old LFM3 text or its trained adapter.

v01 reached99,998,272 raw tokens. AI-assisted review of50 random excerpts and
separate longer samples caught SEO/navigation/garbled rows. v02 removes the nine
observed bad rows (7,940 tokens), preserving v01. Exclusions and reasons are in
`corpus-curation-v02.json`. The9,668-token undershoot is explicit; no text is
repeated to fill it. This remains a mixed, news-heavy web corpus with informal
writing, sidebars, marketing fragments, old claims and typos. Sample exclusions
are not a full editorial/factual audit; similar defects may remain elsewhere.

CETVEL500 and cleaned TurBLiMP1600 were protected during selection. A separate
full-corpus audit also checks every selected evaluation packet, including the
40 writing prompts. Exact/5-word containment checks do not detect every short
fragment or semantic paraphrase. Protected text is never training data.

CPT uses no chat template. Wrapped packing shares causal attention/convolution
state across EOS; EOS is a textual separator, not a state reset. Final padding
is masked. A singleton final tail is rebalanced into two valid-loss rows.
CPU controls verify real-tokenizer preservation and label boundaries. Native
ChatML formatting is used only for instruction inference/evaluation.

## Before/after Turkish evaluation

Use the LFM3 packets and existing scorers, not the model-card benchmark suite:

- CETVEL500:100 each of GECTurk, TQuAD, XQuAD-TR, EN-to-TR translation and MLSum.
  Keep task metrics separate; retain raw generations, extracted final answers,
  reasoning closure and truncation counts. Reference overlap is not naturalness.
- Cleaned TurBLiMP1600: BOS + raw sentence, no EOS, summed log probability;
  strict good-vs-bad preference, ties not wins, macro score by phenomenon.
- The same40 Turkish writing prompts: existing constraint checks plus a blinded
  A/B review sheet for naturalness (1-5), task success and wrong/invented words.
- Separate Wikipedia/FineWeb token-weighted raw-text NLL using the prior LFM3
  window policy, plus five fixed Turkish/English instruction probes.

Generated answers use **temperature0.2, top_k80, repetition_penalty1.05**, with
sampling enabled, top_p1.0, native EOS, max4,096 new tokens, context12,288 and a
recorded per-item seed. Conditions match before/after. Likelihood tests do not
sample. The native template does not prefill LFM3's thinking switches; no LFM3
thinking-mode assumptions are copied. Preserve reasoning, score the final
answer after `</think>`, and count unfinished reasoning as an empty final answer.

CPU checks rendered all540 task/writing prompts without truncation: max input
3,488 tokens. Scorer oracle/invalid controls pass on all500 CETVEL rows. These
are software controls, not model scores. Historical LFM3 results cannot replace
a fresh untouched baseline for this checkpoint. CETVEL500 is a previously
inspected comparison cohort; TurBLiMP is a cleaned subset, not the official full
benchmark. Single-seed deltas are exploratory, not significance claims.

## Linux cloud launch bundle

The package tool uses an explicit allowlist, LF shell scripts and SHA256 checks.
It excludes credentials, `.env`, SSH keys, model weights and unrelated files.
Protected evaluation packets make the archive a private host-transfer artifact.
Use `--include-corpus` to carry the prepared corpus/review/audit rather than
rebuild on the paid GPU host:

```text
python scripts/training/package_lfm25_moe_cpt.py --include-corpus --output <new-private-archive.tar.gz>
```

Verify the archive receipt hash, unpack into an empty persistent cloud directory,
and run commands from that root. The runner verifies source-bundle hashes when
running without a Git checkout. The environment is a candidate stack; actual
imports, CUDA execution and peak memory remain to be validated.

```bash
bash experiments/turkish-capability/lfm2.5-8b-a1b/exp-001-qlora-cpt/setup.sh
export LFM25_WORK_ROOT=/workspace/lfm25-moe
export HF_HOME="$LFM25_WORK_ROOT/hf-cache"
export WANDB_DIR="$LFM25_WORK_ROOT/wandb"
export CUDA_VISIBLE_DEVICES=0
PY="$LFM25_WORK_ROOT/venv/bin/python"
EXP=experiments/turkish-capability/lfm2.5-8b-a1b/exp-001-qlora-cpt
"$PY" scripts/training/run_lfm25_moe_cpt.py --experiment-dir "$EXP" --mode check
"$PY" scripts/training/run_lfm25_moe_cpt.py --experiment-dir "$EXP" --mode baseline
"$PY" scripts/training/run_lfm25_moe_cpt.py --experiment-dir "$EXP" --mode smoke
"$PY" scripts/training/run_lfm25_moe_cpt.py --experiment-dir "$EXP" --mode tiny-overfit
"$PY" scripts/training/run_lfm25_moe_cpt.py --experiment-dir "$EXP" --mode benchmark
```

Baseline includes the full quality suite. Smoke checks labels, NF4 coverage,
adapter coverage and finite/nonzero expert/nonexpert gradients. Tiny overfit
must reduce loss. Benchmark runs20 optimizer updates, discards the first5,
and reports actual supervised tokens/sec and projected training hours.
Diagnostic adapters are discarded; main training starts fresh from the original
instructed checkpoint. Use `--run-id run-02` for retries; old runs are preserved.
All receipts bind code/config/data/environment. Any recipe change invalidates
old gates. Main training also requires matching sample-review/leakage receipts.

When the owner says to start the100M run:

```bash
"$PY" scripts/training/run_lfm25_moe_cpt.py --experiment-dir "$EXP" --mode train
```

W&B project: `lfm25-moe-turkish-cpt`. Credentials come from the environment/login.
Resumable checkpoints every200 updates, keep2, plus a final resumable checkpoint.
No automatic wall-time limit. SIGINT/SIGTERM requests save at an update boundary.
Resume the same run using `--resume-from-checkpoint <its-checkpoint-N>`; an
adapter alone does not restore optimizer/scheduler/RNG state.

After training:

```bash
"$PY" scripts/training/run_lfm25_moe_cpt.py --experiment-dir "$EXP" --mode evaluate --adapter "$EXP/results-local/train/run-01/adapter"
"$PY" scripts/evaluation/lfm25_moe_quality.py --base "$EXP/results-local/baseline/run-03/quality" --candidate "$EXP/results-local/evaluate/run-01/quality" --output "$EXP/results-local/comparison/run-01"
```

Comparison writes per-task deltas and `blind-writing-review.jsonl`; keep
`review-key.json` closed until ratings are complete. No SFT/export is queued.
Merging or BF16 inference needs separate validation: NF4-trained adapters should
not be assumed equivalent when attached to an untouched BF16 base.

To rebuild privately from source, with the original protected packets available:

```bash
"$PY" scripts/datasets/prepare_lfm25_moe_cpt.py --experiment-dir "$EXP" --cache-root "$LFM25_WORK_ROOT/source-cache"
"$PY" scripts/datasets/curate_lfm25_moe_cpt.py --experiment-dir "$EXP"
"$PY" scripts/datasets/audit_lfm25_moe_eval_leakage.py --experiment-dir "$EXP"
```

The builder creates v01, then curation creates v02. Neither overwrites existing
versions. Preserve/recreate the honest review receipt with the final manifest
SHA256; do not manufacture a pass without inspecting the samples.

## ETA and remaining work

No measured 4090 training speed yet. Approximate training-only scenarios:

|Measured training tokens/s|100M-token training time|
|---:|---:|
|250|111 hours|
|500|56 hours|
|1,000|28 hours|
|2,000|14 hours|

The benchmark replaces these scenarios with a measured projection. Setup/model
downloads, baseline inference, diagnostics, checkpoint saves and post-training
evaluation add time. The full generated quality suite has540 prompts per arm,
so its cost depends strongly on answer/reasoning length. Record its measured
runtime separately. Corpus preparation is already complete locally.

Remaining: cloud-host setup, true44-tensor NF4 and expert-gradient checks, actual
memory/throughput, untouched inference baseline, tiny overfit, then the main run
when requested. No model quality improvement is claimed yet.
