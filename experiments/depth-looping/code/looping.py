"""Training-free damped layer looping for pre-norm Qwen decoders (Qwen3 dense, Qwen3.5 hybrid DeltaNet/attention).

Loop order (which layers repeat):
  block: window a..b runs `passes` times as a unit:  ..., a..b, a..b, ...   (paper block-mode)
  layer: each window layer repeats in place:         ..., a,a, a+1,a+1, ... (paper layer-mode)
Damping (how a repeat is damped), see ../README.md "Mathematics":
  branch: every residual branch of every repeat is scaled, h <- h + a*f(h). Exactly representable as weights
          (mixer output proj and down_proj * a), so it exports to a plain HF/GGUF checkpoint.
  window: x <- x + a*(g(x) - x) per repeat unit (whole window for block order, one layer for layer order).
          Paper Eq. 10. Needs the unit input at the unit end, so it is applied by wrappers at load time.
Both damping forms coincide when a == 1. passes == 1 with a < 1 is a no-extra-depth shrinkage control.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

import torch

# Last linear map of each residual branch; nothing nonlinear or normalizing sits after it.
MIXER_OUT = {"linear_attention": "linear_attn.out_proj", "full_attention": "self_attn.o_proj",
             "sliding_attention": "self_attn.o_proj"}
MLP_OUT = "mlp.down_proj"


@dataclass(frozen=True)
class Arch:
    """Where decoder layers live in the checkpoint and how the config describes them."""
    name: str
    layer_prefix: str  # checkpoint key prefix before the layer index
    text_config_key: str | None  # None: layer fields at the config top level

    @property
    def layer_re(self) -> re.Pattern:
        return re.compile("^(" + re.escape(self.layer_prefix) + r")(\d+)\.(.+)$")

    def text_cfg(self, cfg: dict) -> dict:
        return cfg[self.text_config_key] if self.text_config_key else cfg

    def layer_types(self, cfg: dict) -> list[str]:
        tc = self.text_cfg(cfg)
        return list(tc.get("layer_types") or ["full_attention"] * tc["num_hidden_layers"])


ARCHS = {
    "qwen3_5": Arch("qwen3_5", "model.language_model.layers.", "text_config"),
    "qwen3": Arch("qwen3", "model.layers.", None),
}


def arch_of(cfg: dict) -> Arch:
    mt = cfg["model_type"]
    if mt not in ARCHS:
        raise ValueError(f"unsupported model_type {mt!r}; damping assumptions unverified for it")
    return ARCHS[mt]


@dataclass(frozen=True)
class LoopSpec:
    start: int  # first window layer (0-based, inclusive)
    end: int  # last window layer (inclusive)
    passes: int = 2  # executions of each window layer
    damping: float = 1.0  # coefficient a, applied to every execution, originals included
    mode: str = "branch"  # "branch" | "window"
    order: str = "block"  # "block" | "layer"

    @property
    def width(self) -> int:
        return self.end - self.start + 1

    @property
    def is_identity(self) -> bool:
        return self.passes == 1 and self.damping == 1.0

    @property
    def unit(self) -> int:
        """Layers per damping unit in window mode."""
        return self.width if self.order == "block" else 1

    def validate(self, n_layers: int) -> None:
        if not (0 <= self.start <= self.end < n_layers):
            raise ValueError(f"window [{self.start},{self.end}] outside 0..{n_layers - 1}")
        if self.passes < 1:
            raise ValueError("passes must be >= 1")
        if not (0.0 < self.damping <= 1.0):
            raise ValueError("damping must be in (0, 1]")
        if self.mode not in ("branch", "window") or self.order not in ("block", "layer"):
            raise ValueError(f"bad mode/order {self.mode!r}/{self.order!r}")

    def layer_map(self, n_layers: int) -> list[int]:
        """Source layer index for every layer of the looped stack."""
        self.validate(n_layers)
        win = list(range(self.start, self.end + 1))
        body = win * self.passes if self.order == "block" else [i for i in win for _ in range(self.passes)]
        return list(range(self.start)) + body + list(range(self.end + 1, n_layers))

    def window_positions(self) -> range:
        """New-stack indices covered by any execution of the window."""
        return range(self.start, self.start + self.passes * self.width)

    def export_spec(self) -> "LoopSpec":
        """Weights to put on disk: window mode stores undamped copies and damps via wrappers at load time."""
        return self if self.mode == "branch" else LoopSpec(self.start, self.end, self.passes, 1.0, "branch",
                                                           self.order)


def spec_from(d: dict) -> LoopSpec:
    return LoopSpec(int(d["start"]), int(d["end"]), int(d["passes"]), float(d["damping"]),
                    d.get("mode", "branch"), d.get("order", "block"))


def interval_consistent(layer_types: list[str], interval: int) -> bool:
    """llama.cpp's qwen35 loader derives layer kinds from full_attention_interval unless a per-layer array exists."""
    expected = ["linear_attention" if (i + 1) % interval else "full_attention" for i in range(len(layer_types))]
    return expected == layer_types


