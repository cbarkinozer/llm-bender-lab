#!/usr/bin/env bash
# Run inside a Linux/WSL2 CUDA host, from the repository root. Never starts training.
set -euo pipefail
TASK_ROOT="${LFM25_WORK_ROOT:-/workspace/lfm25-moe}"
mkdir -p "$TASK_ROOT"
export HF_HOME="$TASK_ROOT/hf-cache"
export PIP_CACHE_DIR="$TASK_ROOT/pip-cache"
export WANDB_DIR="$TASK_ROOT/wandb"
mkdir -p "$HF_HOME" "$PIP_CACHE_DIR" "$WANDB_DIR"
python3 -m venv "$TASK_ROOT/venv"
PY="$TASK_ROOT/venv/bin/python"
"$PY" -m pip install --upgrade pip
"$PY" -m pip install torch==2.9.1 torchvision==0.24.1 --index-url https://download.pytorch.org/whl/cu128
"$PY" -c 'import torch; assert torch.cuda.is_available(); assert torch.cuda.is_bf16_supported(); print(torch.__version__, torch.cuda.get_device_name(0))'
"$PY" -m pip install -r experiments/turkish-capability/lfm2.5-8b-a1b/exp-001-qlora-cpt/requirements-gpu.txt
"$PY" -m pip check
"$PY" -c 'import unsloth; import unsloth_zoo.temporary_patches.lfm2_moe; import unsloth_zoo.temporary_patches.moe_utils_bnb4bit; from peft import LoraConfig; assert "target_parameters" in LoraConfig.__dataclass_fields__; print("MoE patch imports passed; real GPU smoke still required")'
"$PY" -m pip freeze > "$TASK_ROOT/requirements-resolved.txt"
printf 'Environment prepared. Python: %s\n' "$PY"
