#!/usr/bin/env bash
# Full paired-card-v01 evaluation (2747 generations + TurBLiMP1600 + Belebele 900x2) for exp-004 and the original
# checkpoint, after run-gpu.sh has finished. Rerunnable: completed phases are skipped, generation resumes.
set -euo pipefail
EXP=experiments/turkish-capability/lfm2.5-8b-a1b/exp-004-routed-mix-sft
test -f "$EXP/config.json" || { echo "Run from the repository/bundle root"; exit 1; }
TASK="${LFM25_SFT_WORK_ROOT:-/workspace/lfm25-sft}"
export HF_HOME="$TASK/hf-cache" NLTK_DATA="$TASK/nltk_data" CUDA_VISIBLE_DEVICES=0
LOGS="$TASK/exp004-logs"; EVAL_PY="$TASK/eval-venv/bin/python"
log() { echo "[$(date -u +%FT%TZ)] $*" | tee -a "$LOGS/full-card.log"; }
json_is() { [ -f "$1" ] && python3 -c 'import json,sys; v=json.load(open(sys.argv[1])).get(sys.argv[2]); sys.exit(0 if str(v) in sys.argv[3:] else 1)' "$@"; }
BATCH="${LFM25_CARD_BATCH:-32}"  # 32 = runner maximum; same for both arms
PROTOCOL=experiments/turkish-capability/lfm2.5-8b-a1b/exp-002-cpt-sft/paired-card-v01.json
FULL="$EXP/results-local/card-full-v01"
EXPORT="$TASK/exports/exp004-routed-cpt"

until grep -q "exp-004 pipeline complete" "$LOGS/pipeline.log" 2>/dev/null; do
  pgrep -f run-gpu.sh > /dev/null || { log "run-gpu.sh is not running and did not complete; not starting full card"; exit 1; }
  sleep 60
done

run_arm() {  # name, then run_lfm25_card_vllm.py model arguments
  local name=$1; shift; local out="$FULL/$name"; local args=(--protocol "$PROTOCOL" --batch-size "$BATCH" "$@" --output "$out")
  if json_is "$out/manifest.json" status completed; then log "skip $name: completed"; return; fi
  if ! json_is "$out/likelihood/receipt.json" passed True; then
    [ ! -e "$out/likelihood" ] || { log "$name: incomplete likelihood dir; inspect and remove it"; exit 1; }
    log "start $name likelihood"; "$EVAL_PY" scripts/evaluation/run_lfm25_card_vllm.py --phase likelihood "${args[@]}" >> "$LOGS/full-$name-likelihood.log" 2>&1
  fi
  if ! json_is "$out/manifest.json" status generated completed; then
    log "start $name generate (resumable)"; "$EVAL_PY" scripts/evaluation/run_lfm25_card_vllm.py --phase generate "${args[@]}" >> "$LOGS/full-$name-generate.log" 2>&1
  fi
  log "start $name score"; "$EVAL_PY" scripts/evaluation/run_lfm25_card_vllm.py --phase score "${args[@]}" >> "$LOGS/full-$name-score.log" 2>&1
  json_is "$out/manifest.json" status completed || { log "$name incomplete"; exit 1; }
  log "passed $name"
}

json_is "$EXPORT/merge-receipt.json" passed True || { log "missing validated export $EXPORT"; exit 1; }
run_arm routed-cpt --arm cpt --model "$EXPORT"
cp "$EXPORT/merge-receipt.json" "$FULL/routed-cpt/merge-receipt.json"
run_arm original --arm original --model LiquidAI/LFM2.5-8B-A1B --revision dd83f5cb02aa2938b66bba9a9998d38d0517c1f3

CMP="$FULL/comparison"
if [ ! -e "$CMP" ]; then
  "$EVAL_PY" scripts/evaluation/compare_lfm25_arms.py --arm original="$FULL/original" --arm routed-cpt="$FULL/routed-cpt" \
    --output "$CMP" > "$LOGS/full-compare.log" 2>&1
  log "comparison written to $CMP"
fi
log "full card complete; nothing published"