def check_branch_tensors(tensors: dict[str, torch.Tensor], arch: Arch, layer_types: list[str]) -> None:
    """Fail loudly if the damping assumption (bias-free linear branch outputs) does not hold."""
    for i, kind in enumerate(layer_types):
        p = f"{arch.layer_prefix}{i}."
        for mod in (MIXER_OUT[kind], MLP_OUT):
            if p + mod + ".weight" not in tensors:
                raise KeyError(f"missing branch output {p + mod}.weight")
            if p + mod + ".bias" in tensors:
                raise ValueError(f"{p + mod} has a bias; weight scaling would not scale the branch output")


def build_state_dict(tensors: dict[str, torch.Tensor], spec: LoopSpec, arch: Arch,
                     src_types: list[str]) -> tuple[dict[str, torch.Tensor], list[dict]]:
    """Return (new tensors, provenance rows) for spec.export_spec(). Never mutates `tensors`."""
    spec = spec.export_spec()
    check_branch_tensors(tensors, arch, src_types)
    lmap = spec.layer_map(len(src_types))
    by_src: dict[int, list[int]] = {}
    for new_i, src_i in enumerate(lmap):
        by_src.setdefault(src_i, []).append(new_i)
    damped = set(spec.window_positions()) if spec.damping != 1.0 else set()
    branch_suffixes = {m + ".weight" for m in (*MIXER_OUT.values(), MLP_OUT)}
    lre = arch.layer_re

    out: dict[str, torch.Tensor] = {}
    prov: list[dict] = []
    for key, t in tensors.items():
        m = lre.match(key)
        if m is None:  # embeddings, final norm, lm_head, vision tower, MTP head: unchanged
            out[key] = t.clone()
            prov.append({"key": key, "source": key, "scale": 1.0})
            continue
        prefix, src_i, suffix = m.group(1), int(m.group(2)), m.group(3)
        for new_i in by_src[src_i]:
            scale = spec.damping if (new_i in damped and suffix in branch_suffixes) else 1.0
            nt = t.clone() if scale == 1.0 else (t.float() * scale).to(t.dtype)
            if scale != 1.0 and not torch.equal(nt.float(), t.float() * scale):
                nt = t.float() * scale  # scale not exact in source dtype (e.g. 0.75 in bf16): store fp32
            out[f"{prefix}{new_i}.{suffix}"] = nt
            prov.append({"key": f"{prefix}{new_i}.{suffix}", "source": key, "scale": scale})
    return out, prov


def build_config(src_config: dict, spec: LoopSpec, arch: Arch) -> dict:
    cfg = json.loads(json.dumps(src_config))
    tc = arch.text_cfg(cfg)
    lmap = spec.layer_map(tc["num_hidden_layers"])
    types = arch.layer_types(src_config)
    if "layer_types" in tc:
        tc["layer_types"] = [types[i] for i in lmap]
    if "max_window_layers" in tc and tc["max_window_layers"] >= tc["num_hidden_layers"]:
        tc["max_window_layers"] = len(lmap)  # keep "no sliding layers" true after growth
    tc["num_hidden_layers"] = len(lmap)
    return cfg


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def spec_dict(spec: LoopSpec) -> dict:
    return asdict(spec)


