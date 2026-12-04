#!/usr/bin/env bash
set -euo pipefail
# Repository root, Linux CUDA host. No training is launched by setup.
TASK_ROOT="${LFM25_SFT_WORK_ROOT:-/workspace/lfm25-sft}"
mkdir -p "$TASK_ROOT"
export HF_HOME="$TASK_ROOT/hf-cache"
export PIP_CACHE_DIR="$TASK_ROOT/pip-cache"
export WANDB_DIR="$TASK_ROOT/wandb"
mkdir -p "$HF_HOME" "$PIP_CACHE_DIR" "$WANDB_DIR"
python3 -m venv "$TASK_ROOT/venv"
PY="$TASK_ROOT/venv/bin/python"
"$PY" -m pip install --upgrade pip
"$PY" -m pip install torch==2.9.1 torchvision==0.24.1 --index-url https://download.pytorch.org/whl/cu128
"$PY" -m pip install -r experiments/turkish-capability/lfm2.5-8b-a1b/exp-001-qlora-cpt/requirements-gpu.txt
"$PY" -m pip check
"$PY" -c 'import unsloth; import torch; assert torch.cuda.is_available(); assert torch.cuda.is_bf16_supported(); print(torch.cuda.get_device_name())'
"$PY" -m pip freeze > "$TASK_ROOT/requirements-resolved.txt"
