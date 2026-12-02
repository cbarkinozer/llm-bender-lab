"""Paired task deltas and blinded writing sheet; never pool unrelated metrics."""
import argparse
import json
from pathlib import Path
import random

def read(path): return json.loads(Path(path).read_text(encoding='utf-8'))
def rows(path): return [json.loads(s) for s in Path(path).read_text(encoding='utf-8').split('\n') if s.strip()]
def write(path,obj): Path(path).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def main():
    p=argparse.ArgumentParser(description=__doc__)
    for arm in ['base','cpt','lfm3']: p.add_argument('--'+arm,type=Path,required=True)
    p.add_argument('--original',type=Path,help='Optional untouched LiquidAI checkpoint, same complete protocol')
    p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    runs={arm:getattr(a,arm) for arm in ['base','cpt','lfm3']}
    if a.original: runs['original']=a.original
    manifests={arm:read(path/'manifest.json') for arm,path in runs.items()}
    ref=manifests['base']
    for arm,m in manifests.items():
        if m['status']!='completed' or m.get('baseline_likelihood_only'):
            raise ValueError('Need complete generation and likelihood scores: '+arm)
        if m['protocol']!=ref['protocol'] or m.get('backend','hf')!=ref.get('backend','hf'):
            raise ValueError('Evaluation protocols/backends differ')
    answers={arm:rows(path/'answers.jsonl') for arm,path in runs.items()}
    key=lambda r:(r['family'],r['id'],r['mode'],r['seed'],r['sample'])
    indexed={arm:{key(r):r for r in rr} for arm,rr in answers.items()}
    for arm,rr in indexed.items():
        if len(rr)!=len(answers[arm]) or set(rr)!=set(indexed['base']): raise ValueError('Missing/duplicate jobs')
        for k,r in rr.items():
            original=indexed['base'][k]
            if any(r.get(n)!=original.get(n) for n in ['messages','tools','max_new_tokens','gold','gold_calls']):
                raise ValueError('Semantic jobs differ')
    scores={arm:read(path/'scores.json') for arm,path in runs.items()}
    if any(set(v)!=set(scores['base']) for v in scores.values()): raise ValueError('Metric cells differ')
    comparisons={}
    pairs=[('base','cpt'),('lfm3','base'),('lfm3','cpt')]
    if a.original: pairs += [('original','base'),('original','cpt'),('original','lfm3')]
    for left,right in pairs:
        result={}
        for metric in scores[left]:
            x,y=scores[left][metric],scores[right][metric]
            if x['n']!=y['n']: raise ValueError('Metric denominators differ')
            result[metric]=dict(before=x,after=y,delta_percentage_points=None if x['value'] is None else 100*(y['value']-x['value']))
        comparisons[right+'-minus-'+left]=result
    a.output.mkdir(parents=True,exist_ok=False)
    write(a.output/'deltas.json',dict(comparisons=comparisons,limitations=ref['protocol']['limitations'],
        note='CPT-minus-base is the paired SFT-initialization comparison; small single-seed gaps are not reliable gains'))
    rng=random.Random(3407);sheet=[];keys={}
    for k in sorted(indexed['base']):
        if k[0]!='writing': continue
        names=list(runs);rng.shuffle(names);letters='ABCD'[:len(names)];ident=indexed['base'][k]['id'];keys[ident]=dict(zip(letters,names))
        sheet.append(dict(id=ident,prompt=indexed['base'][k]['prompt'],
            **{letter:dict(answer=indexed[arm][k]['answer'],naturalness_1_to_5=None,wrong_words=None,task_correctness=None)
               for letter,arm in zip(letters,names)}))
    write(a.output/'blind-writing.json',sheet);write(a.output/'review-key.json',keys)
    print('Compared',len(indexed['base']),'matched generation jobs per model')

if __name__=='__main__': main()
