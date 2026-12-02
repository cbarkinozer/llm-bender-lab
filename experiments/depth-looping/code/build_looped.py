"""Build one looped checkpoint (HF format) from a named arm or explicit window arguments.

  python build_looped.py --model-dir ../qwen3.5-0.8b --arm E2 --out D:/ckpt/qwen35-E2
  python build_looped.py --model-dir ../qwen3-0.6b-base --start 12 --end 15 --order layer --out ...
One checkpoint per call. Window-mode arms store undamped copies (damping is applied by wrappers at load time).
The source snapshot is hashed before and after; a manifest (looping.json) is written next to the weights.
"""
from __future__ import annotations

import argparse
import json
import platform
import shutil
from pathlib import Path

import torch
import yaml
from huggingface_hub import snapshot_download
from safetensors.torch import load_file, save_file

from looping import (LoopSpec, arch_of, build_config, build_state_dict, interval_consistent, sha256_file,
                     spec_dict, spec_from)

SKIP_FILES = {"model.safetensors.index.json", ".gitattributes", "README.md", "config.json"}


def load_arms(model_dir: Path) -> dict:
    return yaml.safe_load((model_dir / "arms.yaml").read_text(encoding="utf-8"))


def source_snapshot(arms: dict) -> Path:
    bm = arms["base_model"]
    return Path(snapshot_download(bm["name"], revision=bm["revision"]))


def snapshot_hashes(src: Path) -> dict[str, str]:
    return {p.name: sha256_file(p) for p in sorted(src.iterdir()) if p.is_file()}


def load_source(src: Path) -> tuple[dict, dict[str, torch.Tensor]]:
    cfg = json.loads((src / "config.json").read_text(encoding="utf-8"))
    tensors: dict[str, torch.Tensor] = {}
    for f in sorted(src.glob("*.safetensors")):
        tensors.update(load_file(f))
    return cfg, tensors


def materialize(arms: dict, name: str, spec: LoopSpec, out: Path) -> dict:
    """Write the export checkpoint for `spec` to `out`; return its manifest."""
    src = source_snapshot(arms)
    before = snapshot_hashes(src)
    src_cfg, tensors = load_source(src)
    arch = arch_of(src_cfg)
    src_types = arch.layer_types(src_cfg)
    spec.validate(len(src_types))
    new_tensors, prov = build_state_dict(tensors, spec, arch, src_types)
    new_cfg = build_config(src_cfg, spec.export_spec(), arch)
    del tensors

    out.mkdir(parents=True, exist_ok=True)
    save_file(new_tensors, out / "model.safetensors", metadata={"format": "pt"})
    (out / "config.json").write_text(json.dumps(new_cfg, indent=2) + "\n", encoding="utf-8")
    for p in src.iterdir():
        if p.is_file() and p.suffix != ".safetensors" and p.name not in SKIP_FILES:
            shutil.copyfile(p, out / p.name)
    if snapshot_hashes(src) != before:
        raise SystemExit("SOURCE SNAPSHOT CHANGED during build; aborting")

    tc = arch.text_cfg(new_cfg)
    new_types = arch.layer_types(new_cfg)
    interval = tc.get("full_attention_interval")
    manifest = {
        "arm": name,
        "spec": spec_dict(spec),
        "stored_weights": spec_dict(spec.export_spec()),
        "load_time_wrappers": spec.mode == "window" and spec.damping != 1.0,
        "base_model": arms["base_model"],
        "arch": arch.name,
        "source_sha256": before,
        "layer_map": spec.layer_map(len(src_types)),
        "num_hidden_layers": tc["num_hidden_layers"],
        "layer_types": new_types,
        "interval_pattern_consistent": interval_consistent(new_types, interval) if interval else None,
        "text_params": sum(t.numel() for k, t in new_tensors.items() if k.startswith(arch.layer_prefix.split("layers.")[0])),
        "scaled_tensors": [r for r in prov if r["scale"] != 1.0],
        "output_sha256": {"model.safetensors": sha256_file(out / "model.safetensors"),
                          "config.json": sha256_file(out / "config.json")},
        "environment": {"python": platform.python_version(), "torch": torch.__version__,
                        "transformers": __import__("transformers").__version__,
                        "safetensors": __import__("safetensors").__version__},
    }
    (out / "looping.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def load_arm_model(arms: dict, name: str, workdir: Path, dtype=torch.float32, device: str = "cpu"):
    """Load an arm ready for inference: identity -> source; else build to workdir/name, load, install wrappers.
    Returns (model, manifest or None). Caller deletes workdir/name when done."""
    from transformers import AutoModelForCausalLM

    from looping import apply_window_mode

    spec = spec_from(arms["arms"][name])
    if spec.is_identity:
        path, manifest = source_snapshot(arms), None
    else:
        path = workdir / name
        if path.exists():
            shutil.rmtree(path)
        manifest = materialize(arms, name, spec, path)
    model = AutoModelForCausalLM.from_pretrained(path, dtype=dtype).to(device).eval()
    if spec.mode == "window":
        apply_window_mode(model, spec)
    return model, manifest


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model-dir", required=True, type=Path)
    ap.add_argument("--arm")
    ap.add_argument("--start", type=int)
    ap.add_argument("--end", type=int)
    ap.add_argument("--passes", type=int, default=2)
    ap.add_argument("--damping", type=float, default=0.5)
    ap.add_argument("--mode", choices=["branch", "window"], default="branch")
    ap.add_argument("--order", choices=["block", "layer"], default="block")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--overwrite", action="store_true")
    args = ap.parse_args()

    arms = load_arms(args.model_dir)
    if args.arm:
        name, spec = args.arm, spec_from(arms["arms"][args.arm])
    elif args.start is not None and args.end is not None:
        spec = LoopSpec(args.start, args.end, args.passes, args.damping, args.mode, args.order)
        name = f"custom-{args.start}-{args.end}-p{args.passes}-d{args.damping:g}-{args.mode}-{args.order}"
    else:
        raise SystemExit("give --arm or both --start and --end")
    if args.out.exists() and any(args.out.iterdir()) and not args.overwrite:
        raise SystemExit(f"{args.out} is not empty (use --overwrite)")
    m = materialize(arms, name, spec, args.out)
    print(json.dumps({k: m[k] for k in ("arm", "spec", "num_hidden_layers", "interval_pattern_consistent",
                                         "text_params", "load_time_wrappers")}, indent=2))
    print(f"scaled tensors: {len(m['scaled_tensors'])}; wrote {args.out}")


if __name__ == "__main__":
    main()
