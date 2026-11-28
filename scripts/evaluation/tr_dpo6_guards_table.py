"""Guard table for exp-006 (rule 4): every arm against the parent exp-021 on the registered guards, margin -2 points.

  python tr_dpo6_guards_table.py --root RESULTS_DIR --out guards.json [--arms dpo-s101 sft-s101 dpo-s102 sft-s102]
RESULTS_DIR is the unpacked exp006-guard-results.tar.gz (sft-core/, runs/, belebele-runs/, turblimp/, guard-runs/).

IFEval (strict, thinking off: the 270 and the 271 other prompts together; thinking on: 270) and HumanEval are paired item by item: the rule holds when the
lower end of the paired 95% interval of (arm minus parent) is above -2 points. Belebele (restricted accuracy), TurBLiMP macro accuracy, the exp-021 final
math test (group rate) and the eval-v2 math / tool-call accuracies come as summaries only, so the rule is read as: point difference at least -2 points
(weaker than a paired interval; stated as such in the README).
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tr_dpo_guards_table as G  # noqa: E402

MARGIN = -0.02
PAIRED = [('ifeval_strict_off', 'ifeval', 'off', 'ifeval_strict', True), ('ifeval_strict_on', 'ifeval', 'on', 'ifeval_strict', False),
          ('humaneval_off', 'humaneval', 'off', 'humaneval', False), ('humaneval_on', 'humaneval', 'on', 'humaneval', False)]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--root', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--arms', nargs='+', default=['dpo-s101', 'sft-s101', 'dpo-s102', 'sft-s102'])
    args = ap.parse_args()
    root, arms = args.root, args.arms
    models = ['exp021'] + arms
    rep: dict = dict(margin=MARGIN, arms=arms, checks={})

    def add(name, arm, diff, ok, **extra):
        rep['checks'].setdefault(name, {})[arm] = dict(diff=diff, ok=ok, **extra)

    for name, task, mode, field, rest in PAIRED:
        base = G.items(root, 'exp021', task, mode, field, rest)
        for a in arms:
            v = G.mcnemar(base, G.items(root, a, task, mode, field, rest))
            add(name, a, v['diff'], v['ci95'][0] > MARGIN, ci95=v['ci95'], n=v['n'], base=v['base'], cand=v['cand'], mcnemar_p=v['mcnemar_p'])
    bel = {m: json.loads((root / 'belebele-runs' / m / 'summary.json').read_text()) for m in models}
    for lang in ('en', 'tr'):
        for a in arms:
            d = bel[a][lang]['restricted_acc'] - bel['exp021'][lang]['restricted_acc']
            add(f'belebele_{lang}', a, d, d >= MARGIN, base=bel['exp021'][lang]['restricted_acc'], cand=bel[a][lang]['restricted_acc'])
    turb = {m: json.loads((root / 'turblimp' / m / 'scores.json').read_text())['macro_accuracy'] for m in models}
    for a in arms:
        add('turblimp_macro', a, turb[a] - turb['exp021'], turb[a] - turb['exp021'] >= MARGIN, base=turb['exp021'], cand=turb[a])
    fin = {m: json.loads((root / 'sft-core' / f'verified-{m}-final.summary.json').read_text())['math_final_test/on']['group_rate'] for m in models}
    for a in arms:
        add('final_math_group_on', a, fin[a] - fin['exp021'], fin[a] - fin['exp021'] >= MARGIN, base=fin['exp021'], cand=fin[a])
    ev = {}
    for m in models:
        s = json.loads((root / 'runs' / f'{m}-think-on' / 'summary.json').read_text())['seeds']['3407']['summary']
        ev[m] = {f'{t}_{lang}': s[f'{t}/{lang}']['accuracy'] for t in ('math', 'symbolic', 'toolcall') for lang in ('en', 'tr')}
    for key in sorted(ev['exp021']):
        for a in arms:
            d = ev[a][key] - ev['exp021'][key]
            add(f'evalv2_{key}', a, d, d >= MARGIN, base=ev['exp021'][key], cand=ev[a][key])
    rep['rule4_pass'] = {a: all(c[a]['ok'] for c in rep['checks'].values()) for a in arms}
    rep['rule4_pass_dpo_arms'] = all(v for a, v in rep['rule4_pass'].items() if a.startswith('dpo'))
    args.out.write_text(json.dumps(rep, indent=1, ensure_ascii=False) + '\n', encoding='utf-8', newline='\n')
    print(f'{"check":24}' + ''.join(f'{a:>14}' for a in arms) + '   (points vs exp-021; * = below -2 margin)')
    for name, c in rep['checks'].items():
        print(f'{name:24}' + ''.join(f'{100 * c[a]["diff"]:+10.1f}{"*" if not c[a]["ok"] else " "}   ' for a in arms))
    print('rule 4 pass per arm:', rep['rule4_pass'], '| both dpo arms:', rep['rule4_pass_dpo_arms'])


if __name__ == '__main__':
    main()
