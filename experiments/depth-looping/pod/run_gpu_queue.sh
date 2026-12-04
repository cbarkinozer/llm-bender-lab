#!/usr/bin/env bash
# GPU benchmark queue (fp32, fixed batch sizes per task family, same for every arm). Run inside tmux on the pod:
#   tmux new -d -s gpu 'bash /workspace/repos/depth-looping/pod/run_gpu_queue.sh'
# Gate: Qwen3-0.6B-Base R0 must reproduce the published ARC-Easy acc_norm baseline (57.95 +/- 1 pp) before
# any other arm runs. Per-arm failures are logged and the queue continues; results are only read if the
# arm's CPU validation (run_cpu_validation.sh) passed.
set -uo pipefail
. /workspace/.venvs/looping/bin/activate
export HF_HOME=/workspace/.cache/huggingface
ROOT=/workspace/repos/depth-looping
cd "$ROOT/code"
W=/workspace/work-gpu; LOG=/workspace/logs; mkdir -p "$W" "$LOG"
Q3=../qwen3-0.6b-base; Q35=../qwen3.5-0.8b
# Trimmed 2026-12-04 before any Qwen3.5 result: winogrande/piqa/boolq, ARC 5-shot dropped; IFEval core arms only.
MC0="arc_easy arc_challenge hellaswag"

ev() {  # ev <model-dir> <arm> <log-suffix> <args...>
  local m=$1 a=$2 s=$3; shift 3
  echo "$(date -Is) START $a $s" | tee -a "$LOG/queue.log"
  if python run_eval.py --model-dir "$m" --arm "$a" --workdir "$W" --device cuda --dtype float32 "$@" \
      >> "$LOG/$a-$s.log" 2>&1; then
    echo "$(date -Is) DONE  $a $s" | tee -a "$LOG/queue.log"
  else
    echo "$(date -Is) FAIL  $a $s (see $LOG/$a-$s.log)" | tee -a "$LOG/queue.log"; return 1
  fi
}
zero() {  # 0-shot loglikelihood tasks (batch 32: Qwen3.5 hellaswag peak 10.2 GB) + wikitext (2048-token windows x 248k-vocab logits)
  ev "$1" "$2" mc0 --tasks $MC0 --batch-size 32 --tag eval-v1-0shot-float32-cuda
  ev "$1" "$2" wiki --tasks wikitext --batch-size 2 --tag eval-v1-0shot-float32-cuda-wikitext
}
ifev() {  # batch 64; on failure (e.g. OOM) retry at 32 -- the batch actually used is recorded in metrics.json
  ev "$1" "$2" ifeval --tasks ifeval --chat --batch-size 64 || ev "$1" "$2" ifeval-b32 --tasks ifeval --chat --batch-size 32
}
probe() {
  echo "$(date -Is) START $2 probe" | tee -a "$LOG/queue.log"
  python gen_probe.py --model-dir "$1" --arm "$2" --workdir "$W" --device cuda >> "$LOG/$2-probe.log" 2>&1 \
    && echo "$(date -Is) DONE  $2 probe" | tee -a "$LOG/queue.log" \
    || echo "$(date -Is) FAIL  $2 probe" | tee -a "$LOG/queue.log"
}

# Phase 1: replication gate
ev "$Q3" R0 gate --tasks arc_easy --batch-size 32 --tag eval-v1-0shot-float32-cuda
python - <<'EOF' || { echo "$(date -Is) GATE FAILED: R0 does not reproduce the published baseline; stopping" | tee -a "$LOG/queue.log"; exit 1; }
import json, sys
m = json.load(open("../qwen3-0.6b-base/results/eval/eval-v1-0shot-float32-cuda/R0/metrics.json"))
an = m["tasks"]["arc_easy"]["acc_norm"]; a = m["tasks"]["arc_easy"]["acc"]
print(f"R0 arc_easy acc={a:.4f} acc_norm={an:.4f} (published 0.6532-0.6549 / 0.5795-0.5800)")
sys.exit(0 if abs(an - 0.5795) <= 0.01 else 1)
EOF
echo "$(date -Is) GATE PASSED" | tee -a "$LOG/queue.log"

# Phase 2: 0-shot suite, replication arms first (R0's arc_easy is re-run inside the full suite; same settings)
for a in R0 R1 R5 R3 R4 R2 R6; do zero "$Q3" $a; done
# Phase 3: Qwen3.5 0-shot suite, core arms first
for a in E0 E2 E1 E2w E2L E2s E3 E4 E5; do zero "$Q35" $a; done
# Phase 4: IFEval (chat model only, core arms)
for a in E0 E2 E2L; do ifev "$Q35" $a; done
# Phase 5: repetition + efficiency probes (core arms)
for a in R0 R1 R3; do probe "$Q3" $a; done
for a in E0 E2 E1 E2L; do probe "$Q35" $a; done
echo "$(date -Is) QUEUE COMPLETE" | tee -a "$LOG/queue.log"
