"""Compare matched CPT/SFT/LFM3 cohorts without pooling unrelated metrics."""
import argparse
import json
from pathlib import Path
import random


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def rows(path):
    return [json.loads(s) for s in Path(path).read_text(encoding='utf-8').split('\n') if s.strip()]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cpt',type=Path,required=True)
    p.add_argument('--sft',type=Path,required=True)
    p.add_argument('--lfm3',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    paths={k:getattr(a,k) for k in ['cpt','sft','lfm3']}
    manifests={k:read(v/'manifest.json') for k,v in paths.items()}
    for k,m in manifests.items():
        if m['status']!='completed' or any(m[key]!=manifests['cpt'][key] for key in ['packets','generation']):
            raise ValueError('Incomplete or unmatched run: '+k)
    answers={k:{f:{r['id']:r for r in rows(v/f/'answers.jsonl')} for f in ['cetvel','writing']} for k,v in paths.items()}
    for family in ['cetvel','writing']:
        for name in paths:
            if set(answers[name][family])!=set(answers['cpt'][family]):
                raise ValueError('Prompt IDs differ')
            for rid,row in answers[name][family].items():
                other=answers['cpt'][family][rid]
                for field in ['seed','messages' if family=='cetvel' else 'prompt']:
                    if row[field]!=other[field]:
                        raise ValueError('Prompt/seed differs: '+rid)
    scores={k:read(v/'summary.json') for k,v in paths.items()}
    metrics={}
    for task,key in [('gecturk','exact_match_rate'),('tquad','exact_match'),('xquad_tr','exact_match'),('wmt_en_tr','corpus_chrf'),('mlsum_tr','mean_rougeL')]:
        metrics[task]=dict(metric=key,**{k:s['cetvel'][task][key] for k,s in scores.items()})
    metrics['turblimp']=dict(metric='macro_accuracy',**{k:s['turblimp']['macro_accuracy'] for k,s in scores.items()})
    metrics['writing']=dict(metric='constraint_pass',**{k:s['writing']['constraint_pass'] for k,s in scores.items()})
    for metric in metrics.values():
        metric['sft_minus_cpt']=metric['sft']-metric['cpt']
        metric['sft_minus_lfm3']=metric['sft']-metric['lfm3']
    a.output.mkdir(parents=True,exist_ok=False)
    report=dict(metrics=metrics,manifests=manifests,
        termination={k:{f:scores[k][f]['termination'] for f in ['cetvel','writing']} for k in paths},
        limitations='Same prompts, seeds and decoding; each model uses its native template/EOS. Different architectures, tokenizers, CPT and precision: descriptive comparison, not causal size/MoE attribution. No pooled score.')
    (a.output/'metrics.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    rng=random.Random(3407)
    sheet,key=[],{}
    for rid in sorted(answers['cpt']['writing']):
        names=list(paths);rng.shuffle(names)
        key[rid]=dict(zip('ABC',names))
        sheet.append(dict(id=rid,prompt=answers['cpt']['writing'][rid]['prompt'],
            **{letter:answers[name]['writing'][rid]['raw_output'] for letter,name in zip('ABC',names)},
            naturalness_A_1_to_5=None,naturalness_B_1_to_5=None,naturalness_C_1_to_5=None,
            task_A=None,task_B=None,task_C=None,notes=''))
    (a.output/'blind-writing.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in sheet),encoding='utf-8')
    (a.output/'review-key.json').write_text(json.dumps(key,indent=2)+'\n',encoding='utf-8')


if __name__=='__main__':
    main()
