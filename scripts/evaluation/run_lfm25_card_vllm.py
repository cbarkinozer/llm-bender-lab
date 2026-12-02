"""Separate inference environment: native BF16 likelihood and resumable batched generation."""
import argparse
from collections import defaultdict
import hashlib
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import sys
import time

from lfm25_card_suite import EXP, ROOT, check_packets, likelihood, render, rows, score_record
from lfm25_moe_quality import final_answer, write

def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda:stream.read(8*1024*1024),b''): h.update(block)
    return h.hexdigest()

def identity(args,protocol):
    if args.arm in ['lfm3','original']:
        cfg=json.loads((EXP/'config.json').read_text())['comparator' if args.arm=='lfm3' else 'model']
        if args.model!=cfg['repo'] or args.revision!=cfg['revision']: raise ValueError('Pin the original/comparator revision')
        model=dict(repo=args.model,revision=args.revision)
    else:
        path=Path(args.model);receipt=json.loads((path/'merge-receipt.json').read_text())
        if not receipt['passed'] or receipt['arm']!=args.arm: raise ValueError('Wrong validated merge')
        for name,expected in receipt['files'].items():
            if sha(path/name)!=expected: raise ValueError('Merged artifact changed: '+name)
        model=dict(path=str(path.resolve()),merge_receipt=receipt)
    return dict(protocol=protocol,model=model,arm=args.arm,
        sources={p.name:sha(p) for p in [Path(__file__),ROOT/'scripts/evaluation/lfm25_card_suite.py',
            ROOT/'scripts/evaluation/lfm3_eval_v2_scoring.py',ROOT/'scripts/evaluation/lfm3_guard_eval.py']},
        packages={n:metadata.version(n) for n in ['torch','transformers','vllm','nltk','langdetect','immutabledict']})

