# Cloud preflight 2026-12-01

Host: root@212.132.246.108 port41592. RTX4090,24564MiB; Python3.12.
Workspace: /workspace/lfm25-moe-launch/repo; venv/caches/logs: /workspace/lfm25-moe.
Original v02 archive transferred and SHA256 verified. Cloud SOURCE-BUNDLE.json
records two deployment patches: datasets4.3.0 ->4.7.0 (TRL1.18.1 dependency),
and explicit ceil(schedule_steps*warmup_ratio) warmup_steps (Transformers5.18
removed the warmup_ratio constructor argument). Both fixes are in local source.
The original archive is retained as historical preparation; do not redeploy it
without these fixes. No main CPT run is queued or started.

CUDA/import/pip checks passed. Smoke run-01 stopped before optimizer creation
on the warmup argument. Smoke run-02 PASSED: all44 fused experts NF4 on CUDA,
44 expert parameter wrappers,217710592 trainable parameters, finite/nonzero
expert and nonexpert gradients, loss5.2891 across3 updates. Peak allocated
13346910720 bytes; reserved13860077568 bytes (~12.91GiB). This is a diagnostic,
not a model quality score or a steady-state speed benchmark.

Tiny-overfit run-01 started. Throughput benchmark and fresh untreated baseline
inference still required. Logs: smoke-run02.log, tiny-overfit-run01.log.
W&B/full training remains separate after all gates and the owner's start request.

## Subsequent GPU checks

Tiny-overfit PASSED: loss5.7538 ->2.0258 over30 updates on2 sequences.
Benchmark PASSED:20 updates, batch1/accum16, first5 discarded. Measured
7604.76 supervised tokens/sec; projected training3.6545h, before periodic
checkpoint/evaluation overhead. Budget about4-4.5h for CPT as a planning
estimate, not a guarantee. Benchmark peak allocated14218490368 bytes,
reserved14738784256 bytes (~13.73GiB). All three GPU gate identities match.

Untouched baseline inference started in baseline/run-01 with the prescribed
sampling preset and original LFM3 evaluation packets. Log:
/workspace/lfm25-moe/baseline-run01.log. Main CPT is not queued or running.
Completion receipts have been recovered under results-local/cloud-preflight.

## Current deployment after evaluation-path correction

Baseline run-01 hit Transformers Trainer rejecting an untouched quantized model.
The baseline/evaluate branches now use direct no-gradient evaluation, without
creating a training wrapper or attaching an adapter to the untreated model.
The cloud SOURCE-BUNDLE manifest records this third source patch. Local v03
archive includes all three compatibility corrections and the same frozen corpus.

Refreshed smoke run-03 and tiny-overfit run-02 PASSED. Benchmark run-02 PASSED:
8232.8127 supervised tokens/sec; training-only ETA3.3757h. Peak reserved VRAM
14738784256 bytes (~13.73GiB). Approximate planning budget4h CPT plus evaluation.
Current baseline is run-02; log /workspace/lfm25-moe/baseline-run-02.log. It has
reached answer generation. Controller /workspace/lfm25-moe/lfm25-remaining-preflight.py
runs only diagnostics and baseline; no main training command is in that queue.

Remaining gate: completed untreated baseline with CETVEL500, writing40,
TurBLiMP1600 and raw-text losses. No CPT improvement is claimed. Main run still
requires the owner's start instruction and W&B authentication as configured.

## Eager inference correction

Baseline run-02 failed before quality scoring: invalid (NaN/Inf/negative)
sampling probabilities in Unsloth static/compiled generation. No completed
baseline or Turkish improvement claim exists from that attempt. A separate
noncompiled dynamic-cache diagnostic generated64 tokens in3.365s without error;
its prompt text had a Windows encoding defect, so it is execution evidence only,
not Turkish-quality evidence. Real evaluation packets retain their checked UTF8
hashes. The runner now disables static generation and compilation only for
baseline/evaluate, preserving sampling settings and the optimized training path.
The execution choice is explicit in both configs and recorded in cloud source
patches. Updated diagnostics: smoke/run-04, tiny-overfit/run-03,
benchmark/run-03; baseline/run-03 follows if they pass. Controller log:
/workspace/lfm25-moe/remaining-preflight-eager.log. No main CPT command is queued.
Training ETA from measured optimized batches remains about4h including normal
overhead. Total ETA also needs successful baseline/post-training inference time.

Latest status: benchmark/run-03 passed at8178.39 tokens/sec (3.398h compute).
Baseline/run-03 is actively saving CETVEL answers without CUDA sampling errors
in eager mode. Its full540-prompt generation and TurBLiMP run are pending.
The tiny generation diagnostic was not used for Turkish quality scoring.
Main CPT remains unstarted; planning time is about4h after its launch, plus
matched evaluation. Current reusable archive is preflight-v04.tar.gz.


## Full run launched, 14:30 UTC

Owner explicitly authorized continuing through completion and committing local work.
Baseline run-03 passed: 540 generated answers and 1,600 grammar pairs complete.
Main controller starts train/run-01, then evaluate/run-01 on its saved adapter, then
comparison/run-01 against baseline/run-03. Each stage must exit successfully.
Logs: `/workspace/lfm25-moe/main-controller.log`, `train-main-run-01.log`,
`evaluate-main-run-01.log`, `compare-main-run-01.log`. Main training retains the
validated config and all gate checks. Credentials supplied privately; excluded from source.
