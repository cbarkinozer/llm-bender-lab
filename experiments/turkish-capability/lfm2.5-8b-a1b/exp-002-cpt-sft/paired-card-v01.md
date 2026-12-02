# Paired SFT amendment, 2026-12-02

The owner added a direct original-checkpoint SFT arm and requested the LFM3
release's benchmark families. The old CETVEL baseline and automatic pipeline
were stopped before any main training. Their partial results remain preserved.
This amendment supersedes that queue and the earlier GPU status note.

Hypothesis: the existing Turkish CPT initialization improves the outcome of the
same subsequent SFT. Arms `base` and `cpt` use identical frozen 2624-row tokenized
data, one epoch, seed 3407, r32/alpha16 RSLoRA, targets, 217710592 trainables,
optimizer, effective batch and LR schedule. Base initializes a fresh adapter;
CPT continues the existing adapter with a fresh optimizer. Both final adapters
attach directly to the pinned original LiquidAI checkpoint. CPT weights must
never be added a second time. Existing CPT was NF4-trained; both new SFT arms
are BF16. This is an effect of this CPT artifact, not an isolated precision or
model-size experiment. Original LiquidAI checkpoint is already post-trained.

Run each command with `--protocol paired-card-v01 --arm base` or `--arm cpt`.
Outputs are under `results-local/paired-card-v01/{arm}/bf16/{mode}/{run-id}`.
Repeat smoke, tiny-overfit, benchmark and baseline gates for each arm; old
receipts cannot bypass the new fingerprint. Fresh-adapter coverage and reload
parity must pass before the direct SFT run. Baseline measures all TurBLiMP1600
and Belebele1800 likelihoods before training; full generation evaluation follows
training. No result-based checkpoint selection: complete the single epoch.

`paired-card-v01.json` pins all protected evaluation packets and the IFEval
checker. `prepare_lfm25_card_protocol.py` generated 2747 jobs per evaluated model:
Turkish diagnostic math152 × four seeds; final EN100/TR100 × four explicit
samples; tool calls EN80/TR80; writing40; IFEval270 on/541 off; HumanEval164 in
both modes. Also score TurBLiMP1600 and Belebele900 per language. Raw prompts,
reasoning, output IDs, stopping, seeds, per-item correctness and timings remain
available. Writing naturalness/wrong-word/task ratings require a blinded review;
no automatic constraint score is presented as those ratings.

The new comparisons rerun LFM3 Turkish SFT with the same current backend and
settings. Historical card scores are context. Differences are explicit:
HF sampling vs historical vLLM streams, four explicit seeds vs historical n=4
for final math, and complete A-D logits vs top-20 extraction for Belebele.
MoE has no native thinking toggle: on uses its native prompt; off uses an
explicit `<think></think>` assistant prefill. Label those rows as prefill
interventions, never a supported native off mode. LFM3 uses its native switch.
These mode differences limit cross-model interpretation but are identical
between the two MoE arms. General/math samplers and token budgets match the
historical scripts. No training on any evaluation packet.

Training-only ETA from the earlier BF16 speed probe: about 14 minutes per arm,
15–20 minutes allowing saves and checks; roughly 30–40 minutes for both.
Diagnostics, likelihood baselines and 8241 generations across three models add
separate time. Full generation ETA must be measured, not inferred from SFT speed.
Model publishing remains after artifact validation and honest result reporting.
