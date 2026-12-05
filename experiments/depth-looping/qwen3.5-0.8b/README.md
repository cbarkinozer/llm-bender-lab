# depth-looping / qwen3.5-0.8b

Training-free layer looping: re-run a window of decoder layers with damped residual steps, with no
gradients, new parameters or data. The question is whether added depth alone changes capability on a hybrid
Gated DeltaNet + gated-attention model. **Looping is the hypothesis under test, not an assumption.**

## Question and literature

- Chen et al., "Training-Free Looped Transformers", arXiv:2605.23872 (2026-05-22). Damped Euler step over a
  window `g = L_b ∘ … ∘ L_a`: `x ← x + (1/K)(g(x) − x)` (Eq. 10). The paper covers only dense Qwen3,
  Llama-3.2 and MoE models, with no hybrid linear-attention model. Its gains are small (+0.3 to +0.6 pp macro on
  Qwen3 0.6B/1.7B), and it reports window-selection overfitting (Qwen3-0.6B [8–11]: +1.33 on its screen,
  −1.21 on held-out MMLU). Its reference repo link returned 404 on 2026-12-02.
- vaultpls/LFM3-1.7B-Looped: LFM3-1.7B-Base, layers 8–11 ×2. It scales the branch outputs per sublayer
  (its post-norms) by 0.5. Reported ARC-Easy 5-shot +8.4 pp and 0-shot +2.5 pp, BoolQ −0.6 (n.s.).
- What remains open: does this survive a hybrid architecture whose norms differ from LFM3's, and on a post-trained
  (instruct) checkpoint rather than a base model?

## Architecture facts (transformers 5.25.0, `modeling_qwen3_5.py`)

| Item | Qwen3.5-0.8B |
|---|---|
| Layers | 24: `[DeltaNet ×3, full attention] ×6`. Full attention at 3, 7, 11, 15, 19, 23 |
| Residual | **pure pre-norm**: `h += mixer(RMSNorm₁(h)); h += mlp(RMSNorm₂(h))` |
| RMSNorm gain | `x̂ · (1 + w)` (zero-centred `w`) |
| Mixer output | DeltaNet: `out_proj(GatedRMSNorm(core, z))`. Attention: `o_proj(attn · σ(gate))` |
| Biases | none on `out_proj`, `o_proj`, `down_proj` (checked, fail-loud in `looping.py`) |
| Cache | one slot per `layer_idx`, built from `config.layer_types` (KV for attention, conv + recurrent state for DeltaNet) |
| Extra heads | `mtp.*` (1 MTP layer, ignored by HF at load), `model.visual.*` (copied unchanged) |

## Mathematics

Let a window layer be two branches `f₁` (mixer) and `f₂` (MLP).

**Why the LFM3 recipe does not transfer.** LFM3 scales *post*-branch norm weights, because there the norm
output is added to the residual directly. Qwen3.5 has no post-branch norm: both norms are pre-norms, so
scaling them changes the branch *input*. That does not scale its output, since attention, DeltaNet and SiLU
are nonlinear. Also, because the gain is `1 + w`, scaling `w` by 0.5 is not a 0.5 gain anyway.

**Branch-level damping (exportable).** The last op of each branch is a bias-free linear map that comes after
every nonlinearity and normalization. Hence `f(h; α·W_out) = α·f(h; W_out)` exactly, and scaling `o_proj`
or `out_proj` and `down_proj` by α gives `h ← h + α f(h)` for every branch of every pass. It is a plain
`24 + (K−1)·w` layer model with stock cache and loaders. With α = 1/K it is K explicit-Euler sub-steps
per layer *within* a pass. α = 0.5 is a power of two, so the scaled bf16 weights are lossless.

**Window-level damping (paper Eq. 10).** `x ← x + α(g(x) − x)` per pass needs the pass input `x`
at the end of the window. A sequential stack of standard decoder layers has no such skip, so this form is
**not representable as plain weights**. It is implemented only as a runtime reference (`mode: window`).
The two forms coincide at α = 1 (naive looping) and differ otherwise: up to 2.86 logits on smoke prompts for
E2 (`results/validation-E2.json`).

**Cache and recurrent state.** A looped checkpoint gives each physical copy its own `layer_idx`, so the
second pass gets its own KV / conv / recurrent state. This is required, because pass 2 sees different inputs
from pass 1, so sharing pass 1's state would be wrong. The runtime reference reuses modules and is therefore
uncached only.

