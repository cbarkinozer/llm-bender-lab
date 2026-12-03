# exp-002-cpt-sft

Status: both paired BF16 SFT arms completed (328 updates each). Native base export passed validation. Four-arm screening uses the derived
`paired-card-screen-100-v01.json` protocol; benchmark scores are pending.
The older preparation sections below describe the initial plan; current paired
execution and amendments take precedence. See
`paired-execution-20261202.md` for current execution and export decisions.
The CPT-only self-distillation follow-up is `../exp-003-selfdistill-sft`; it reuses this
experiment's recipe, protocol and screen results as its reference.

Question: does one epoch on the final LFM3 SFT pack restore instruction responses
after MoE CPT while retaining its Turkish grammar gain? Compare the CPT parent,
the resulting MoE SFT and released LFM3 Turkish SFT on identical held-out prompts.

## Starting artifact and method

The CPT release is an **adapter**, not merged model weights. Its pinned revision
and weight hash, original LiquidAI base revision and comparator revision are in
`config.json`. Load the original base plus this adapter, verify its SHA256, then
continue **that adapter** with a fresh SFT optimizer/scheduler. Final adapters
contain both CPT and SFT adaptation and attach to the original LiquidAI base;
do not load the CPT adapter a second time when using the final adapter.

This deliberately avoids an unvalidated NF4 merge/requantization or stacking
fused-expert adapters. BF16 + the CPT adapter changes the numerical backbone
from the original NF4 CPT run, so it needs a fresh matched CPT baseline. The NF4
route also receives a fresh baseline on the full comparison cohort.

Try BF16 LoRA first in a separate process. The longest eight examples enter its
smoke test, including optimizer allocation, gradients, saving, reloading and
generation. Require at least 1 GiB reserved-memory margin and no CPU offload.
If BF16 is out of memory or misses that margin, preserve the failure and repeat
with NF4 QLoRA. Other failures require diagnosis, not a precision fallback.
Do not mix BF16 gate receipts with NF4 training. All 44 fused expert tensors
must be NF4 on CUDA in the QLoRA route; all 44 adapter wrappers must be present.
Expert and nonexpert gradients must be finite and nonzero. Routers, embeddings
and the language-model head remain frozen.

## Notebook relationship and frozen recipe

`notebook-review.json` records SHA256 of both supplied local notebooks.
The Unsloth example is a **1.2B dense** demonstration, not an 8B MoE recipe:
3,000 rows, context 2,048, r16/alpha16, response-only loss, batch 2 x 4,
LR 2e-4, linear schedule, 5 warmup steps, AdamW8bit, weight decay .01,
seed 3407, and 60 demo updates (one epoch is shown as an alternative).
The TRL notebook defaults to 350M and has a full-finetuning stage before its
LoRA stage. It is not an untouched-parent LoRA comparison as written.

Here we use the Unsloth response-loss/optimizer/schedule recipe: LR 2e-4,
linear, warmup 5, AdamW8bit, weight decay .01, seed 3407, **one epoch / 328
updates**, batch **1 x 8 = 8**. Differences and reasons:

- Retain CPT r32/alpha16/RSLoRA and its actual module coverage to continue the
  existing adapter. No new randomly initialized adapter replaces CPT.
- Context **8,192**: actual maximum is 7,935; using the example's 2,048 would
  cut long reasoning. No packing or truncation.
- Use the already proven CPT MoE source pins rather than the example's dense
  Transformers 4.57.3 / TRL .22.2 stack. Fused expert support requires it.
- Explicit token labels mask the prompt, supervise the entire completion and
  end-of-turn token, and mask padding by position. Do not remask with a string
  search or let TRL retokenize already audited examples.
- Evaluation retains the earlier MoE protocol (temperature .2, top_k 80,
  top_p 1, repetition penalty 1.05, max 4,096 new tokens), rather than the
  dense notebook's demonstration decoding settings.

This is a documented combined recipe, not an exact notebook reproduction.

## Data and local checks

Use the exact released LFM3 exp-021 **training** pack (2,624 rows), SHA256
`30d0c7852025b7a9d610bbfc5265436b9c8a2db3b026b1bd4efa41164ecad9a4`.
Never train on the published test split. Composition: math 1,648, English
general 299, code 248, tools 292, reviewed Turkish general 57, Turkish email 80.
These are mostly **LFM3-generated targets**, so this is cross-model distillation
for the MoE, not MoE self-distillation. Source license/provenance and synthetic
status remain as documented in exp-021 and its dataset card.

The builder preserves `thinking` using the native LFM2.5 template, removes the
LFM3-only `enable_thinking` flag, and parses 292 LFM3 XML tool answers into typed
calls rendered by the native LFM2.5 tool template. Malformed/unknown arguments
fail. Same semantic prompts/answers; only model-specific tool formatting changes.

