# Paired execution record, 2026-12-02

This is an execution update to `paired-card-v01.md`; the frozen protocol and
training source bundle remain unchanged. It is not a completed result report.

Launch bundle v04 SHA256:
`d1fc63506f11bd26fd5d367b9cbbfe88dc828a676bef0443f53c3b6bab5d8db4`.
Training source commit: `f6e149e`. Standalone export/evaluation scripts were
subsequently added in `c0723c9` without modifying the bundled training files.

Both arms passed their own BF16 smoke tests (including exact adapter reload and
generation), tiny-overfit tests, and 20-update throughput tests. Both contain
217,710,592 trainable parameters. Tiny-overfit loss was 0.755673 to 0.019451 for
the fresh adapter and 0.730161 to 0.012870 for the CPT adapter. These are learning
diagnostics, not evidence of held-out quality.

The throughput receipts project 681.45 seconds of optimizer work for direct SFT
and 715.80 seconds for CPT followed by SFT. Keep the external estimate at 15–20
minutes per arm including saves/checks; evaluation is additional. Benchmark peak
reserved memory was 20,927,479,808 and 20,793,262,080 bytes respectively. BF16
LoRA fits the 24 GB RTX 4090; QLoRA fallback is unnecessary.

The direct arm's pretraining likelihood baseline completed at 08:57:24 UTC.
The CPT arm then started its baseline. Main training is queued after both
baseline gates, direct SFT first and CPT SFT second. Each run is one epoch with
328 optimizer updates and no test-based checkpoint selection.

## Evaluation backend amendment before final generation

Final generation is planned with a separate pinned vLLM 0.30.0 environment for
all three models. Training remains in its original Unsloth environment. The
earlier HF-singleton plan is superseded for generation only: the small profile
must first demonstrate runtime support, correct stopping, and usable throughput.
The frozen protocol's mention of "HF generations" is inherited planning text,
not the actual final backend. Actual backend, batch size, engine arguments,
package versions, seeds, artifact hashes and rendered prompts are recorded in
the standalone evaluation manifests. Compare only matching completed manifests.

Likelihood evaluation uses native HF BF16 on each actual final merged artifact.
Published historical LFM3 scores remain context; the pinned LFM3 SFT is rerun
with the same new backend as both MoE arms. Explicit per-sample seeds and the
documented model-specific thinking controls still apply.

The post-training controller validates a direct-arm BF16 merge and runs only a
small stratified inference profile. Full generation is not yet launched and no
new model has been published. Preserve adapters and merge receipts, and manage
large merged exports one at a time within the pod's disk budget.