**GGUF / llama.cpp (investigated, not yet converted).** At llama.cpp `3fcb10c0`, `src/models/qwen35.cpp`
reads an optional per-layer `attention.recurrent_layers` array, else derives `(i+1) % full_attention_interval`.
Windows aligned to 4 (all E1–E5) keep the interval pattern valid (`interval_pattern_consistent` in each
`looping.json`). Non-aligned windows need the per-layer array. The MTP head consumes the final hidden state
and may draft worse after looping. That affects speculative-decoding speed only, not outputs.

**Loop order.** *Block* order repeats the whole window (`8..11, 8..11`). *Layer* order repeats each layer in
place (`8,8, 9,9, …`, the paper's layer mode and the published Qwen3-0.6B recipe). With window damping in layer
order the damping unit is a single layer: `x + α(L(x) − x)`. Its MLP still sees the undamped attention update,
so this is a third, distinct function, and it is not exportable either.

## Arms (`arms.yaml`, all fixed before any benchmark result)

| Arm | Window | Passes | α | Damping | Order | Role |
|---|---|---:|---:|---|---|---|
| E0 | – | 1 | 1.0 | – | – | original model |
| E1 | 8–11 | 2 | 1.0 | branch | block | naive loop, damping control |
| E2 | 8–11 | 2 | 0.5 | branch | block | headline (exportable) |
| E3 | 4–7 | 2 | 0.5 | branch | block | position |
| E4 | 12–15 | 2 | 0.5 | branch | block | position |
| E5 | 16–19 | 2 | 0.5 | branch | block | position |
| E2w | 8–11 | 2 | 0.5 | window | block | paper block mode (load-time wrappers) |
| E2L | 8–11 | 2 | 0.5 | window | layer | published Qwen3-0.6B recipe transferred (added 2026-12-02) |
| E2s | 8–11 | 1 | 0.75 | branch | – | shrinkage control, no extra depth (added 2026-12-02) |

E2L and E2s were added after reading the Qwen3-0.6B replications (see `../qwen3-0.6b-base/README.md`), still
before any benchmark ran. E2s tests the alternative explanation that the gain comes from shrinking the window's
residual updates rather than from extra depth.

## Code (shared, in `../code/`)

| File | Purpose |
|---|---|
| `looping.py` | `LoopSpec` (window, passes, α, damping form, order), architecture adapters (Qwen3, Qwen3.5), state-dict and config surgery, load-time window wrappers, runtime reference (`runtime_loop`) |
| `build_looped.py` | CLI: build one HF checkpoint per call (`--model-dir`, `--arm` or explicit window), manifest `looping.json`; `load_arm_model` for in-memory use |
| `validate_looped.py` | hard correctness checks per arm → `results/validation/<arm>.json` |
| `smoke.py` | coherence, repetition and small WikiText-2 *validation* perplexity → `results/smoke.json` |
| `run_eval.py` | lm-eval (in-memory HFLM) per arm, compact per-item records → `results/eval/<tag>/<arm>/` |

`results/validation-E2.json` and `results/smoke.json` were produced by the first (Qwen3.5-only) version of
the code, before the refactor into `../code/`. That version's smoke test ran arms through `runtime_loop`, uncached.

Environment: Python 3.12.10, torch 2.14.1+cu126, transformers 5.25.0, safetensors 0.8.0, lm-eval 0.4.11,
accelerate 1.16.0 (venv outside the repo). Checkpoints are written outside the repo (`looping.json` manifest inside
each). Never commit them.

## Experiment registry

| ID | Status | Main change | Notes |
|---|---|---|---|
| exp-000-baseline | done | E0, untouched model | ARC-E 61.57, ARC-C 37.54, HellaSwag 49.62, PPL 22.40, IFEval 53.60 |
| exp-001-damped-loop | done | E1, E2 (+E2w, E2L, E2s) | H1 rejected (macro n.s., IFEval −8.9 pp); H2 supported |
| exp-002-loop-position | done | E3, E4, E5 | predicted order holds, but no window beats E0 |

Overall (2026-12-05): training-free looping does not add capability to Qwen3.5-0.8B. The small ARC-E gains are
matched by shrinkage alone (E2s), and looping costs 8–9 pp on IFEval.
