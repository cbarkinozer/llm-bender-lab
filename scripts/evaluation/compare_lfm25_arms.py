"""Paired deltas between completed card-screen arms (first = reference); never pool unrelated metrics."""
import argparse
import itertools
import json
from pathlib import Path
import random

def read(path): return json.loads(Path(path).read_text(encoding='utf-8'))
def rows(path): return [json.loads(s) for s in Path(path).read_text(encoding='utf-8').split('\n') if s.strip()]
def write(path,obj): Path(path).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8',newline='\n')
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--arm',action='append',required=True,help='name=result_dir; repeat; the first is the reference')
    p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    runs=dict(x.split('=',1) for x in a.arm)
    if len(runs)<2 or len(runs)!=len(a.arm): p.error('Need at least two distinctly named arms')
    names=list(runs);ref=names[0]
    manifests={n:read(Path(d)/'manifest.json') for n,d in runs.items()}
    for n,m in manifests.items():
        if m['status']!='completed' or m.get('baseline_likelihood_only'): raise ValueError('Need complete generation and likelihood scores: '+n)
        if m['protocol']!=manifests[ref]['protocol'] or m.get('backend')!=manifests[ref].get('backend'):
            raise ValueError('Evaluation protocols/backends differ: '+n)
    key=lambda r:(r['family'],r['id'],r['mode'],r['seed'],r['sample'])
    indexed={}
    for n,d in runs.items():
        answers=rows(Path(d)/'answers.jsonl');indexed[n]={key(r):r for r in answers}
        if len(indexed[n])!=len(answers) or set(indexed[n])!=set(indexed[ref]): raise ValueError('Missing/duplicate jobs: '+n)
        for k,r in indexed[n].items():
            if any(r.get(f)!=indexed[ref][k].get(f) for f in ['messages','tools','max_new_tokens','gold','gold_calls']):
                raise ValueError('Semantic jobs differ: '+n)
    scores={n:read(Path(d)/'scores.json') for n,d in runs.items()}
    if any(set(v)!=set(scores[ref]) for v in scores.values()): raise ValueError('Metric cells differ')
    comparisons={}
    for left,right in itertools.combinations(names,2):
        result={}
        for metric in scores[left]:
            x,y=scores[left][metric],scores[right][metric]
            if x['n']!=y['n']: raise ValueError('Metric denominators differ: '+metric)
            result[metric]=dict(before=x,after=y,delta_percentage_points=None if x['value'] is None or y['value'] is None else 100*(y['value']-x['value']))
        comparisons[right+'-minus-'+left]=result
    a.output.mkdir(parents=True,exist_ok=False)
    write(a.output/'deltas.json',dict(arms={n:str(d) for n,d in runs.items()},comparisons=comparisons,
        limitations=manifests[ref]['protocol']['limitations'],note='Single-seed screening; small gaps on 50/100-item cells are not reliable differences'))
    rng=random.Random(3407);sheet=[];keys={}
    for k in sorted(indexed[ref]):
        if k[0]!='writing': continue
        order=names[:];rng.shuffle(order);letters='ABCDEFGH'[:len(order)];ident=indexed[ref][k]['id'];keys[ident]=dict(zip(letters,order))
        sheet.append(dict(id=ident,prompt=indexed[ref][k]['prompt'],**{l:dict(answer=indexed[n][k]['answer'],naturalness_1_to_5=None,
            wrong_words=None,task_correctness=None) for l,n in zip(letters,order)}))
    write(a.output/'blind-writing.json',sheet);write(a.output/'review-key.json',keys)
    print('Compared',len(indexed[ref]),'matched generation jobs across',len(names),'arms')

if __name__=='__main__': main()
