#!/usr/bin/env bash
set -euo pipefail
# Separate inference environment (merge + vLLM screen), same pins as the exp-002 screen run.
TASK_ROOT="${LFM25_SFT_WORK_ROOT:-/workspace/lfm25-sft}"
python3 -m venv "$TASK_ROOT/eval-venv"
PY="$TASK_ROOT/eval-venv/bin/python"
"$PY" -m pip install --no-cache-dir 'vllm==0.30.0' 'transformers==5.18.0' 'peft==0.21.3' 'absl-py==2.3.1' 'langdetect==1.0.9' 'nltk==3.9.2' 'immutabledict==4.2.2'
"$PY" -m pip check
"$PY" -c 'import nltk,sys; assert nltk.download("punkt",download_dir=sys.argv[1]); assert nltk.download("punkt_tab",download_dir=sys.argv[1])' "$TASK_ROOT/nltk_data"
"$PY" -m pip freeze > "$TASK_ROOT/eval-environment.txt"
echo evaluation_environment_ready
