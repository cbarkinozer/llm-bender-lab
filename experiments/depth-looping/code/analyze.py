"""Paired analysis of every evaluated arm against the baseline arm (same items, same settings).

  python analyze.py --model-dir ../qwen3.5-0.8b --baseline E0
Reads results/eval/*/<arm>/samples_*.jsonl.gz, results/probe/<arm>.json, results/validation/<arm>.json.
Writes results/analysis/{comparison.csv, summary.json, report.md}.
Binary metrics: exact McNemar test on discordant pairs, paired bootstrap 95% CI (10k, seed 1234), Holm across the
the 0-shot MC tasks (MC_TASKS) per arm. Perplexity: corpus word perplexity, bootstrap over documents.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
from pathlib import Path

import numpy as np
from scipy.stats import binomtest

SEED, N_BOOT = 1234, 10000
MC_TASKS = ["arc_easy", "arc_challenge", "hellaswag"]  # trimmed 2026-12-04, see depth-looping-v1.yaml
PRIMARY = {"arc_easy": "acc_norm", "arc_challenge": "acc_norm", "hellaswag": "acc_norm", "piqa": "acc_norm",
           "winogrande": "acc", "boolq": "acc"}
TAGS = {"0shot": "eval-v1-0shot-float32-cuda", "wikitext": "eval-v1-0shot-float32-cuda-wikitext",
        "5shot": "eval-v1-5shot-float32-cuda", "ifeval": "eval-v1-0shot-chat-float32-cuda"}


def load_samples(path: Path) -> dict:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return {r["doc_id"]: r for r in map(json.loads, f)}


def paired_binary(base: dict, arm: dict, key: str, rng) -> dict:
    ids = sorted(set(base) & set(arm))
    if len(ids) != len(base) or len(ids) != len(arm):
        raise ValueError(f"item sets differ: base {len(base)} arm {len(arm)} common {len(ids)}")
    b = np.array([float(base[i][key]) for i in ids])
    a = np.array([float(arm[i][key]) for i in ids])
    n01, n10 = int(((b == 0) & (a == 1)).sum()), int(((b == 1) & (a == 0)).sum())
    p = binomtest(min(n01, n10), n01 + n10, 0.5).pvalue if n01 + n10 else 1.0
    idx = rng.integers(0, len(ids), (N_BOOT, len(ids)))
    boots = (a[idx] - b[idx]).mean(1)
    d = a.mean() - b.mean()
    return {"n": len(ids), "base": b.mean(), "arm": a.mean(), "delta_pp": 100 * d,
            "rel_pct": 100 * d / b.mean() if b.mean() else float("nan"),
            "ci_lo_pp": 100 * np.percentile(boots, 2.5), "ci_hi_pp": 100 * np.percentile(boots, 97.5),
            "fixed": n01, "broken": n10, "p": p, "_diff": a - b}


def corpus_ppl(rows: dict, ids) -> float:
    ll = sum(rows[i]["word_perplexity"][0] for i in ids)
    words = sum(rows[i]["word_perplexity"][1] for i in ids)
    return math.exp(-ll / words)


def paired_ppl(base: dict, arm: dict, rng) -> dict:
    ids = sorted(set(base) & set(arm))
    if len(ids) != len(base) or len(ids) != len(arm):
        raise ValueError("wikitext document sets differ")
    pb, pa = corpus_ppl(base, ids), corpus_ppl(arm, ids)
    llb = np.array([base[i]["word_perplexity"][0] for i in ids])
    lla = np.array([arm[i]["word_perplexity"][0] for i in ids])
    w = np.array([base[i]["word_perplexity"][1] for i in ids])
    idx = rng.integers(0, len(ids), (N_BOOT, len(ids)))
    ratio = np.exp(-lla[idx].sum(1) / w[idx].sum(1)) / np.exp(-llb[idx].sum(1) / w[idx].sum(1))
    return {"n": len(ids), "base": pb, "arm": pa, "rel_pct": 100 * (pa / pb - 1),
            "ci_lo_pct": 100 * (np.percentile(ratio, 2.5) - 1), "ci_hi_pct": 100 * (np.percentile(ratio, 97.5) - 1)}


def holm(ps: list[float]) -> list[float]:
    order = sorted(range(len(ps)), key=lambda i: ps[i])
    adj, run = [0.0] * len(ps), 0.0
    for rank, i in enumerate(order):
        run = max(run, min(1.0, (len(ps) - rank) * ps[i]))
        adj[i] = run
    return adj


def arms_in(model_dir: Path, tag: str) -> list[str]:
    d = model_dir / "results" / "eval" / tag
    return sorted(p.name for p in d.iterdir() if p.is_dir()) if d.exists() else []


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model-dir", required=True, type=Path)
    ap.add_argument("--baseline", required=True)
    args = ap.parse_args()
    rng = np.random.default_rng(SEED)
    md, B = args.model_dir, args.baseline
    ev = md / "results" / "eval"
    rows: list[dict] = []
    summary: dict = {"baseline": B, "arms": {}}

    for arm in [a for a in arms_in(md, TAGS["0shot"]) if a != B]:
        S = summary["arms"].setdefault(arm, {})
        val = md / "results" / "validation" / f"{arm}.json"
        S["validation_passed"] = json.loads(val.read_text())["passed"] if val.exists() else None
        mc, diffs = {}, {}
        for t in MC_TASKS:
            pb, pa = ev / TAGS["0shot"] / B / f"samples_{t}.jsonl.gz", ev / TAGS["0shot"] / arm / f"samples_{t}.jsonl.gz"
            if not (pb.exists() and pa.exists()):
                continue
            sb, sa = load_samples(pb), load_samples(pa)
            for metric in ("acc", "acc_norm"):
                if metric not in next(iter(sb.values())):
                    continue
                r = paired_binary(sb, sa, metric, rng)
                if metric == PRIMARY[t]:
                    mc[t], diffs[t] = r, r.pop("_diff")
                else:
                    r.pop("_diff")
                rows.append({"arm": arm, "suite": "0shot", "task": t, "metric": metric,
                             "primary": metric == PRIMARY[t], **r})
        if len(mc) == len(MC_TASKS):
            for t, padj in zip(MC_TASKS, holm([mc[t]["p"] for t in MC_TASKS])):
                mc[t]["p_holm"] = padj
                for r in rows:
                    if r["arm"] == arm and r["suite"] == "0shot" and r["task"] == t and r["primary"]:
                        r["p_holm"] = padj
            # macro average of primary metrics; CI by resampling each task independently
            macro_b = np.mean([mc[t]["base"] for t in MC_TASKS])
            macro_d = np.mean([mc[t]["delta_pp"] for t in MC_TASKS])
            boots = np.mean([diffs[t][rng.integers(0, len(diffs[t]), (N_BOOT, len(diffs[t])))].mean(1)
                             for t in MC_TASKS], axis=0) * 100
            S["macro_0shot"] = {"base": 100 * macro_b, "delta_pp": macro_d, "ci_lo_pp": np.percentile(boots, 2.5),
                                "ci_hi_pp": np.percentile(boots, 97.5)}
        S["mc_0shot"] = mc

        pw_b, pw_a = ev / TAGS["wikitext"] / B / "samples_wikitext.jsonl.gz", ev / TAGS["wikitext"] / arm / "samples_wikitext.jsonl.gz"
        if pw_b.exists() and pw_a.exists():
            S["wikitext"] = paired_ppl(load_samples(pw_b), load_samples(pw_a), rng)
            rows.append({"arm": arm, "suite": "0shot", "task": "wikitext", "metric": "word_perplexity", **S["wikitext"]})

        for t in ("arc_easy", "arc_challenge"):
            p5b, p5a = ev / TAGS["5shot"] / B / f"samples_{t}.jsonl.gz", ev / TAGS["5shot"] / arm / f"samples_{t}.jsonl.gz"
            if p5b.exists() and p5a.exists():
                r = paired_binary(load_samples(p5b), load_samples(p5a), "acc_norm", rng)
                r.pop("_diff")
                S.setdefault("arc_5shot", {})[t] = r
                rows.append({"arm": arm, "suite": "5shot", "task": t, "metric": "acc_norm", **r})

        pib, pia = ev / TAGS["ifeval"] / B / "samples_ifeval.jsonl.gz", ev / TAGS["ifeval"] / arm / "samples_ifeval.jsonl.gz"
        if pib.exists() and pia.exists():
            sb, sa = load_samples(pib), load_samples(pia)
            for metric in ("prompt_level_strict_acc", "prompt_level_loose_acc"):
                r = paired_binary(sb, sa, metric, rng)
                r.pop("_diff")
                S.setdefault("ifeval", {})[metric] = r
                rows.append({"arm": arm, "suite": "chat", "task": "ifeval", "metric": metric, **r})
            inst = lambda s: np.mean([x for v in s.values() for x in v["inst_level_strict_acc"]])  # noqa: E731
            S["ifeval"]["inst_level_strict_acc"] = {"base": inst(sb), "arm": inst(sa),
                                                    "delta_pp": 100 * (inst(sa) - inst(sb))}

    probes = {}
    for p in sorted((md / "results" / "probe").glob("*.json")) if (md / "results" / "probe").exists() else []:
        j = json.loads(p.read_text(encoding="utf-8"))
        probes[j["arm"]] = {**j["repetition"], **{k: v for k, v in j["efficiency"].items() if not k.endswith("_times_s")},
                            **j["size"]}
    if B in probes:
        for a, v in probes.items():
            v["prefill_rel"] = v["prefill_tokens_per_s"] / probes[B]["prefill_tokens_per_s"]
            v["decode_rel"] = v["decode_tokens_per_s"] / probes[B]["decode_tokens_per_s"]
    summary["probes"] = probes

    out = md / "results" / "analysis"
    out.mkdir(parents=True, exist_ok=True)
    keys = sorted({k for r in rows for k in r})
    with open(out / "comparison.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    clean = json.loads(json.dumps(summary, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
    (out / "summary.json").write_text(json.dumps(clean, indent=2) + "\n", encoding="utf-8")
    (out / "report.md").write_text(render(summary, B), encoding="utf-8")
    print((out / "report.md").read_text(encoding="utf-8"))


def fmt_p(p) -> str:
    return "–" if p is None else (f"{p:.1e}" if p < 1e-3 else f"{p:.3f}")


def render(S: dict, B: str) -> str:
    L = [f"# Paired comparison vs {B}", "", "Δ in percentage points (pp); CI = paired bootstrap 95%; p = exact "
         "McNemar; p_holm = Holm across the three 0-shot tasks within an arm.", ""]
    arms = list(S["arms"])
    L += ["## 0-shot macro (primary metric per task) and WikiText-2 word perplexity", "",
          "| Arm | valid | macro base | Δ macro [CI] | wikitext PPL | Δ% [CI] |", "|---|---|---:|---:|---:|---:|"]
    for a in arms:
        s, m, w = S["arms"][a], S["arms"][a].get("macro_0shot"), S["arms"][a].get("wikitext")
        L.append(f"| {a} | {s.get('validation_passed')} | " + (f"{m['base']:.2f} | {m['delta_pp']:+.2f} "
                 f"[{m['ci_lo_pp']:+.2f}, {m['ci_hi_pp']:+.2f}]" if m else "– | –") + " | "
                 + (f"{w['arm']:.3f} (base {w['base']:.3f}) | {w['rel_pct']:+.2f} [{w['ci_lo_pct']:+.2f}, "
                    f"{w['ci_hi_pct']:+.2f}]" if w else "– | –") + " |")
    for t in MC_TASKS:
        L += ["", f"## {t} ({PRIMARY[t]}, 0-shot)", "",
              "| Arm | base | arm | Δ pp [CI] | rel % | fixed/broken | p | p_holm |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
        for a in arms:
            r = S["arms"][a].get("mc_0shot", {}).get(t)
            if r:
                L.append(f"| {a} | {100 * r['base']:.2f} | {100 * r['arm']:.2f} | {r['delta_pp']:+.2f} "
                         f"[{r['ci_lo_pp']:+.2f}, {r['ci_hi_pp']:+.2f}] | {r['rel_pct']:+.1f} | {r['fixed']}/{r['broken']} "
                         f"| {fmt_p(r['p'])} | {fmt_p(r.get('p_holm'))} |")
    if any("arc_5shot" in S["arms"][a] for a in arms):
        L += ["", "## ARC 5-shot (acc_norm)", "", "| Arm | task | base | arm | Δ pp [CI] | p |", "|---|---|---:|---:|---:|---:|"]
        for a in arms:
            for t, r in S["arms"][a].get("arc_5shot", {}).items():
                L.append(f"| {a} | {t} | {100 * r['base']:.2f} | {100 * r['arm']:.2f} | {r['delta_pp']:+.2f} "
                         f"[{r['ci_lo_pp']:+.2f}, {r['ci_hi_pp']:+.2f}] | {fmt_p(r['p'])} |")
    if any("ifeval" in S["arms"][a] for a in arms):
        L += ["", "## IFEval (chat template, thinking off)", "",
              "| Arm | prompt strict base→arm | Δ pp [CI] | p | prompt loose Δ pp | inst strict Δ pp |",
              "|---|---:|---:|---:|---:|---:|"]
        for a in arms:
            r = S["arms"][a].get("ifeval")
            if r:
                ps, pl, it = r["prompt_level_strict_acc"], r["prompt_level_loose_acc"], r["inst_level_strict_acc"]
                L.append(f"| {a} | {100 * ps['base']:.2f}→{100 * ps['arm']:.2f} | {ps['delta_pp']:+.2f} "
                         f"[{ps['ci_lo_pp']:+.2f}, {ps['ci_hi_pp']:+.2f}] | {fmt_p(ps['p'])} | {pl['delta_pp']:+.2f} "
                         f"| {it['delta_pp']:+.2f} |")
    if S["probes"]:
        L += ["", "## Repetition and efficiency (fp32, HF, batch 1; relative throughput only)", "",
              "| Arm | layers | params | mean rep-4 | loop frac | distinct-2 | prefill tok/s (rel) | decode tok/s (rel) "
              "| peak GiB | file GB |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for a, v in S["probes"].items():
            L.append(f"| {a} | {v['num_hidden_layers']} | {v['loaded_params'] / 1e6:.0f}M | {v['mean_rep4']:.3f} | "
                     f"{v['loop_fraction']:.2f} | {v['mean_distinct2']:.3f} | {v['prefill_tokens_per_s']:.0f} "
                     f"({v.get('prefill_rel', float('nan')):.2f}) | {v['decode_tokens_per_s']:.1f} "
                     f"({v.get('decode_rel', float('nan')):.2f}) | {v['peak_cuda_memory_gib']:.2f} | "
                     f"{v['safetensors_bytes'] / 1e9:.2f} |")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
