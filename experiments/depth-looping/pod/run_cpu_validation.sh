#!/usr/bin/env bash
# CPU correctness validation for every non-identity arm (fp32, deterministic), in parallel with the GPU queue:
#   tmux new -d -s cpu 'bash /workspace/repos/depth-looping/pod/run_cpu_validation.sh'
set -uo pipefail
. /workspace/.venvs/looping/bin/activate
export HF_HOME=/workspace/.cache/huggingface OMP_NUM_THREADS=16 CUDA_VISIBLE_DEVICES=""
cd /workspace/repos/depth-looping/code
W=/workspace/work-cpu; LOG=/workspace/logs; mkdir -p "$W" "$LOG"
val() {
  python validate_looped.py --model-dir "$1" --arm "$2" --workdir "$W" >> "$LOG/validate-$2.log" 2>&1
  local rc=$?
  echo "$(date -Is) $2 exit=$rc $(tail -n 1 "$LOG/validate-$2.log")" | tee -a "$LOG/validation.log"
}
for a in R1 R2 R3 R4 R5 R6; do val ../qwen3-0.6b-base $a; done
for a in E1 E2 E3 E4 E5 E2w E2L E2s; do val ../qwen3.5-0.8b $a; done
echo "$(date -Is) VALIDATION COMPLETE" | tee -a "$LOG/validation.log"