# ---------------------------------------------------------------- load-time wrappers / runtime reference


class _UnitWrapper(torch.nn.Module):
    """Window damping: remember the unit input at its first layer, emit x + a*(g(x) - x) at its last layer."""

    def __init__(self, layer, state: dict, is_start: bool, is_end: bool, alpha: float):
        super().__init__()
        self.layer, self.state, self.is_start, self.is_end, self.alpha = layer, state, is_start, is_end, alpha

    def forward(self, hidden_states, *args, **kwargs):
        if self.is_start:
            self.state["x"] = hidden_states
        y = self.layer(hidden_states, *args, **kwargs)
        if self.is_end:
            x = self.state.pop("x")
            y = x + self.alpha * (y - x)
        return y


def text_model_of(model):
    """Decoder stack for Qwen3ForCausalLM / Qwen3_5ForCausalLM (model.model) or ConditionalGeneration."""
    inner = model.model
    return getattr(inner, "language_model", inner)


def branch_out_modules(layer) -> list[torch.nn.Module]:
    mixer = layer.linear_attn.out_proj if hasattr(layer, "linear_attn") else layer.self_attn.o_proj
    return [mixer, layer.mlp.down_proj]


def wrap_window_units(layers: list, spec: LoopSpec) -> list:
    """Apply window-mode damping to an expanded layer list (new-stack positions). Returns a new list."""
    if spec.mode != "window" or spec.damping == 1.0:
        return list(layers)
    out, state, u = list(layers), {}, spec.unit
    for k, pos in enumerate(spec.window_positions()):
        out[pos] = _UnitWrapper(layers[pos], state, k % u == 0, k % u == u - 1, spec.damping)
    return out


def apply_window_mode(model, spec: LoopSpec):
    """For a model loaded from spec.export_spec() weights: install window damping in place (cache-safe)."""
    tm = text_model_of(model)
    spec.validate(len(tm.layers) - (spec.passes - 1) * spec.width)  # source depth implied by the expanded stack
    tm.layers = torch.nn.ModuleList(wrap_window_units(list(tm.layers), spec))
    return model


class runtime_loop:
    """Context manager: loop an *unmodified* loaded model via shared modules. Uncached use only (shared layer_idx)."""

    def __init__(self, model, spec: LoopSpec):
        self.model, self.spec = model, spec

    def __enter__(self):
        tm = text_model_of(self.model)
        cfg = tm.config
        self.saved = (tm.layers, cfg.num_hidden_layers, getattr(cfg, "layer_types", None))
        n = len(tm.layers)
        src_types = list(getattr(cfg, "layer_types", None) or ["full_attention"] * n)
        lmap = self.spec.layer_map(n)
        orig = list(tm.layers)
        layers = [orig[i] for i in lmap]
        self.hooks = []
        if self.spec.mode == "branch" and self.spec.damping != 1.0:
            a = self.spec.damping
            for i in range(self.spec.start, self.spec.end + 1):
                for mod in branch_out_modules(orig[i]):
                    self.hooks.append(mod.register_forward_hook(lambda _m, _i, out, a=a: out * a))
        layers = wrap_window_units(layers, self.spec)
        tm.layers = torch.nn.ModuleList(layers)
        cfg.num_hidden_layers = len(layers)
        if self.saved[2] is not None:
            cfg.layer_types = [src_types[i] for i in lmap]
        return self.model

    def __exit__(self, *_exc):
        tm = text_model_of(self.model)
        tm.layers, tm.config.num_hidden_layers = self.saved[0], self.saved[1]
        if self.saved[2] is not None:
            tm.config.layer_types = self.saved[2]
        for h in self.hooks:
            h.remove()
        return False
