#!/usr/bin/env bash
# exp-003 end to end from the repository/bundle root: setup -> gates -> train -> merge -> screen -> compare.
# Stops at the first failure. Rerunning skips completed stages; a failed run dir is never reused.
set -euo pipefail
EXP=experiments/turkish-capability/lfm2.5-8b-a1b/exp-003-selfdistill-sft
test -f "$EXP/config.json" || { echo "Run from the repository/bundle root"; exit 1; }
TASK="${LFM25_SFT_WORK_ROOT:-/workspace/lfm25-sft}"
ENV_FILE="${LFM25_PRIVATE_ENV:-/workspace/lfm25-sft-private.env}"
if [ -f "$ENV_FILE" ]; then set -a; source "$ENV_FILE"; set +a; fi
if [ -z "${WANDB_API_KEY:-}" ] && [ -z "${WANDB_MODE:-}" ]; then
  echo "Set WANDB_API_KEY (or WANDB_MODE=offline) in $ENV_FILE or the environment"; exit 1
fi
export LFM25_SFT_WORK_ROOT="$TASK" HF_HOME="$TASK/hf-cache" WANDB_DIR="$TASK/wandb" NLTK_DATA="$TASK/nltk_data" CUDA_VISIBLE_DEVICES=0
LOGS="$TASK/exp003-logs"; mkdir -p "$LOGS" "$TASK/exports"
TRAIN_PY="$TASK/venv/bin/python"; EVAL_PY="$TASK/eval-venv/bin/python"
log() { echo "[$(date -u +%FT%TZ)] $*" | tee -a "$LOGS/pipeline.log"; }
json_is() { [ -f "$1" ] && python3 -c 'import json,sys; v=json.load(open(sys.argv[1])).get(sys.argv[2]); sys.exit(0 if str(v) in sys.argv[3:] else 1)' "$@"; }
passed_run() { for d in "$1"/run-*; do json_is "$d/receipt.json" passed True && { echo "$d"; return 0; }; done; return 1; }
next_run_id() { local i=1; while [ -e "$1/run-$(printf %02d $i)" ]; do i=$((i+1)); done; printf 'run-%02d' $i; }

[ -f "$TASK/requirements-resolved.txt" ] || { log "setup training env"; bash "$EXP/setup.sh" > "$LOGS/setup.log" 2>&1; }
[ -f "$TASK/eval-environment.txt" ] || { log "setup evaluation env"; bash "$EXP/setup-eval.sh" > "$LOGS/setup-eval.log" 2>&1; }

RUNS="$EXP/results-local/paired-card-v01/cpt/bf16"
for stage in smoke tiny-overfit benchmark baseline train; do
  if passed_run "$RUNS/$stage" > /dev/null; then log "skip $stage: $(passed_run "$RUNS/$stage")"; continue; fi
  run_id=$(next_run_id "$RUNS/$stage")
  log "start $stage $run_id"
  "$TRAIN_PY" scripts/training/run_lfm25_moe_sft.py --exp "$EXP" --protocol paired-card-v01 --arm cpt \
    --mode "$stage" --precision bf16 --run-id "$run_id" > "$LOGS/$stage-$run_id.log" 2>&1
  log "passed $stage $run_id"
  if [ "$stage" = benchmark ]; then
    python3 -c 'import json,sys; r=json.load(open(sys.argv[1])); print("projected optimizer seconds:", round(r["projected_training_seconds"]))' \
      "$RUNS/benchmark/$run_id/receipt.json" | tee -a "$LOGS/pipeline.log"
  fi
done
TRAIN_RUN=$(passed_run "$RUNS/train")

SCREEN=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["screen_protocol"]["path"])' "$EXP/config.json")
OUT="$EXP/results-local/card-screen-100-v01/selfdistill-cpt"
EXPORT="$TASK/exports/exp003-selfdistill-cpt"
if ! json_is "$OUT/manifest.json" status completed; then
  if ! json_is "$EXPORT/merge-receipt.json" passed True; then
    [ ! -e "$EXPORT" ] || { log "incomplete export at $EXPORT; inspect and remove it, then rerun"; exit 1; }
    log "start merge from $TRAIN_RUN"
    "$EVAL_PY" scripts/evaluation/merge_lfm25_sft.py --adapter "$TRAIN_RUN/adapter" --output "$EXPORT" > "$LOGS/merge.log" 2>&1
    log "passed merge"
  fi
  ARGS=(--protocol "$SCREEN" --arm cpt --model "$EXPORT" --output "$OUT")
  if ! json_is "$OUT/likelihood/receipt.json" passed True; then
    log "start screen likelihood"; "$EVAL_PY" scripts/evaluation/run_lfm25_card_vllm.py --phase likelihood "${ARGS[@]}" >> "$LOGS/screen-likelihood.log" 2>&1
  fi
  json_is "$OUT/likelihood/receipt.json" passed True || { log "likelihood failed"; exit 1; }
  if ! json_is "$OUT/manifest.json" status generated completed; then
    log "start screen generate (resumable)"; "$EVAL_PY" scripts/evaluation/run_lfm25_card_vllm.py --phase generate "${ARGS[@]}" >> "$LOGS/screen-generate.log" 2>&1
  fi
  if ! json_is "$OUT/manifest.json" status completed; then
    log "start screen score"; "$EVAL_PY" scripts/evaluation/run_lfm25_card_vllm.py --phase score "${ARGS[@]}" >> "$LOGS/screen-score.log" 2>&1
  fi
  json_is "$OUT/manifest.json" status completed || { log "screen incomplete"; exit 1; }
  cp "$EXPORT/merge-receipt.json" "$OUT/merge-receipt.json"
  log "passed screen"
fi

CMP="$EXP/results-local/card-screen-100-v01/comparison"
if [ ! -e "$CMP" ]; then
  REFS=$(python3 -c 'import json,sys; print(" ".join(f"--arm {k}={v}" for k,v in json.load(open(sys.argv[1]))["screen_protocol"]["reference_results"].items()))' "$EXP/config.json")
  # shellcheck disable=SC2086
  "$EVAL_PY" scripts/evaluation/compare_lfm25_arms.py $REFS --arm selfdistill-cpt="$OUT" --output "$CMP" > "$LOGS/compare.log" 2>&1
  log "comparison written to $CMP"
fi
log "exp-003 pipeline complete; export kept at $EXPORT, nothing published"