def key(row): return (row['family'],row['id'],row['mode'],row['seed'],row['sample'])

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--model',required=True);p.add_argument('--revision')
    p.add_argument('--arm',choices=['base','cpt','lfm3','original'],required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--phase',choices=['likelihood','profile','generate','score'],required=True)
    p.add_argument('--protocol',type=Path,default=EXP/'paired-card-v01.json')
    p.add_argument('--batch-size',type=int,default=16)
    a=p.parse_args()
    if not 1<=a.batch_size<=32: p.error('batch size must be 1..32')
    protocol=json.loads(a.protocol.read_text());check_packets(protocol)
    ident=identity(a,protocol)
    out=a.output;out.mkdir(parents=True,exist_ok=True)
    fingerprint=hashlib.sha256(json.dumps(ident,sort_keys=True).encode()).hexdigest()
    identity_file=out/'identity.json'
    if identity_file.exists():
        if json.loads(identity_file.read_text())['fingerprint']!=fingerprint: raise ValueError('Cannot resume changed artifact/protocol')
    else: write(identity_file,dict(fingerprint=fingerprint,**ident))
    from transformers import AutoTokenizer
    tok=AutoTokenizer.from_pretrained(a.model,revision=a.revision,trust_remote_code=a.arm=='lfm3')
    if a.phase=='likelihood':
        import torch
        from transformers import AutoModelForCausalLM
        dest=out/'likelihood';dest.mkdir(exist_ok=False)
        model=AutoModelForCausalLM.from_pretrained(a.model,revision=a.revision,code_revision=a.revision,
            trust_remote_code=a.arm=='lfm3',dtype=torch.bfloat16,device_map={'':0},attn_implementation='sdpa').eval()
        model.config.output_router_logits=False
        started=time.monotonic();metrics=likelihood(model,tok,protocol,dest,a.arm=='lfm3')
        write(dest/'receipt.json',dict(passed=True,fingerprint=fingerprint,metrics=metrics,seconds=time.monotonic()-started))
        return
    jobs=rows(ROOT/protocol['packets']['generation_jobs']['path'])
    if a.phase=='profile':
        counts=defaultdict(int);selected=[]
        for job in jobs:
            cell=(job['family'],job.get('language',''),job['mode'])
            if counts[cell]<2: selected.append(job);counts[cell]+=1
        jobs=selected
        out=out/'profile';out.mkdir(exist_ok=False)
    if a.phase in ['profile','generate']:
        from vllm import LLM,SamplingParams
        from transformers import GenerationConfig
        gc=GenerationConfig.from_pretrained(a.model,revision=a.revision)
        eos=gc.eos_token_id;eos=eos if isinstance(eos,list) else [eos]
        if not eos or any(v is None for v in eos): raise ValueError('Missing native EOS')
        dest=out/'answers.jsonl';previous=rows(dest) if dest.exists() else []
        lookup={key(j):j for j in jobs};done={key(j):j for j in previous}
        if len(done)!=len(previous) or not done.keys()<=lookup.keys(): raise ValueError('Duplicate/unrecognized resumed jobs')
        for k,r in done.items():
            if any(r.get(n)!=v for n,v in lookup[k].items()): raise ValueError('Resumed job differs')
        todo=[j for j in jobs if key(j) not in done]
        manifest=dict(status='running',protocol=protocol,model=ident['model'],arm=a.arm,backend='vllm-0.30.0',
            baseline_likelihood_only=False,mode_policy=protocol['mode_policy'],fingerprint=fingerprint,
            count=len(previous),expected_count=len(jobs),batch_size=a.batch_size,precision='bfloat16')
        write(out/'manifest.json',manifest)
        engine_args=dict(model=a.model,tokenizer=a.model,revision=a.revision,tokenizer_revision=a.revision,
            code_revision=a.revision,trust_remote_code=a.arm=='lfm3',dtype='bfloat16',max_model_len=12288,
            gpu_memory_utilization=.90,enforce_eager=True,max_num_seqs=a.batch_size,seed=3407,
            generation_config='vllm',enable_prefix_caching=False)
        write(out/'engine.json',engine_args)
        engine=LLM(**engine_args);started=time.monotonic();generated_tokens=0
        with dest.open('a',encoding='utf-8') as stream:
            for offset in range(0,len(todo),a.batch_size):
                batch=todo[offset:offset+a.batch_size];prompts=[];settings=[];texts=[]
                for job in batch:
                    text=render(tok,job['messages'],job.get('tools'),job['mode'],a.arm=='lfm3');texts.append(text)
                    ids=tok(text,add_special_tokens=False)['input_ids']
                    if len(ids)+job['max_new_tokens']>12288: raise ValueError('Evaluation context overflow')
                    prompts.append(dict(prompt_token_ids=ids))
                    preset=protocol['sampling']['math' if job['family'].startswith('math') else 'general']
                    settings.append(SamplingParams(max_tokens=job['max_new_tokens'],seed=job['seed'],stop_token_ids=eos,
                        ignore_eos=True,detokenize=False,**preset))
                tick=time.monotonic();outputs=engine.generate(prompts,settings,use_tqdm=False)
                for job,text,result in zip(batch,texts,outputs):
                    candidate,=result.outputs;ids=list(candidate.token_ids);raw=tok.decode(ids,skip_special_tokens=False)
                    answer,closed=final_answer(('<think>'+raw) if a.arm=='lfm3' and job['mode']=='on' else raw)
                    record=dict(job,raw_output=raw,answer=answer,thinking_closed=closed,rendered_prompt=text,token_ids=ids,
                        generated_tokens=len(ids),finish_reason='eos' if candidate.finish_reason=='stop' else candidate.finish_reason,
                        batch_seconds=time.monotonic()-tick)
                    stream.write(json.dumps(record,ensure_ascii=False)+'\n');generated_tokens+=len(ids)
                stream.flush();manifest['count']+=len(batch);manifest['seconds']=time.monotonic()-started
                write(out/'manifest.json',manifest)
                print('card batch',manifest['count'],'/',len(jobs),'seconds',round(manifest['seconds']),flush=True)
        manifest.update(status='generated',seconds=time.monotonic()-started,generated_tokens=generated_tokens)
        write(out/'manifest.json',manifest)
        if a.phase=='profile':
            write(out/'timing.json',dict(seconds=manifest['seconds'],count=len(todo),tokens=generated_tokens,
                aggregate_tokens_per_second=generated_tokens/manifest['seconds'],
                caveat='Small stratified profile; full-suite length distribution can differ'))
        return
    # Score without keeping an inference engine resident. No credentials are
    # passed to model-written HumanEval programs by this process.
    for name in ['HF_TOKEN','HF_API_KEY','WANDB_API_KEY']: os.environ.pop(name,None)
    sys.path.insert(0,str(EXP/'data-local/card-vendor'))
    from instruction_following_eval import evaluation_lib
    manifest=json.loads((out/'manifest.json').read_text())
    records=rows(out/'answers.jsonl')
    if len(records)!=len(jobs) or {key(r) for r in records}!={key(j) for j in jobs}: raise ValueError('Incomplete generation set')
    groups=defaultdict(list)
    with (out/'scored.jsonl').open('w',encoding='utf-8') as stream:
        for row in records:
            result=score_record(row,row['raw_output'],row['answer'],row['thinking_closed'],a.arm=='lfm3',evaluation_lib)
            cell='|'.join([row['family'],row.get('language',''),row['mode']]);groups[cell].append((row,result))
            stream.write(json.dumps(dict(row,score=result),ensure_ascii=False)+'\n')
    receipt=json.loads((out/'likelihood/receipt.json').read_text())
    if not receipt['passed'] or receipt['fingerprint']!=fingerprint: raise ValueError('Need likelihood of the same actual artifact')
    metrics=receipt['metrics']
    for cell,values in groups.items():
        metric=dict(value=None if values[0][0]['family']=='writing' else sum(s['correct'] for _,s in values)/len(values),
            n=len(values),eos_rate=sum(r['finish_reason']=='eos' for r,_ in values)/len(values),
            unclosed_thinking=sum(r['thinking_closed'] is False for r,_ in values))
        if values[0][0]['family']=='ifeval': metric['loose']=sum(s['loose'] for _,s in values)/len(values)
        metrics[cell]=metric
    write(out/'scores.json',metrics);manifest['status']='completed';write(out/'manifest.json',manifest)

if __name__=='__main__': main()