`data-audit.json` records 2,979,765 input tokens, 2,714,920 supervised tokens,
median 627 / P95 4,052 / P99 6,592 / max 7,935 tokens, zero truncation, prompt
mask and supervised-EOS checks on every row, and hashes of private data files.
The rendered category examples were inspected by the coding assistant; see
`sample-review.json`. This is not a new human quality review of every target.
The added leakage screen checks exact normalized prompts and contiguous
13-word fragments against CETVEL prompts, grammar good sentences and writing
prompts. It found no hits. It does not prove absence of semantic or short overlap;
the source pack's prior leakage audit remains relevant.

CPU reproduction (use a compatible Transformers tokenizer environment):

```bash
python scripts/training/test_lfm25_moe_sft_cpu.py
python scripts/datasets/prepare_lfm25_moe_sft.py --tokenizer <pinned-CPT-tokenizer-dir>
```

Preparation refuses to replace existing data. Preserve old preparation attempts
before rebuilding. Local CPU tokenizer checking used a separate environment with
Transformers 5.18.0; the user's existing Python dependencies were not changed.

## GPU commands

From repository/bundle root, after persistent environment and HF/W&B login:

```bash
export LFM25_SFT_WORK_ROOT=/workspace/lfm25-sft
bash experiments/turkish-capability/lfm2.5-8b-a1b/exp-002-cpt-sft/setup.sh
export HF_HOME="$LFM25_SFT_WORK_ROOT/hf-cache"
export WANDB_DIR="$LFM25_SFT_WORK_ROOT/wandb"
PY="$LFM25_SFT_WORK_ROOT/venv/bin/python"
RUN=scripts/training/run_lfm25_moe_sft.py
"$PY" "$RUN" --mode smoke --precision bf16
# If BF16 OOMs or misses the memory margin, use nf4 for ALL following commands.
PRECISION=bf16
"$PY" "$RUN" --mode tiny-overfit --precision "$PRECISION"
"$PY" "$RUN" --mode benchmark --precision "$PRECISION"
"$PY" "$RUN" --mode baseline --precision "$PRECISION"
"$PY" "$RUN" --mode train --precision "$PRECISION"
```

For NF4, run a separate `--mode smoke --precision nf4` before the other gates.
Each diagnostic starts from CPT again; never continue a diagnostic's weights.
Tiny overfit uses 20 rows and requires decreasing loss. Benchmark runs 20
updates, discards the first 5 and projects time from measured supervised tokens/s.
That is the training ETA; setup, full baseline, reload/save and evaluation add
time, measured separately. No invented 4090 ETA before these measurements.

Training requires matching code/config/data/environment/precision gate receipts.
Use a new `--run-id` for retries. Checkpoints are saved every 100 updates and at
the end. Resume only the same run with `--resume-from-checkpoint <its-checkpoint>`;
the optimizer/scheduler/RNG state is not restored from an adapter directory.

```bash
EXP=experiments/turkish-capability/lfm2.5-8b-a1b/exp-002-cpt-sft
"$PY" "$RUN" --mode evaluate --precision "$PRECISION" --adapter "$EXP/results-local/$PRECISION/train/run-01/adapter"
"$PY" "$RUN" --mode lfm3 --precision "$PRECISION"
"$PY" scripts/evaluation/compare_lfm25_sft.py \
  --cpt "$EXP/results-local/$PRECISION/baseline/run-01/quality" \
  --sft "$EXP/results-local/$PRECISION/evaluate/run-01/quality" \
  --lfm3 "$EXP/results-local/$PRECISION/lfm3/run-01/quality" \
  --output "$EXP/results-local/comparison/run-01"
```

## Frozen evaluation and reporting

All three arms: CETVEL500 (100 per task), cleaned TurBLiMP1600 and the same
40 writing prompts. Use identical decoding, seeds and semantic prompts, each
model's native tokenizer/template/EOS. Store raw generation, final answer,
thinking closure, termination and token IDs. Incomplete thinking receives an
empty final answer. Report task metrics separately, raw change and percentage
points for rates; do not invent one pooled quality score. The 100-item historical
MoE CPT screen and old LFM3 model-card scores are context, not substitutes for
these newly matched full-cohort runs.

Primary restoration evidence: more normal EOS completions and better Turkish
task scores versus CPT, with TurBLiMP no more than 3 percentage points below
matched CPT. Writing: blinded three-arm naturalness/task/wrong-word review.
Report every task and any regression even if the primary criterion fails.
No checkpoint selection on held-out results: use the completed one-epoch adapter.
No claim of general code/tool/English preservation from this Turkish suite;
the inherited dataset includes those skills but a broad regression campaign is
separate work if these results warrant it. Single seed, no causal size/MoE claim.

The owner authorized training, inference, comparison and eventual sharing.
After results exist, prepare the model card with exact lineage, precision,
hyperparameters, scores/deltas, failures and limitations. Validate the actual
release artifact's reload/inference; a BF16 merge/GGUF is not assumed equivalent
to the evaluated NF4 artifact. No automatic upload runs from these scripts.

Private transfer bundle (prepared data, protected eval packets, no weights or secrets):

```bash
python scripts/training/package_lfm25_moe_sft.py --output <private-archive.tar.gz>
```

Verify the archive receipt, transfer completion and SHA before extracting into
an empty persistent directory. The runner checks all source-bundle file hashes.
